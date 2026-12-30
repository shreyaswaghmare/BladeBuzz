"""The sign-up website."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import re
import secrets
from urllib.parse import quote
from zoneinfo import available_timezones

from flask import Flask, Response, abort, g, redirect, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from . import messages
from .db import iso, new_code, parse_iso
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
        """The first page of the athlete's or the follower's way in, whichever was used."""
        follow = request.path == "/follow" or bool(request.values.get("code")) or g.get("follow")
        return page("follow.html" if follow else "athlete.html", status, comps=open_competitions(),
                    error=error, form=request.values,
                    values=dict(bib=request.form.get("bib", ""), n=cfg.max_followers))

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

    def athlete_by_code():
        code = re.sub(r"[\s-]", "", request.form.get("code", "")).upper()
        with db.open() as c:
            a = c.execute("SELECT a.*, k.name AS comp_name FROM athletes a JOIN competitions k ON k.id=a.comp"
                          " WHERE a.code=?", (code,)).fetchone()
        if a is None:
            limit("code", 20)
            raise Problem("e_code")
        return a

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
        return page("home.html")

    @app.get("/athlete")
    @app.get("/follow")
    def start():
        return start_page()

    @app.get("/terms")
    def terms():
        return page("terms.html")

    # -- the athlete: competition and bib number ---------------------------
    @app.post("/athlete")
    def athlete():
        limit("bib", 60)
        comp = competition()
        bib = request.form.get("bib", "").strip().lstrip("0")[:10]
        people = [p for p in participants(comp) if p.bib.lstrip("0") == bib]
        if not people:
            raise Problem("e_bib")
        return athlete_form(comp, people)

    def athlete_form(comp, people, error=None):
        minor = {p.skater_id: is_minor(p.age, request.form.get("birth_year", ""), clock().date()) for p in people}
        ask = any(is_minor(p.age, "", clock().date()) is None for p in people)
        return page("confirm.html", 400 if error else 200, action="/athlete/signup", people=people,
                    comp_name=comp["name"], form=request.form, error=error, ask_year=ask,
                    ask_minor=any(minor.values()))

    @app.post("/athlete/signup")
    def athlete_signup():
        comp = competition()
        skater, _, category = request.form.get("who", "").partition("|")
        p = next((x for x in participants(comp) if str(x.skater_id) == skater and x.category == category), None)
        if p is None:
            raise Problem("e_form")
        minor = is_minor(p.age, request.form.get("birth_year", "").strip(), clock().date())
        error = contact_error() or (
            "e_year" if minor is None else
            "e_minor" if minor and not request.form.get("minor_consent") else None)
        if error:
            return athlete_form(comp, [p], error)
        return send_code(comp["id"], p.skater_id, p.bib, p.name, p.category, "skater", int(minor))

    # -- a parent or coach: the athlete code --------------------------------
    @app.post("/follow")
    def follow():
        return follow_form(athlete_by_code())

    def follow_form(a, error=None):
        return page("confirm.html", 400 if error else 200, action="/follow/signup", people=[a],
                    comp_name=a["comp_name"], form=request.form, error=error, ask_role=True)

    @app.post("/follow/signup")
    def follow_signup():
        a = athlete_by_code()
        error = contact_error() or (None if request.form.get("role") in ("parent", "coach") else "e_form")
        if error:
            return follow_form(a, error)
        return send_code(a["comp"], a["skater_id"], a["bib"], a["name"], a["category"], request.form["role"], None)

    # -- both: check the email address --------------------------------------
    def address():
        return request.form.get("email", "").strip().lower()

    def contact_error():
        if len(address()) > 254 or not EMAIL.fullmatch(address()):
            return "e_email"
        return None if request.form.get("consent") else "e_consent"

    def problem_with(c, s):
        """Why this person cannot join, or None. The athlete goes first; three addresses in all."""
        others = c.execute("SELECT role FROM signups WHERE comp=? AND skater_id=? AND active AND email<>?",
                           (s["comp"], s["skater_id"], s["email"])).fetchall()
        if s["role"] == "skater" and any(o["role"] == "skater" for o in others):
            return "e_taken"
        if s["role"] != "skater" and not c.execute("SELECT 1 FROM athletes WHERE comp=? AND skater_id=?",
                                                   (s["comp"], s["skater_id"])).fetchone():
            return "e_code"  # the athlete has left
        return "e_full" if len(others) >= cfg.max_followers else None

    def send_code(comp_id, skater_id, bib, name, category, role, minor):
        now = clock()
        limit("signup", 30)
        limit("mail", 5, 60, address())  # nobody can flood someone else's mailbox
        token, otp = secrets.token_urlsafe(24), f"{secrets.randbelow(10**6):06d}"
        with db.open() as c:
            s = dict(comp=comp_id, skater_id=skater_id, email=address(), role=role)
            if error := problem_with(c, s):
                raise Problem(error)
            c.execute("""INSERT INTO signups(token,comp,skater_id,bib,name,category,role,lang,email,minor,
                         consent_at,otp_hash,otp_expires,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (token, comp_id, skater_id, bib, name, category, role, lang(), address(), minor,
                       iso(now), digest(token, otp), iso(now + dt.timedelta(minutes=10)), iso(now)))
            queue(c, now, "otp", address(), *messages.otp_email(lang(), otp), signup=token)
        return page("otp.html", token=token, email=address())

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
            elif old := c.execute("SELECT token FROM signups WHERE comp=? AND skater_id=? AND email=? AND active",
                                  (s["comp"], s["skater_id"], s["email"])).fetchone():
                # Signing in again: back to the same profile, with nothing sent twice.
                c.execute("DELETE FROM signups WHERE token=?", (token,))
                c.execute("UPDATE signups SET lang=? WHERE token=?", (s["lang"], old["token"]))
                token = old["token"]
            elif error := problem_with(c, s):
                c.execute("DELETE FROM signups WHERE token=?", (token,))
            else:
                if s["role"] == "skater":
                    code = new_code()
                    while c.execute("SELECT 1 FROM athletes WHERE code=?", (code,)).fetchone():
                        code = new_code()
                    c.execute("INSERT OR IGNORE INTO athletes VALUES(?,?,?,?,?,?)",
                              (s["comp"], s["skater_id"], code, s["bib"], s["name"], s["category"]))
                c.execute("UPDATE signups SET active=1, otp_hash=NULL WHERE token=?", (token,))
                code = c.execute("SELECT code FROM athletes WHERE comp=? AND skater_id=?",
                                 (s["comp"], s["skater_id"])).fetchone()[0]
                comp = c.execute("SELECT * FROM competitions WHERE id=?", (s["comp"],)).fetchone()
                queue(c, now, "welcome", s["email"], *messages.welcome_email(s, comp, code, cfg.base_url),
                      signup=token, stop_url=f"{cfg.base_url}/stop/{token}")
        g.follow = s is not None and s["role"] != "skater"
        if error == "e_otp":
            return page("otp.html", 400, token=token, email=s["email"], error=error)
        if error:
            raise Problem(error)
        return redirect(f"/me/{token}?lang={s['lang']}", 303)

    def mask(email):
        name, _, host = email.partition("@")
        return f"{name[:2]}***@{host}"

    @app.get("/me/<token>")
    def me(token):
        with db.open() as c:
            s = c.execute("""SELECT s.*, a.code, k.name AS comp_name FROM signups s JOIN athletes a USING(comp, skater_id)
                             JOIN competitions k ON k.id=s.comp WHERE token=? AND active""", (token,)).fetchone()
            people = c.execute("SELECT rowid AS n, role, email, token FROM signups WHERE comp=? AND skater_id=? AND active"
                               " ORDER BY role<>'skater', created", (s["comp"], s["skater_id"])).fetchall() if s else []
        if s is None:
            return page("stop.html", 404, s=None)
        code = lang() if request.args.get("lang") else s["lang"]
        share = messages.words(code)["share_text"].format(name=s["name"], code=s["code"], url=f"{cfg.base_url}/follow")
        return page("me.html", s=s, people=people, mask=mask, use_lang=code,
                    share="https://wa.me/?text=" + quote(share))

    @app.post("/me/<token>/remove")
    def remove(token):
        """Only the athlete can take someone off the list."""
        with db.open() as c:
            s = c.execute("SELECT * FROM signups WHERE token=? AND active AND role='skater'", (token,)).fetchone()
            if s is None:
                abort(404)
            c.execute("DELETE FROM signups WHERE rowid=? AND comp=? AND skater_id=? AND role<>'skater'",
                      (request.form.get("n"), s["comp"], s["skater_id"]))
        return redirect(f"/me/{token}?lang={lang()}", 303)

    @app.route("/stop/<token>", methods=["GET", "POST"])
    def stop(token):
        with db.open() as c:
            s = c.execute("SELECT * FROM signups WHERE token=? AND active", (token,)).fetchone()
            # Only the button deletes: mail scanners open every link in an email.
            if s and request.method == "POST":
                if s["role"] == "skater":  # the athlete's consent covers everybody who follows
                    c.execute("DELETE FROM signups WHERE comp=? AND skater_id=?", (s["comp"], s["skater_id"]))
                    c.execute("DELETE FROM athletes WHERE comp=? AND skater_id=?", (s["comp"], s["skater_id"]))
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
            if request.form.get("bib"):  # someone else signed in as this athlete: start again
                who = (request.form.get("comp"), request.form["bib"].strip())
                with db.open() as c:
                    for a in c.execute("SELECT * FROM athletes WHERE comp=? AND bib=?", who).fetchall():
                        for table in ("signups", "athletes"):
                            c.execute(f"DELETE FROM {table} WHERE comp=? AND skater_id=?", (a["comp"], a["skater_id"]))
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
