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
        """The athlete signs in."""
        form = dict(comp="7", bib="1", who=who, email=email, consent="1", minor_consent="1", lang="en") | more
        return self._finish("/athlete/signup", form, verify)

    def follow(self, code, email, role="parent", verify=True, **more):
        """A parent or coach follows with the athlete code."""
        return self._finish("/follow/signup", dict(code=code, email=email, role=role, consent="1", lang="en") | more, verify)

    def _finish(self, path, form, verify):
        r = self.web.post(path, data={k: v for k, v in form.items() if v is not None})
        if not verify or r.status_code != 200:
            return r
        token = re.search(r'name="token" value="([^"]+)"', r.text)[1]
        otp = re.search(r"\d{6}", self.post()[-1][1])[0]
        r = self.web.post("/verify", data={"token": token, "otp": otp, "lang": form["lang"]}, follow_redirects=True)
        self.welcome = self.post()
        return r

    def count(self, table="signups WHERE active"):
        return self.row(f"SELECT count(*) FROM {table}")[0]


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
    for table in ("signups", "athletes", "alerts", "outbox"):
        assert world.row(f"SELECT count(*) FROM {table}")[0] == 0
    with open(world.db.path, "rb") as f:
        assert b"a@example.com" not in f.read()


def test_athlete_gets_a_code_on_the_profile_and_in_every_email(world):
    page = world.signup()
    code = world.row("SELECT code FROM athletes")[0]
    assert re.fullmatch(r"[A-Z2-9]{6}", code) and code in page.text and "1 of 3" in page.text
    assert "national association" in page.text
    assert code in world.welcome[0][1] and "/me/" in world.welcome[0][2]
    world.source.posted = 3
    assert f"Athlete code: {code}" in world.step()[0][2]


def test_parent_and_coach_need_the_code(world):
    world.signup()
    code = world.row("SELECT code FROM athletes")[0]
    bad = world.web.post("/follow", data=dict(code="WRONG1", lang="en"))
    assert bad.status_code == 400 and "ALPHA" not in bad.text and "not right" in bad.text
    assert "ALPHA Asha" in world.web.post("/follow", data=dict(code=f" {code.lower()} ", lang="en")).text
    page = world.follow(code, "coach@example.com", "coach")
    assert page.status_code == 200 and code in page.text and "a***" not in page.text  # not the athlete's address
    world.source.posted = 3
    mails = world.step()
    assert {m[0] for m in mails} == {"a@example.com", "coach@example.com"} and all(code in m[2] for m in mails)
    for _ in range(25):
        last = world.web.post("/follow", data=dict(code="WRONG1", lang="en"))
    assert "Too many tries" in last.text


def test_three_addresses_in_all(world):
    world.signup()
    code = world.row("SELECT code FROM athletes")[0]
    assert world.follow(code, "p1@example.com").status_code == 200
    late = world.follow(code, "p3@example.com", verify=False)
    token, otp = re.search(r'name="token" value="([^"]+)"', late.text)[1], re.search(r"\d{6}", world.post()[-1][1])[0]
    assert world.follow(code, "p2@example.com").status_code == 200
    assert "already has 3" in world.follow(code, "p4@example.com").text
    # Someone who asked for a code before the list was full does not get in either.
    assert "already has 3" in world.web.post("/verify", data=dict(token=token, otp=otp, lang="en")).text
    assert world.count() == 3


def test_only_one_person_can_be_the_athlete(world):
    world.signup()
    assert "already signed in" in world.signup(email="other@example.com").text
    code = world.row("SELECT code FROM athletes")[0]
    assert world.signup().status_code == 200  # the same address: back to the profile
    assert world.count() == 1 and world.row("SELECT code FROM athletes")[0] == code


def test_athlete_can_remove_a_follower_and_a_follower_cannot(world):
    world.signup()
    code = world.row("SELECT code FROM athletes")[0]
    world.follow(code, "p@example.com")
    tokens = {role: world.row("SELECT token FROM signups WHERE role=?", role)[0] for role in ("skater", "parent")}
    n = world.row("SELECT rowid FROM signups WHERE role='parent'")[0]
    assert world.web.post(f"/me/{tokens['parent']}/remove", data=dict(n=n)).status_code == 404
    mine = world.row("SELECT rowid FROM signups WHERE role='skater'")[0]
    world.web.post(f"/me/{tokens['skater']}/remove", data=dict(n=mine))
    assert world.count() == 2
    world.web.post(f"/me/{tokens['skater']}/remove", data=dict(n=n))
    assert world.count() == 1


def test_when_the_athlete_stops_everybody_stops(world):
    world.signup()
    code = world.row("SELECT code FROM athletes")[0]
    world.follow(code, "p@example.com")
    world.web.post(f"/stop/{world.row('SELECT token FROM signups WHERE role=?', 'skater')[0]}")
    assert world.count("signups") == world.count("athletes") == 0
    assert "not right" in world.web.post("/follow", data=dict(code=code, lang="en")).text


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
    assert "Test Cup" in ok.text
    world.signup()
    world.web.post("/admin", auth=("x", "secret"), data=dict(comp="7", bib="1"))
    assert world.count("athletes") == 0
    world.web.post("/admin", auth=("x", "secret"), data=dict(comp="7", zone="Asia/Tokyo"))
    assert world.row("SELECT zone FROM competitions")[0] == "Asia/Tokyo"


def test_daily_limit_and_retry(world):
    world.signup()
    world.source.posted = 3
    world.engine.tick(world.now)
    world.cfg.daily_emails = 2  # the code and the welcome email already used it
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
