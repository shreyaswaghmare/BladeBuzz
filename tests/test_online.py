import datetime as dt

import fakeonline
import pytest
from test_bladebuzz import World

from bladebuzz import parser_online as online
from bladebuzz.source import LiveSite, OnlineSite, SiteError, Sites
from bladebuzz.timing import UTC, Progress, build_plan, estimate


@pytest.mark.parametrize("text, start, end", [
    ("30 Dec 2026", (2026, 12, 30), (2026, 12, 30)), ("2-3 Jan 2027", (2027, 1, 2), (2027, 1, 3)),
    ("30 Oct-1 Nov 2026", (2026, 10, 30), (2026, 11, 1)), ("30 Dec-2 Jan 2027", (2026, 12, 30), (2027, 1, 2))])
def test_dates(text, start, end):
    assert online.parse_dates(text) == (dt.date(*start), dt.date(*end))


def test_program_and_races():
    blocks, links = online.parse_program(fakeonline.program(3))
    assert [x.first for x in links] == [1, 3]
    assert build_plan(blocks)[1].start.hour == 11  # not the 9:00 registration
    race = online.parse_races(fakeonline.semi(True))[0]
    assert (race.number, race.heat, race.round, race.distance, race.category) == (1, "1", "SEMI-FINAL", "500 m", "Group A")
    asha, bela = race.entries
    assert (asha.bib, asha.lane, asha.place, asha.time, asha.qualified) == ("21", "2", "1", "45.100", "FINAL")
    assert (bela.status, bela.time, bela.place) == ("penalty", "", "")
    assert not any(e.done for r in online.parse_races(fakeonline.semi(False)) for e in r.entries)


def test_two_finals_on_one_page_get_their_group():
    html = "<table><tr><td class='racehead'>Final 500 meter Group A</td></tr></table>" + \
        fakeonline.race(5, 1, [], group=2) + fakeonline.race(6, 1, [], group=1)
    assert [r.round for r in online.parse_races(html)] == ["FINAL (Group 2)", "FINAL (Group 1)"]


def test_whole_way_from_signup_to_result(tmp_path):
    w = World(tmp_path)
    pages = fakeonline.FakeOnline()
    w.sites.all = (LiveSite(w.source), OnlineSite(pages))
    w.now = dt.datetime(2026, 12, 30, 8, 0, tzinfo=UTC)  # 9:00 at the rink
    w.engine._listed.clear()
    w.engine.refresh_competitions(w.now)
    comp = w.row("SELECT * FROM competitions WHERE id=1000009")
    assert comp["zone"] == "Europe/Amsterdam"
    assert w.row("SELECT count(*) FROM competitions WHERE name LIKE 'Old%'")[0] == 0
    form = dict(comp="1000009", who="11|Group A")
    assert "birth_year" in w.signup(**form).text  # this site shows no ages
    assert w.signup(**form, birth_year="2015").status_code == 200
    assert w.step() == []
    pages.posted = 1
    assert w.step()[0][1] .endswith(": heat 1, lane 2, Semi-final, 500 m")
    w.now = dt.datetime(2026, 12, 30, 9, 45, tzinfo=UTC)
    assert w.step()[0][1].endswith(": heat 1, lane 2. Wear your skates! Semi-final, 500 m")
    pages.done = True
    w.step()
    subject, body = w.step()[0][1:]
    assert subject.endswith(". Result: place 1, Semi-final, 500 m") and "Next round: Final" in body


def test_merged_groups_are_a_change_not_a_new_race():
    a, b = (online.Link(f"compresult.php?comp=9&cat=1&dist=4&round=5&g1={g}&g2={g}", 1) for g in (1, 2))
    assert a.key == b.key


def test_many_results_at_once_do_not_delay_the_warning():
    blocks, _ = online.parse_program(fakeonline.program(3))
    plan = build_plan(blocks)
    planned = plan[2].start.replace(tzinfo=UTC) - dt.timedelta(hours=1)
    late = planned + dt.timedelta(minutes=-1)  # the result of race 1 was posted long after it ended
    after = estimate(plan, 2, late, "Europe/Amsterdam", Progress(1, late, True))
    batch = estimate(plan, 2, late, "Europe/Amsterdam", Progress(1, late, False))
    assert batch <= planned and batch <= after


def test_both_sites_are_told_apart():
    a, b = LiveSite(object()), OnlineSite(object())
    assert Sites(a, b).of(1135) is a and Sites(a, b).of(1_004_842) is b


def test_one_site_down_does_not_stop_the_other(tmp_path):
    w = World(tmp_path)

    class Down(fakeonline.FakeOnline):
        def home(self): raise SiteError("down")
    w.sites.all = (OnlineSite(Down()), LiveSite(w.source))
    w.signup()
    w.source.posted = 3
    assert len(w.step()) == 1
