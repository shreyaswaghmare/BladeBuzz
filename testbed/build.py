"""Records the real screens and emails for the test bed page.  python testbed/build.py [folder]

Everything comes from the app itself, running a made-up competition with invented names.
"""
import datetime as dt
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), os.path.join(os.path.dirname(HERE), "tests")]
import fakesite  # noqa: E402
from bladebuzz import messages, web  # noqa: E402
from bladebuzz.config import Config  # noqa: E402
from bladebuzz.db import Database  # noqa: E402
from bladebuzz.engine import Engine  # noqa: E402
from bladebuzz.mailer import deliver  # noqa: E402
from bladebuzz.source import LiveSite, Sites  # noqa: E402
from bladebuzz.timing import UTC  # noqa: E402

GIRLS, MEN = "JUNIOR C GIRLS", "MEN"
fakesite.PEOPLE = [
    (1, "RINKWALA&nbsp;Asha", 901, GIRLS, "A13"), (2, "GLIDEKAR&nbsp;Bela", 902, GIRLS, "A14"),
    (3, "LAPANI&nbsp;Chand", 903, GIRLS, "A15"), (4, "SPINKAR&nbsp;Dia", 904, GIRLS, "A14"),
    (5, "BLADEWALA&nbsp;Eshan", 905, MEN, "A24"), (6, "SPRINTER&nbsp;Farid", 906, MEN, "A21"),
    (7, "ICEWALE&nbsp;Gopal", 907, MEN, ""),
]
fakesite.CATS = {GIRLS: (1, 11), MEN: (2, 107)}
fakesite.WHO = {p[2]: p for p in fakesite.PEOPLE}
fakesite.RACES = [(n, h, GIRLS if c.startswith("JUNIOR") else c, *rest) for n, h, c, *rest in fakesite.RACES]
fakesite.category.__defaults__ = (fakesite.RACES, *fakesite.category.__defaults__[1:])
_schedule = fakesite.schedule
fakesite.schedule = lambda: _schedule().replace("JUNIOR E GIRLS", GIRLS)

BASE, EMAIL, CODE = "https://bladebuzz.example", "tester@example.com", "482913"
START = dt.datetime(2026, 12, 26, 5, 30, tzinfo=UTC)  # 11:00 in India


