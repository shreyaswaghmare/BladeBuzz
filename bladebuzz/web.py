"""The sign-up website."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import re
import secrets
from zoneinfo import available_timezones

from flask import Flask, Response, abort, redirect, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from . import messages
from .db import iso, parse_iso
from .engine import is_over
from .mailer import queue
from .source import SiteError

EMAIL = re.compile(r"[^@\s<>,;:\"\\]+@[^@\s<>,;:\"\\]+\.[^@\s<>,;:\"\\.]{2,}")


ROLES = ("self", "child", "coach", "other")


class Problem(Exception):
    """Something the person can fix. The text key is shown on the page."""


def is_minor(age: int | None, birth_year: str, today: dt.date) -> bool | None:
    """None means the birth year is needed. When in doubt, a skater counts as under 18."""
    if age is not None and age != 18:  # "A18" can still be 17 on race day
        return age < 18
    if not re.fullmatch(r"(19|20)\d\d", birth_year) or int(birth_year) > today.year:
        return None
    return today.year - int(birth_year) <= 18


def create_app(db, sites, cfg, clock):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 20_000
    if cfg.trust_proxy:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    start_lists: dict[int, tuple] = {}

    def lang():
        value = request.values.get("lang", "")
        return value if value in messages.LANGS else (
            request.accept_languages.best_match(messages.LANGS.keys()) or "en")

    def page(template, status=200, **data):
        code = data.pop("use_lang", None) or lang()
        return render_template(template, t=messages.words(code), lang=code, langs=messages.LANGS,
                               cfg=cfg, **data), status

    def open_competitions():
        now = clock()
        latest = (now + dt.timedelta(days=cfg.signup_days_before)).date().isoformat()
        with db.open() as c:
            rows = c.execute("SELECT * FROM competitions WHERE start<=? ORDER BY start, name", (latest,)).fetchall()
        return [r for r in rows if not is_over(r["end"], now)]

    def limit(what, n, minutes=15, key=None):
        if db.too_many(f"{what} {key or request.remote_addr}", n, minutes, clock()):
            raise Problem("e_many")

    def start_page(error=None, status=200):
        return page("home.html", status, comps=open_competitions(), error=error, form=request.values,
                    values=dict(bib=request.form.get("bib", "")), me=signed_in())

    def signed_in():
        """The person who opened their own page from an email, or None."""
        token = request.values.get("me", "")
        with db.open() as c:
            return c.execute("SELECT * FROM signups WHERE token=? AND active", (token,)).fetchone() if token else None

    def competition():
        comp = next((x for x in open_competitions() if str(x["id"]) == request.form.get("comp")), None)
        if comp is None:
            raise Problem("e_form")
        return comp

    def participants(comp):
        now, old = clock(), start_lists.get(comp["id"])
        if not old or not dt.timedelta() <= now - old[0] < dt.timedelta(minutes=10):
            old = start_lists[comp["id"]] = (now, sites.of(comp["id"]).participants(comp))
        if not old[1]:
            raise Problem("e_list")
        return old[1]

    @app.errorhandler(Problem)
    def on_problem(e):
        return start_page(str(e), 400)

    @app.errorhandler(SiteError)
    def on_site_error(e):
        return start_page("e_site", 503)

    @app.after_request
    def headers(r):
        r.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        r.headers["Referrer-Policy"] = "same-origin"
        r.headers["X-Content-Type-Options"] = "nosniff"
        if request.endpoint != "static":
            r.headers["Cache-Control"] = "no-store"
        return r

    @app.get("/")
    def home():
        return start_page()

    @app.get("/terms")
    def terms():
        return page("terms.html")

    @app.post("/find")
    def find():
        limit("bib", 60)
        comp = competition()
        bib = request.form.get("bib", "").strip().lstrip("0")[:10]
        people = [p for p in participants(comp) if p.bib.lstrip("0") == bib]
        if not people:
            raise Problem("e_bib")
        return confirm_page(comp, people)

    def confirm_page(comp, people, error=None, status=None):
        today = clock().date()
        minors = [is_minor(p.age, request.form.get("birth_year", ""), today) for p in people]
        roles = [r for r in ROLES if r != "self" or not all(minors)]  # "Me" is not offered to an athlete under 18
        return page("confirm.html", status or (400 if error else 200), comp=comp, people=people, form=request.form,
                    error=error, roles=roles, ask_year=any(is_minor(p.age, "", today) is None for p in people),
                    ask_minor=any(m is not False for m in minors), me=signed_in())

    @app.post("/signup")
    def signup():
        comp, me, now = competition(), signed_in(), clock()
        skater, _, category = request.form.get("who", "").partition("|")
        p = next((x for x in participants(comp) if str(x.skater_id) == skater and x.category == category), None)
        if p is None:
            raise Problem("e_form")
        email = me["email"] if me else request.form.get("email", "").strip().lower()
        role, minor = request.form.get("role"), None
        error = None
        if role not in ROLES:
            error = "e_form"
        elif not me and (len(email) > 254 or not EMAIL.fullmatch(email)):
            error = "e_email"
        elif not me and not request.form.get("consent"):
            error = "e_consent"
        elif role in ("self", "child"):  # race lists are public, so other followers are not asked
            minor = is_minor(p.age, request.form.get("birth_year", "").strip(), now.date())
            if minor and role == "self":  # shows the page again, now without "Me"
                return confirm_page(comp, [p], status=400)
            error = "e_year" if minor is None else (
                "e_minor" if minor and not request.form.get("minor_consent") else None)
        if error:
            return confirm_page(comp, [p], error)
        limit("signup", 60)
        if not me:
            limit("mail", 5, 60, email)  # nobody can flood someone else's mailbox
        token, otp = secrets.token_urlsafe(24), f"{secrets.randbelow(10**6):06d}"
        with db.open() as c:
            c.execute("""INSERT INTO signups(token,comp,skater_id,bib,name,category,role,lang,email,minor,
                         consent_at,otp_hash,otp_expires,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (token, comp["id"], p.skater_id, p.bib, p.name, p.category, role, lang(), email, minor,
                       iso(now), digest(token, otp), iso(now + dt.timedelta(minutes=10)), iso(now)))
            if me:  # the address is already checked
                token = activate(c, c.execute("SELECT * FROM signups WHERE token=?", (token,)).fetchone(), now)
            else:
                queue(c, now, "otp", email, *messages.otp_email(lang(), otp), signup=token)
        if me:
            return redirect(f"/me/{token}?lang={lang()}", 303)
        return page("otp.html", token=token, email=email)

    def activate(c, s, now):
        """Turns the alerts on. Returns the token of the active sign-up."""
        old = c.execute("SELECT token FROM signups WHERE comp=? AND skater_id=? AND email=? AND active",
                        (s["comp"], s["skater_id"], s["email"])).fetchone()
        if old:  # already followed: nothing is sent twice
            c.execute("DELETE FROM signups WHERE token=?", (s["token"],))
            c.execute("UPDATE signups SET lang=? WHERE token=?", (s["lang"], old["token"]))
            return old["token"]
        c.execute("UPDATE signups SET active=1, otp_hash=NULL WHERE token=?", (s["token"],))
        comp = c.execute("SELECT * FROM competitions WHERE id=?", (s["comp"],)).fetchone()
        queue(c, now, "welcome", s["email"], *messages.welcome_email(s, comp, cfg.base_url),
              signup=s["token"], stop_url=f"{cfg.base_url}/stop/{s['token']}")
        return s["token"]

    def digest(token, otp):
        return hashlib.sha256(f"{token}:{otp}".encode()).hexdigest()

    @app.post("/verify")
    def verify():
        token, now, error = request.form.get("token", ""), clock(), None
        otp = re.sub(r"\D", "", request.form.get("otp", ""))
        with db.open() as c:
            s = c.execute("SELECT * FROM signups WHERE token=? AND NOT active", (token,)).fetchone()
            if s is None or s["otp_tries"] >= 5 or parse_iso(s["otp_expires"]) < now:
                error = "e_expired"
            elif not hmac.compare_digest(digest(token, otp), s["otp_hash"]):
                c.execute("UPDATE signups SET otp_tries=otp_tries+1 WHERE token=?", (token,))
                error = "e_otp"
            else:
                token = activate(c, s, now)
        if error == "e_otp":
            return page("otp.html", 400, token=token, email=s["email"], error=error)
        if error:
            raise Problem(error)
        return redirect(f"/me/{token}?lang={s['lang']}", 303)

    @app.get("/me/<token>")
    def me(token):
        with db.open() as c:
            s = c.execute("SELECT * FROM signups WHERE token=? AND active", (token,)).fetchone()
            mine = c.execute("SELECT s.*, k.name AS comp_name FROM signups s JOIN competitions k ON k.id=s.comp"
                             " WHERE email=? AND active ORDER BY k.start, s.created", (s["email"],)).fetchall() if s else []
        if s is None:
            return page("stop.html", 404, s=None)
        return page("me.html", s=s, mine=mine, use_lang=lang() if request.args.get("lang") else s["lang"])

    @app.route("/stop/<token>", methods=["GET", "POST"])
    def stop(token):
        other = None
        with db.open() as c:
            s = c.execute("SELECT * FROM signups WHERE token=? AND active", (token,)).fetchone()
            # Only the button deletes: mail scanners open every link in an email.
            if s and request.method == "POST":
                if request.form.get("all"):
                    c.execute("DELETE FROM signups WHERE email=?", (s["email"],))
                c.execute("DELETE FROM signups WHERE token=?", (token,))
                other = c.execute("SELECT token FROM signups WHERE email=? AND active", (s["email"],)).fetchone()
        choice = request.values.get("lang") or (s["lang"] if s else None)
        if other:
            return redirect(f"/me/{other['token']}?lang={choice}", 303)
        return page("stop.html", s=s if request.method == "GET" else None,
                    use_lang=choice if choice in messages.LANGS else None)

    @app.route("/admin", methods=["GET", "POST"])
    def admin():
        if not cfg.admin_password:
            abort(404)
        auth = request.authorization
        if not auth or not hmac.compare_digest((auth.password or "").encode(), cfg.admin_password.encode()):
            if auth and db.too_many(f"admin {request.remote_addr}", 10, 15, clock()):
                abort(429)
            return Response("Password needed", 401, {"WWW-Authenticate": 'Basic realm="BladeBuzz"'})
        zones = sorted(z for z in available_timezones() if "/" in z and not z.startswith(("Etc/", "SystemV/")))
        if request.method == "POST":
            if request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
                abort(403)
            if request.form.get("zone") in zones:
                with db.open() as c:
                    c.execute("UPDATE competitions SET zone=? WHERE id=?",
                              (request.form["zone"], request.form.get("comp")))
            return redirect("/admin")
        with db.open() as c:
            counts = dict(c.execute("SELECT comp, count(*) FROM signups WHERE active GROUP BY comp").fetchall())
            sent = c.execute("SELECT count(*) FROM sent WHERE at>=?",
                             (iso(clock() - dt.timedelta(hours=24)),)).fetchone()[0]
            waiting = c.execute("SELECT count(*) FROM outbox").fetchone()[0]
            health = dict(c.execute("SELECT key, value FROM health").fetchall())
        return page("admin.html", comps=open_competitions(), counts=counts, sent=sent, waiting=waiting,
                    health=health, zones=zones, use_lang="en")

    return app
