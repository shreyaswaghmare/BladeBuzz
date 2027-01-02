"""Replays a finished competition as if it were live, and checks every alert.

The saved pages hold real names, many of them children's. They stay in replay/,
which git ignores. The report has counts only.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import random
import re
import statistics
import tempfile
from zoneinfo import ZoneInfo

from . import parser
from .config import Config
from .db import Database, iso
from .engine import Engine
from .mailer import deliver
from .source import LiveSite, Sites
from .timing import UTC, ZONES, build_plan

ROW = re.compile(r"(?s)<tr\b.*?</tr>")


def save_pages(source, comp_id, folder):
    comp = next(c for c in parser.parse_competitions(source.home()) if c.id == comp_id)
    out = os.path.join(folder, str(comp_id))
    os.makedirs(out, exist_ok=True)

    def save(name, html):
        with open(os.path.join(out, name), "w", encoding="utf-8") as f:
            f.write(html)
    save("home.html", source.home())
    schedule = source.schedule(comp_id, comp.season)
    save("schedule.html", schedule)
    save("participants.html", source.participants(comp_id, comp.season))
    for cat, categ in parser.parse_categories(schedule).values():
        save(f"cat_{cat}.html", source.category(comp_id, comp.season, cat, categ))


class ReplaySource:
    """Shows only what the site would have shown at a given moment."""

    def __init__(self, folder, comp_id, clock, seed=1):
        self.dir, self.clock = os.path.join(folder, str(comp_id)), clock
        self.comp = next(c for c in parser.parse_competitions(self.home()) if c.id == comp_id)
        self.zone = ZoneInfo(ZONES[self.comp.country])
        schedule = self._read("schedule.html")
        self.plan = build_plan(parser.parse_schedule(schedule, self.comp.start))
        self.pages = {}
        races = []
        for name, (cat, _) in parser.parse_categories(schedule).items():
            html = self._read(f"cat_{cat}.html")
            self.pages[cat] = self._split(html)
            races += parser.parse_races(html)
        self.races = {r.number: r for r in races}
        self._invent_times(random.Random(seed))

    def _read(self, name):
        with open(os.path.join(self.dir, name), encoding="utf-8") as f:
            return f.read()

    def _invent_times(self, rnd):
        """The site keeps no real start times, so make up a day that drifts from the plan."""
        self.start, self.result_at, self.posted, self.swapped = {}, {}, {}, {}
        drift, day, free = 0.0, None, None
        for n, slot in sorted(self.plan.items(), key=lambda x: x[1].order):
            if slot.start.date() != day:
                day, drift, free = slot.start.date(), rnd.uniform(0, 10), None
            drift = min(30, max(-5, drift + rnd.uniform(-1.2, 1.5)))
            planned = slot.start.replace(tzinfo=self.zone).astimezone(UTC)
            start = planned + dt.timedelta(minutes=drift)
            start = max(start, free) if free else start
            free = start + (slot.end - slot.start) * 0.7
            self.start[n] = start
            self.result_at[n] = free + dt.timedelta(minutes=1)
        first_of_day = {}
        for n, t in self.start.items():
            d = self.plan[n].start.date()
            first_of_day[d] = min(t, first_of_day.get(d, t))
        rounds = {}
        for r in self.races.values():
            stage = "FINAL" if r.round.startswith("FINAL") else r.round
            rounds.setdefault((r.category, r.distance_no), {}).setdefault(stage, []).append(r.number)
        for stages in rounds.values():
            previous = None
            for numbers in sorted(stages.values(), key=min):
                if previous is None:
                    posted = first_of_day[self.plan[numbers[0]].start.date()] - dt.timedelta(minutes=60)
                else:
                    posted = max(self.result_at[n] for n in previous) + dt.timedelta(minutes=2)
                for n in numbers:
                    self.posted[n] = posted
                    # In some races the first two lanes are posted wrong and corrected 4 minutes later.
                    if rnd.random() < 0.05 and self.start[n] - posted > dt.timedelta(minutes=30):
                        self.swapped[n] = posted + dt.timedelta(minutes=4)
                previous = numbers

    @staticmethod
    def _split(html):
        """The page in pieces: (race number or None, before the result, after it)."""
        parts, pos, race = [], 0, None
        for m in ROW.finditer(html):
            parts.append((None, html[pos:m.start()], None))
            row = m[0]
            head = re.search(r"RACE:&nbsp;(\d+)", row)
            if head:
                race = int(head[1])
            elif "colspan" in row and "skaterid" not in row:
                race = None
            blank = row
            if race and "skaterid" in row:
                cells = re.split(r"(?=<td\b)", row)
                # No place, no "qualified", and the word "seeded" across the time and speed cells.
                cells[1] = re.sub(r"(?s)>.*</td>", ">-</td>", cells[1])
                cells[2] = re.sub(r"(?s)>.*</td>", "></td>", cells[2])
                if "colspan" not in cells[8]:
                    del cells[9]
                cells[8] = "<td colspan='2'>seeded&nbsp;<small>&nbsp;</small></td>"
                blank = "".join(cells)
            parts.append((race, blank, row))
            pos = m.end()
        parts.append((None, html[pos:], None))
        return parts

    def home(self):
        return self._read("home.html")

    def schedule(self, comp, season):
        return self._read("schedule.html")

    def participants(self, comp, season):
        return self._read("participants.html")

    def live(self, comp, season):
        now = self.clock()
        done = [n for n in self.result_at if self.result_at[n] <= now]
        if not done:
            return '<div id="mitte"></div>'
        n = max(done, key=lambda x: self.plan[x].order)
        return next('<div id="mitte"><table>' + "".join(row for r, _, row in parts if r == n) + "</table></div>"
                    for parts in self.pages.values() if any(r == n for r, _, _ in parts))

    def category(self, comp, season, cat, categ):
        now, out = self.clock(), []
        for race, before, after in self.pages[cat]:
            if race is None:
                out.append(before if after is None else after)
            elif now >= self.posted[race]:
                if now < self.swapped.get(race, now):
                    before = re.sub(r"\(([12])\)</td>", lambda m: f"({3 - int(m[1])})</td>", before)
                out.append(after if now >= self.result_at[race] else before)
        return "".join(out)


class Collect:
    def __init__(self, clock):
        self.clock, self.mails = clock, []

    def send(self, to_addr, subject, body, stop_url=None):
        self.mails.append((self.clock(), to_addr, subject, body))


def run_replay(comp_id, folder, step=45) -> bool:
    logging.getLogger("bladebuzz").setLevel(logging.ERROR)
    now = [None]
    source = ReplaySource(folder, comp_id, lambda: now[0])
    minute = dt.timedelta(minutes=1)
    with tempfile.TemporaryDirectory(dir="/dev/shm" if os.path.isdir("/dev/shm") else None) as tmp:
        cfg = Config(data_dir=tmp, base_url="http://localhost", poll_seconds=step)
        db, mail = Database(tmp), Collect(lambda: now[0])
        engine = Engine(db, Sites(LiveSite(source)), cfg)
        now[0] = min(source.posted.values()) - 5 * minute
        engine.refresh_competitions(now[0])
        people = parser.parse_participants(source.participants(0, 0))
        with db.open() as c:
            for p in people:
                c.execute("INSERT INTO signups(token,comp,skater_id,bib,name,category,role,lang,email,minor,active,created)"
                          " VALUES(?,?,?,?,?,?,'other','en',?,0,1,?)",
                          (f"t{p.skater_id}|{p.category}", comp_id, p.skater_id, p.bib, p.name, p.category,
                           f"{p.skater_id}@replay.invalid", iso(now[0])))
        events = sorted([*source.posted.values(), *source.result_at.values(), *source.start.values()])
        while now[0] < events[-1] + 5 * minute:
            engine.tick(now[0])
            deliver(db, mail, now[0], 10**9)
            now[0] += dt.timedelta(seconds=step)
            upcoming = next(e for e in [*events, events[-1] + 6 * minute] if e >= now[0])
            latest = max((e for e in events if e < now[0]), default=now[0])
            if upcoming - now[0] > 60 * minute and now[0] - latest > 6 * minute:  # skip the night
                now[0] = upcoming - 30 * minute
        now[0] = dt.datetime.combine(source.comp.end, dt.time(12), UTC) + dt.timedelta(days=1)
        engine.tick(now[0])
        with db.open() as c:
            left = sum(c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("signups", "alerts", "outbox"))

    # Compare the emails with what really happened.
    got: dict[tuple, list] = {}
    for at, to, subject, body in mail.mails:
        race = int(re.search(r"^Event: (\d+)", body, re.M)[1])
        lane = re.search(r"^Lane: (\S+)", body, re.M)[1]
        kind = ("result" if ". Result" in subject else "change" if "(CHANGED)" in subject else
                "skates" if "Wear your skates!" in subject and "is in the next" not in body else "heat")
        got.setdefault((int(to.split("@")[0]), race), []).append(
            (kind, at, lane, "skates" in body.lower().split("event:")[0], body))
    wrong, delays, result_delays, leads = [], [], [], []
    for n, race in source.races.items():
        for e in race.entries:
            mails = got.pop((e.skater_id, n), [])
            of = {k: [m for m in mails if m[0] == k] for k in ("heat", "change", "skates", "result")}
            swapped = n in source.swapped and e.lane in ("1", "2")
            if [len(of[k]) for k in ("heat", "change", "result")] != [1, int(swapped), 1]:
                wrong.append((n, "number of emails"))
                continue
            if (of["change"] or of["heat"])[0][2] != e.lane:
                wrong.append((n, "lane"))
            if (e.time and f"Time: {e.time}" not in of["result"][0][4]) or \
                    (e.place and f"Place: {e.place}\n" not in of["result"][0][4]):
                wrong.append((n, "result"))
            warned = [m for m in mails if m[3] and m[0] != "result"]
            if len(warned) != 1 or warned[0][1] >= source.start[n]:
                wrong.append((n, "skates warning"))
            else:
                possible = (source.start[n] - source.posted[n]) >= 16 * minute
                leads.append(((source.start[n] - warned[0][1]) / minute, possible))
            delays.append((of["heat"][0][1] - source.posted[n]).total_seconds())
            result_delays.append((of["result"][0][1] - source.result_at[n]).total_seconds())
    normal = [x for x, ok in leads if ok]
    print(f"Competition {comp_id}: {len(source.races)} races, {len(people)} skaters, {len(mail.mails)} emails")
    print(f"Heat and lane email after posting: slowest {max(delays):.0f} seconds")
    print(f"Result email after posting: slowest {max(result_delays):.0f} seconds")
    if normal:
        q = statistics.quantiles(normal, n=20)
        print(f"Skates warning: middle {statistics.median(normal):.0f} min before the start, "
              f"9 in 10 between {q[0]:.0f} and {q[-1]:.0f} min, extremes {min(normal):.0f} and {max(normal):.0f}")
    print(f"Races posted under 16 min before the start: {sum(not ok for _, ok in leads)} warnings, sent at once")
    print(f"Lane corrections: {len(source.swapped)} races. Unexpected emails: {len(got)}. "
          f"Mistakes: {len(wrong)} {wrong[:5] if wrong else ''}")
    print(f"Personal data left after the competition: {left} rows")
    return not wrong and not got and not left