def main(out):
    folder = tempfile.mkdtemp()
    clock = {"now": START - dt.timedelta(hours=2)}
    web.secrets = type("Fixed", (), {"token_urlsafe": secrets.token_urlsafe, "randbelow": staticmethod(lambda n: int(CODE))})
    cfg = Config(data_dir=folder, base_url=BASE, smtp_user="", smtp_password="")
    db, source, mails = Database(folder), fakesite.FakeSource(), []
    sites = Sites(LiveSite(source))
    engine = Engine(db, sites, cfg)
    engine.refresh_competitions(clock["now"])
    app = web.create_app(db, sites, cfg, lambda: clock["now"])
    tokens = {}

    class Post:
        def send(self, to, subject, body, stop_url=None):
            mails.append((to, subject, body, clock["now"]))

    def post():
        n = len(mails)
        deliver(db, Post(), clock["now"], 10_000)
        return mails[n:]

    def body(r, ok=(200,)):
        assert r.status_code in ok, r.text
        html = r.text[r.text.index("<body>") + 6:r.text.index("</body>")]
        for token, name in tokens.items():
            html = html.replace(token, name)
        return re.sub(r"\n\s*", "\n", html).strip()

    def read(*path):
        with open(os.path.join(*path), encoding="utf-8") as f:
            return f.read()

    static = os.path.join(os.path.dirname(HERE), "bladebuzz", "static")
    css = re.sub(r"url\(([\w-]+\.svg)\)", lambda m: f"url(\"data:image/svg+xml,{quote(read(static, m[1]))}\")",
                 read(static, "style.css"))
    data = {"css": {"new": css, "old": read(HERE, "old.css")},  # old.css: the first colours, to compare
            "code": CODE, "email": EMAIL, "text": {}, "screens": {}, "mails": {},
            "people": {str(p[0]): {"name": "", "age": int(p[4][1:]) if p[4] else None} for p in fakesite.PEOPLE}}
    for lang in messages.LANGS:
        w = messages.words(lang)
        data["text"][lang] = {k: v for k, v in w.items() if k.startswith("e_")}
        s = data["screens"][lang] = {}
        s["home"] = body(app.test_client().get(f"/?lang={lang}"))
        s["terms"] = body(app.test_client().get(f"/terms?lang={lang}"))
        for p in fakesite.PEOPLE:
            bib, to, web_ = str(p[0]), f"{lang}{p[0]}@example.com", app.test_client()
            web_.environ_base["REMOTE_ADDR"] = f"10.0.{p[0]}.{len(lang) + ord(lang[0])}"
            s["confirm" + bib] = body(web_.post("/find", data=dict(comp="7", bib=bib, lang=lang)))
            if p[4] == "":  # under 18 by birth year: the page comes back without "Me"
                s["confirmnome" + bib] = body(web_.post("/signup", data=dict(
                    comp="7", bib=bib, who=f"{p[2]}|{p[3]}", role="self", birth_year="2012", email=to, consent="1",
                    lang=lang)), (400,)).replace(to, "")
            r = web_.post("/signup", data=dict(comp="7", bib=bib, who=f"{p[2]}|{p[3]}", role="other", email=to,
                                               consent="1", lang=lang))
            token = re.search(r'name="token" value="([^"]+)"', r.text)[1]
            tokens[token] = "b" + bib
            s["otp"] = body(r).replace(to, EMAIL).replace(f'value="b{bib}"', 'value="t"')
            otp = post()
            s["me" + bib] = body(web_.post("/verify", data=dict(token=token, otp=CODE, lang=lang),
                                           follow_redirects=True)).replace(to, EMAIL)
            data["mails"][f"{lang}:otp"] = otp[0]
            data["mails"][f"{lang}:welcome:{bib}"] = post()[0]
            with db.open() as c:
                data["people"][bib]["name"] = c.execute("SELECT name FROM signups WHERE token=?", (token,)).fetchone()[0]
            s["homeme" + bib] = body(web_.get(f"/?lang={lang}&me={token}"))
            s["confirmme" + bib] = body(web_.post("/find", data=dict(comp="7", bib=bib, lang=lang, me=token)))
            s["stop" + bib] = body(web_.get(f"/stop/{token}?lang={lang}"))
        s["stopped"] = body(app.test_client().get(f"/stop/none?lang={lang}"))

    # The same people again, each from an address that also follows someone else: the name leads the subject.
    with db.open() as c:
        for token, name in list(tokens.items()):
            s = dict(c.execute("SELECT * FROM signups WHERE token=?", (token,)).fetchone())
            s |= {"token": token + "-n", "email": "n" + s["email"]}
            tokens[s["token"]] = name
            for row in (s, s | {"token": token + "-x", "skater_id": 1}):
                c.execute(f"INSERT INTO signups({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))

    def tick(kind, *, at=None, minutes=1.0):
        clock["now"] = at if at else clock["now"] + dt.timedelta(minutes=minutes)
        engine.tick(clock["now"])
        for m in post():
            who = m[0][:m[0].index("@")]
            several, who = who[0] == "n", who.removeprefix("n")
            key = f"{who[:2]}:{kind}:{who[2:]}{':n' if several else ''}"
            assert kind, m
            data["mails"].setdefault(key, m)

    tick("")
    source.posted = 3
    tick("heat")
    tick("")
    source.lanes = {(1, 901): 1, (1, 902): 2, (2, 903): 2, (2, 904): 1, (3, 905): 1, (3, 906): 3}
    tick("change")
    for m in range(-20, 1):
        tick("skates", at=START + dt.timedelta(minutes=m))
    source.finished = 3
    for m in (12, 13, 14):
        tick("result", at=START + dt.timedelta(minutes=m))
    source.posted = 6
    tick("next", at=START + dt.timedelta(minutes=16))

    zone = dt.timezone(dt.timedelta(hours=5, minutes=30))
    for key, (_, subject, text, at) in data["mails"].items():
        for token, name in sorted(tokens.items(), key=lambda x: -len(x[0])):
            text = text.replace(token, name)
        data["mails"][key] = {"subject": subject, "body": text, "at": at.astimezone(zone).strftime("%H:%M")}
    shutil.rmtree(folder)
    os.makedirs(out, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=0).replace("</", "<\\/")
    with open(os.path.join(out, "data.js"), "w", encoding="utf-8") as f:
        f.write(f"const DATA = {text};\n")
    shutil.copy(os.path.join(HERE, "index.html"), out)
    for k, v in data["mails"].items():
        if k.startswith("en"):
            print(k, "|", v["at"], "|", v["subject"])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "out"))
