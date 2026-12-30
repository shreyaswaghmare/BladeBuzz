import datetime as dt
import re
import smtplib

import fakesite
import pytest

from bladebuzz import messages, parser
from bladebuzz.config import Config
from bladebuzz.db import Database, iso
from bladebuzz.engine import Engine
from bladebuzz.mailer import deliver
from bladebuzz.replay import run_replay
from bladebuzz.source import LiveSite, Sites
from bladebuzz.timing import UTC, Progress, build_plan, estimate
from bladebuzz.web import create_app, is_minor

START = dt.datetime(2026, 12, 26, 5, 30, tzinfo=UTC)  # 11:00 in India


class World:
    def __init__(self, tmp):
        self.now = START - dt.timedelta(hours=2)
        self.cfg = Config(data_dir=str(tmp), admin_password="secret", base_url="http://localhost")
        self.db, self.source, self.mails = Database(str(tmp)), fakesite.FakeSource(), []
        self.sites = Sites(LiveSite(self.source))
        self.engine = Engine(self.db, self.sites, self.cfg)
        self.engine.refresh_competitions(self.now)
        self.web = create_app(self.db, self.sites, self.cfg, lambda: self.now).test_client()
        self.code = self.row("SELECT code FROM competitions")[0]

    def row(self, sql, *a):
        with self.db.open() as c:
            return c.execute(sql, a).fetchone()

    def send(self, to_addr, subject, body, stop_url=None):
        self.mails.append((to_addr, subject, body))

    def step(self, minutes=1.0):
        """Time passes, the site is read, emails go out. Returns the new emails."""
        self.now += dt.timedelta(minutes=minutes)
        self.engine.tick(self.now)
        return self.post()

    def post(self):
        before = len(self.mails)
        deliver(self.db, self, self.now, self.cfg.daily_emails)
        return self.mails[before:]

    def signup(self, who="901|JUNIOR E GIRLS", email="a@example.com", verify=True, **more):
        form = dict(comp="7", code=self.code, bib="1", who=who, email=email, role="parent", consent="1",
                    minor_consent="1", lang="en") | more
        r = self.web.post("/signup", data={k: v for k, v in form.items() if v is not None})
        if not verify or r.status_code != 200:
            return r
        token = re.search(r'name="token" value="([^"]+)"', r.text)[1]
        otp = re.search(r"\d{6}", self.post()[-1][1])[0]
        return self.web.post("/verify", data={"token": token, "otp": otp, "lang": form["lang"]})


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_parser_reads_every_part():
    races = parser.parse_races(fakesite.category("JUNIOR E GIRLS"))
    assert [(r.number, r.heat, r.round, r.distance) for r in races] == [
        (1, "1", "HEATS", "500 m"), (2, "2", "HEATS", "500 m"), (4, "1", "FINAL B", "500 m"), (5, "1", "FINAL A", "500 m")]
    dia = races[1].entries[1]
    assert (dia.name, dia.bib, dia.lane, dia.place, dia.time, dia.status) == ("Dia", "4", "2", "", "", "penalty S8")
    waiting = parser.parse_races(fakesite.category("JUNIOR E GIRLS", finished=0))
    assert not any(e.done for r in waiting for e in r.entries)


def test_competition_name_and_new_year():
    c = parser.parse_competitions(fakesite.home("30.12.", "02.01.2027"))[0]
    assert (c.name, c.start, c.end) == ("Test Cup, IND", dt.date(2026, 12, 30), dt.date(2027, 1, 2))


def test_race_is_not_done_because_one_skater_withdrew():
    race = parser.parse_races(fakesite.category("MEN"))[0]
    for e in race.entries[:2]:
        e.place = e.time = ""
    assert not race.done


def test_estimate_follows_live_progress():
    plan = build_plan(parser.parse_schedule(fakesite.schedule()))
    assert plan[4].start == dt.datetime(2026, 12, 26, 11, 40)
    planned = estimate(plan, 3, START, "Asia/Kolkata", None)
    late = Progress(1, plan[1].end.replace(tzinfo=UTC) - dt.timedelta(hours=5, minutes=30) + dt.timedelta(minutes=20), True)
    assert estimate(plan, 3, late.seen, "Asia/Kolkata", late) - planned == dt.timedelta(minutes=20)
    assert estimate(plan, 3, late.seen, None, late) - planned == dt.timedelta(minutes=20)  # zone unknown
    assert estimate(plan, 3, START, None, None) is None


def test_whole_day_for_one_skater(world):
    assert world.signup().status_code == 200
    assert world.step() == []
    world.source.posted = 3
    (to, subject, body), = world.step()
    assert (to, subject) == ("a@example.com", "Heat 1, lane 2: Heats, 500 m")
    assert "BRAVO Bela (Bib 2)" in body and "Race: 1" in body
    assert world.step() == []  # only once
    world.source.lanes = {(1, 901): 1, (1, 902): 2}
    assert world.step()[0][1] == "CHANGED: now heat 1, lane 1: Heats, 500 m"
    world.now = START - dt.timedelta(minutes=16)
    assert world.step(0) == []
    assert world.step(1)[0][1] == "Wear your skates! Race 1, heat 1, lane 1"
    assert world.step(1) == []
    world.now = START + dt.timedelta(minutes=5)
    world.source.finished = 1
    assert world.step() == []  # wait until the result stays the same
    subject, body = world.step()[0][1:]
    assert subject == "Result: place 1, Heats, 500 m" and "Time: 55.100" in body and "Next round: Final" in body
    world.source.posted, world.now = 6, START + dt.timedelta(minutes=30)
    subject, body = world.step()[0][1:]  # close already: heat and skates in one email
    assert subject.startswith("Wear your skates! Heat 1, lane 2: Final A") and world.step() == []


