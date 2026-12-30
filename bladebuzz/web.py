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

from . import messages, parser
from .db import iso, parse_iso
from .engine import is_over
from .mailer import queue
from .source import SiteError

EMAIL = re.compile(r"[^@\s<>,;:\"\\]+@[^@\s<>,;:\"\\]+\.[^@\s<>,;:\"\\.]{2,}")


class Problem(Exception):
    """Something the person can fix. The text key is shown on the page."""


def is_minor(age: int | None, birth_year: str, today: dt.date) -> bool | None:
    """None means the birth year is needed. When in doubt, a skater counts as under 18."""
    if age is not None and age != 18:  # "A18" can still be 17 on race day
        return age < 18
    if not re.fullmatch(r"(19|20)\d\d", birth_year) or int(birth_year) > today.year:
        return None
    return today.year - int(birth_year) <= 18


def create_app(db, source, cfg, clock):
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

    def home_page(error=None, status=200, **values):
        return page("home.html", status, comps=open_competitions(), error=error,
                    form=request.form, values=values)

    def checked_competition():
        """The competition code guards everything that shows a name."""
        comp = next((x for x in open_competitions() if str(x["id"]) == request.form.get("comp")), None)
        code = re.sub(r"[\s-]", "", request.form.get("code", "")).upper()
        if comp is None or not hmac.compare_digest(code.encode(), comp["code"].encode()):
            limit("code", 20)
            raise Problem("e_code")
        return comp

    def participants(comp):
        now, old = clock(), start_lists.get(comp["id"])
        if not old or not dt.timedelta() <= now - old[0] < dt.timedelta(minutes=10):
            people = parser.parse_participants(source.participants(comp["id"], comp["season"]))
            old = start_lists[comp["id"]] = (now, people)
        if not old[1]:
            raise Problem("e_list")
        return old[1]

    @app.errorhandler(Problem)
    def on_problem(e):
        return home_page(str(e), 400, bib=request.form.get("bib", ""), n=cfg.max_followers)

    @app.errorhandler(SiteError)
    def on_site_error(e):
        return home_page("e_site", 503)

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
        return home_page()

    @app.get("/terms")
    def terms():
        return page("terms.html")

    @app.post("/find")
    def find():
        comp = checked_competition()
        bib = request.form.get("bib", "").strip().lstrip("0")[:10]
        people = [p for p in participants(comp) if p.bib.lstrip("0") == bib]
        if not people:
            raise Problem("e_bib")
        return page("confirm.html", comp=comp, people=people, form=request.form,
                    ask_year={p.skater_id: is_minor(p.age, "", clock().date()) is None for p in people},
                    minor={p.skater_id: is_minor(p.age, "", clock().date()) for p in people})

    @app.post("/signup")
    def signup():
        comp, now = checked_competition(), clock()
        skater, _, category = request.form.get("who", "").partition("|")
        p = next((x for x in participants(comp) if str(x.skater_id) == skater and x.category == category), None)
        email = request.form.get("email", "").strip().lower()
        role = request.form.get("role")
        if p is None or role not in ("skater", "parent", "coach"):
            raise Problem("e_form")
        minor = is_minor(p.age, request.form.get("birth_year", "").strip(), now.date())
        error = ("e_email" if len(email) > 254 or not EMAIL.fullmatch(email) else
                 "e_year" if minor is None else
                 "e_consent" if not request.form.get("consent") else
                 "e_minor" if minor and not request.form.get("minor_consent") else None)
        if error:
            return page("confirm.html", 400, comp=comp, people=[p], form=request.form, error=error,
                        ask_year={p.skater_id: is_minor(p.age, "", now.date()) is None},
                        minor={p.skater_id: minor})
        limit("signup", 30)
        limit("mail", 5, 60, email)  # nobody can flood someone else's mailbox
        token, otp = secrets.token_urlsafe(24), f"{secrets.randbelow(10**6):06d}"
        with db.open() as c:
            others = c.execute("SELECT count(*) FROM signups WHERE comp=? AND skater_id=? AND active AND email<>?",
                               (comp["id"], p.skater_id, email)).fetchone()[0]
            if others >= cfg.max_followers:
                raise Problem("e_full")
            c.execute("""INSERT INTO signups(token,comp,skater_id,bib,name,category,role,lang,email,minor,
                         consent_at,otp_hash,otp_expires,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (token, comp["id"], p.skater_id, p.bib, p.name, p.category, role, lang(), email,
                       int(minor), iso(now), digest(token, otp), iso(now + dt.timedelta(minutes=10)), iso(now)))
            queue(c, now, "otp", email, *messages.otp_email(lang(), otp), signup=token)
        return page("otp.html", token=token, email=email)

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
                # Signing up again replaces the old sign-up of the same person.
                c.execute("DELETE FROM signups WHERE comp=? AND skater_id=? AND email=? AND active",
                          (s["comp"], s["skater_id"], s["email"]))
                n = c.execute("SELECT count(*) FROM signups WHERE comp=? AND skater_id=? AND active",
                              (s["comp"], s["skater_id"])).fetchone()[0]
                if n >= cfg.max_followers:
                    error = "e_full"
                    c.execute("DELETE FROM signups WHERE token=?", (token,))
                else:
                    c.execute("UPDATE signups SET active=1, otp_hash=NULL WHERE token=?", (token,))
                comp = c.execute("SELECT * FROM competitions WHERE id=?", (s["comp"],)).fetchone()
        if error == "e_otp":
            return page("otp.html", 400, token=token, email=s["email"], error=error)
        if error:
            raise Problem(error)
        return page("done.html", s=s, comp=comp)

    @app.route("/stop/<token>", methods=["GET", "POST"])
    def stop(token):
        with db.open() as c:
            s = c.execute("SELECT * FROM signups WHERE token=? AND active", (token,)).fetchone()
            # Only the button deletes: mail scanners open every link in an email.
            if s and request.method == "POST":
                c.execute("DELETE FROM signups WHERE token=?", (token,))
        choice = request.values.get("lang") or (s["lang"] if s else None)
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
