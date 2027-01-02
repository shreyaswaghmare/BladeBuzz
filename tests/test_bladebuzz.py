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
        form = dict(comp="7", bib="1", who=who, email=email, role="child", consent="1", minor_consent="1", lang="en") | more
        r = self.web.post("/signup", data={k: v for k, v in form.items() if v is not None}, follow_redirects=True)
        if not verify or r.status_code != 200 or form.get("me"):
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


def test_schedule_without_dates_counts_the_days():
    html = (fakesite.schedule().replace("Saturday, 26th of December, 2026", "")
            .replace("Ice Resurface (Track)", "Break 30 min"))
    assert all(b.day == dt.date(2026, 12, 26) for b in parser.parse_schedule(html, dt.date(2026, 12, 26)))
    assert build_plan(parser.parse_schedule(html, dt.date(2026, 12, 26)))[4].start == dt.datetime(2026, 12, 26, 11, 40)
    assert build_plan(parser.parse_schedule(html)) == {}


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
    assert (to, subject) == ("a@example.com", "Heat 1, lane 2, Heats, 500 m")
    assert "BRAVO Bela (Bib 2)" in body and "Event: 1\n" in body and "Category: JUNIOR E GIRLS, Heats, 500 m" in body and "not responsible for a missed race" in body
    assert world.step() == []  # only once
    world.source.lanes = {(1, 901): 1, (1, 902): 2}
    assert world.step()[0][1] == "Heat 1, lane 1 (CHANGED), Heats, 500 m"
    world.now = START - dt.timedelta(minutes=16)
    assert world.step(0) == []
    assert world.step(1)[0][1] == "Heat 1, lane 1. Wear your skates! Heats, 500 m"
    assert world.step(1) == []
    world.now = START + dt.timedelta(minutes=5)
    world.source.finished = 1
    assert world.step() == []  # wait until the result stays the same
    subject, body = world.step()[0][1:]
    assert subject == "Heat 1, lane 1. Result: place 1, Heats, 500 m" and "Time: 55.100" in body and "Next round: Final" in body
    world.source.posted, world.now = 6, START + dt.timedelta(minutes=30)
    subject, body = world.step()[0][1:]  # close already: heat and skates in one email
    assert subject.startswith("Heat 1, lane 2. Wear your skates! Final A") and world.step() == []


def test_coach_follows_a_young_athlete_without_the_parent_tick(world):
    assert world.signup(role="coach", minor_consent=None).status_code == 200
    assert world.row("SELECT role FROM signups WHERE active")[0] == "coach"


def test_name_leads_the_subject_when_following_two_athletes(world):
    page = world.signup()
    me = re.search(r"me=([\w-]+)", page.text)[1]
    world.signup(who="903|JUNIOR E GIRLS", me=me)
    world.post()
    world.signup(email="b@example.com")
    world.source.posted = 3
    assert sorted(m[:2] for m in world.step()) == [
        ("a@example.com", "ALPHA Asha: heat 1, lane 2, Heats, 500 m"),
        ("a@example.com", "CHARLIE Chand: heat 2, lane 1, Heats, 500 m"),
        ("b@example.com", "Heat 1, lane 2, Heats, 500 m")]
    with world.db.open() as c:
        c.execute("DELETE FROM signups WHERE email='a@example.com' AND skater_id=903")
    world.source.lanes = {(1, 901): 1, (1, 902): 2}
    assert "Heat 1, lane 1 (CHANGED), Heats, 500 m" in [m[1] for m in world.step() if m[0] == "a@example.com"]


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


def test_find_shows_the_name_for_a_bib(world):
    assert "ALPHA Asha" in world.web.post("/find", data=dict(comp="7", bib="01", lang="en")).text
    assert "No athlete has bib 99" in world.web.post("/find", data=dict(comp="7", bib="99", lang="en")).text


def test_follow_many_athletes_with_one_address(world):
    page = world.signup()
    assert "ALPHA Asha" in page.text and "/me/" in world.welcome[0][2]
    me = world.row("SELECT token FROM signups")[0]
    # From the person's own page there is no second email code, and no parent tick for someone else.
    for who in ("902|JUNIOR E GIRLS", "903|JUNIOR E GIRLS", "905|MEN", "905|MEN"):
        page = world.signup(who=who, me=me, role="other", email=None, consent=None, minor_consent=None)
        assert page.status_code == 200
    assert all(n in page.text for n in ("ALPHA", "BRAVO", "CHARLIE", "ECHO")) and world.count() == 4
    world.post()
    world.source.posted = 3
    mails = world.step()
    assert len(mails) == 4 and {m[0] for m in mails} == {"a@example.com"}


def test_many_people_can_follow_one_athlete(world):
    for n in range(6):
        assert world.signup(email=f"f{n}@example.com", role="other", minor_consent=None).status_code == 200
    world.source.posted = 3
    assert len(world.step()) == 6


def test_a_made_up_page_link_does_not_skip_the_email_check(world):
    assert world.signup(me="wrong", email=None, verify=False).status_code == 400
    assert world.count("signups") == 0


def test_signing_up_again_changes_nothing(world):
    world.signup()
    world.source.posted = 3
    assert len(world.step()) == 1
    world.signup()
    assert world.count() == 1 and world.step() == []


def test_stop_one_or_all(world):
    world.signup()
    me = world.row("SELECT token FROM signups")[0]
    world.signup(who="902|JUNIOR E GIRLS", me=me, role="other")
    world.signup(who="903|JUNIOR E GIRLS", me=me, role="other")
    page = world.web.post(f"/stop/{me}", data=dict(lang="en"), follow_redirects=True)
    assert "ALPHA" not in page.text and "BRAVO" in page.text and world.count() == 2
    left = world.row("SELECT token FROM signups")[0]
    assert "data is deleted" in world.web.post(f"/stop/{left}", data=dict(lang="en", all="1")).text
    assert world.count("signups") == 0


def test_consent_rules(world):
    assert world.signup(consent=None).status_code == 400
    assert world.signup(minor_consent=None).status_code == 400
    r = world.web.post("/find", data={"comp": "7", "bib": "1"})
    assert 'value="self"' not in r.text and 'value="child"' in r.text  # known to be under 18
    r = world.signup(role="self")
    assert r.status_code == 400 and 'value="self"' not in r.text and 'class="error"' not in r.text
    assert 'value="self"' not in world.signup(who="907|MEN", role="self", birth_year="2012").text
    assert world.signup(who="905|MEN", role="self", minor_consent=None).status_code == 200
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
    assert "Stop alerts for ALPHA Asha?" in world.web.get(f"/stop/{token}").text
    assert world.row("SELECT count(*) FROM signups")[0] == 1
    world.web.post(f"/stop/{token}")
    assert world.row("SELECT count(*) FROM signups")[0] == 0


def test_hindi(world):
    world.signup(lang="hi")
    world.source.posted = 3
    assert world.step()[0][1] == "हीट 1, लेन 2, हीट्स, 500 m"
    assert messages.TEXT["en"].keys() == messages.TEXT["hi"].keys()
    for key, text in messages.TEXT["en"].items():
        if isinstance(text, str):
            assert set(re.findall(r"{\w+}", text)) == set(re.findall(r"{\w+}", messages.TEXT["hi"][key])), key


def test_admin_needs_password(world):
    assert world.web.get("/admin").status_code == 401
    ok = world.web.get("/admin", auth=("x", "secret"))
    assert "Test Cup" in ok.text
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