def test_old_results_are_not_sent_after_a_late_signup(world):
    world.source.posted = world.source.finished = 3
    world.now = START + dt.timedelta(minutes=20)
    world.signup()
    assert world.step() == [] and world.step() == []


def test_site_down_then_back(world):
    world.signup()
    world.source.broken = True
    assert world.step() == []
    world.source.broken, world.source.posted = False, 3
    assert len(world.step()) == 1


def test_everything_is_deleted_after_the_competition(world):
    world.source.posted = 3
    world.signup()
    world.engine.tick(world.now)  # leaves an email in the queue
    world.now = dt.datetime(2026, 12, 30, 11, 59, tzinfo=UTC)
    world.engine.clean_up(world.now)
    assert world.row("SELECT count(*) FROM signups")[0] == 1
    world.now += dt.timedelta(minutes=2)
    world.engine.clean_up(world.now)
    for table in ("signups", "alerts", "outbox"):
        assert world.row(f"SELECT count(*) FROM {table}")[0] == 0
    with open(world.db.path, "rb") as f:
        assert b"a@example.com" not in f.read()


def test_code_is_needed_to_see_a_name(world):
    bad = world.web.post("/find", data=dict(comp="7", code="WRONG1", bib="1", lang="en"))
    assert bad.status_code == 400 and "ALPHA" not in bad.text
    good = world.web.post("/find", data=dict(comp="7", code=world.code.lower(), bib="1", lang="en"))
    assert "ALPHA Asha" in good.text and "minor_consent" in good.text
    assert "No skater has bib 99" in world.web.post(
        "/find", data=dict(comp="7", code=world.code, bib="99", lang="en")).text
    for _ in range(25):
        last = world.web.post("/find", data=dict(comp="7", code="WRONG1", bib="1", lang="en"))
    assert "Too many tries" in last.text


def test_consent_rules(world):
    assert world.signup(consent=None).status_code == 400
    assert world.signup(minor_consent=None).status_code == 400
    assert world.signup(who="905|MEN", minor_consent=None).status_code == 200
    r = world.signup(who="907|MEN", minor_consent=None)  # the site shows no age
    assert r.status_code == 400 and "birth_year" in r.text
    assert world.signup(who="907|MEN", minor_consent=None, birth_year="2012").status_code == 400
    assert world.signup(who="907|MEN", minor_consent=None, birth_year="1990").status_code == 200
    today = dt.date(2026, 12, 26)
    assert is_minor(18, "", today) is None and is_minor(18, "2008", today) and not is_minor(18, "2007", today)


def test_at_most_three_followers(world):
    for n in range(3):
        assert world.signup(email=f"f{n}@example.com").status_code == 200
    assert "already has 3" in world.signup(email="f4@example.com").text
    assert world.signup(email="f1@example.com").status_code == 200  # again: replaces, does not add
    assert world.row("SELECT count(*) FROM signups WHERE active")[0] == 3


def test_email_code_wrong_and_expired(world):
    r = world.signup(verify=False)
    token = re.search(r'name="token" value="([^"]+)"', r.text)[1]
    otp = re.search(r"\d{6}", world.post()[0][1])[0]
    wrong = "000000" if otp != "000000" else "111111"
    for _ in range(5):
        assert world.web.post("/verify", data=dict(token=token, otp=wrong)).status_code == 400
    assert world.web.post("/verify", data=dict(token=token, otp=otp)).status_code == 400
    assert world.row("SELECT count(*) FROM signups WHERE active")[0] == 0


@pytest.mark.parametrize("bad", ["x", "a@b", "a@b.com\nBcc: c@d.com", "a@b.com,c@d.com"])
def test_bad_email_address(world, bad):
    assert world.signup(email=bad).status_code == 400


def test_stop_link_needs_the_button(world):
    world.signup()
    token = world.row("SELECT token FROM signups")[0]
    assert "Stop alerts?" in world.web.get(f"/stop/{token}").text
    assert world.row("SELECT count(*) FROM signups")[0] == 1
    world.web.post(f"/stop/{token}")
    assert world.row("SELECT count(*) FROM signups")[0] == 0


def test_hindi(world):
    world.signup(lang="hi")
    world.source.posted = 3
    assert world.step()[0][1] == "हीट 1, लेन 2: हीट्स, 500 m"
    assert messages.TEXT["en"].keys() == messages.TEXT["hi"].keys()
    for key, text in messages.TEXT["en"].items():
        if isinstance(text, str):
            assert set(re.findall(r"{\w+}", text)) == set(re.findall(r"{\w+}", messages.TEXT["hi"][key])), key


def test_admin_needs_password(world):
    assert world.web.get("/admin").status_code == 401
    ok = world.web.get("/admin", auth=("x", "secret"))
    assert world.code in ok.text
    world.web.post("/admin", auth=("x", "secret"), data=dict(comp="7", zone="Asia/Tokyo"))
    assert world.row("SELECT zone FROM competitions")[0] == "Asia/Tokyo"


def test_daily_limit_and_retry(world):
    world.signup()
    world.source.posted = 3
    world.engine.tick(world.now)
    world.cfg.daily_emails = 1  # the code email already used it
    assert world.post() == []
    world.cfg.daily_emails = 450

    class Down:
        def send(self, *a):
            raise smtplib.SMTPServerDisconnected
    deliver(world.db, Down(), world.now, 450)
    assert world.post() == []  # waits before the next try
    world.now += dt.timedelta(seconds=20)
    assert len(world.post()) == 1


def test_replay_of_the_made_up_competition(tmp_path):
    fakesite.save(str(tmp_path))
    assert run_replay(7, str(tmp_path))
