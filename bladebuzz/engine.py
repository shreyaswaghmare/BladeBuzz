"""Watches competitions and decides who gets which email."""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
from zoneinfo import ZoneInfo

from . import messages, parser
from .db import iso, parse_iso
from .mailer import queue
from .source import SiteError
from .timing import ZONES, Progress, build_plan, estimate

log = logging.getLogger("bladebuzz.engine")


def is_over(end: str, now: dt.datetime) -> bool:
    """True once the last day has ended everywhere on earth."""
    last = dt.datetime.combine(dt.date.fromisoformat(end), dt.time(), dt.timezone.utc)
    return now >= last + dt.timedelta(days=1, hours=12)


class Engine:
    def __init__(self, db, source, cfg):
        self.db, self.source, self.cfg = db, source, cfg
        self._parsed = {}   # (comp, what) -> (hash, parsed page)
        self._schedule = {}  # comp -> (read at, plan, categories)
        self._next = {}      # comp -> when to look again
        self._listed = None

    def _parse(self, key, html, fn):
        digest = hashlib.sha1(html.encode()).digest()
        old = self._parsed.get(key)
        if not old or old[0] != digest:
            old = self._parsed[key] = (digest, fn(html))
        return old[1]

    # -- housekeeping ------------------------------------------------------
    def refresh_competitions(self, now):
        if self._listed and now - self._listed < dt.timedelta(hours=6):
            return
        self.db.save_competitions(parser.parse_competitions(self.source.home()), ZONES)
        self._listed = now

    def clean_up(self, now):
        """Consent ends with the competition: delete everything about its people."""
        with self.db.open() as c:
            for row in c.execute("SELECT id, end FROM competitions").fetchall():
                if is_over(row["end"], now):
                    # alerts and queued emails go with the sign-up (ON DELETE CASCADE)
                    c.execute("DELETE FROM signups WHERE comp=?", (row["id"],))
                    c.execute("DELETE FROM progress WHERE comp=?", (row["id"],))
                    for cache in (self._schedule, self._next):
                        cache.pop(row["id"], None)
                    for key in [k for k in self._parsed if k[0] == row["id"]]:
                        del self._parsed[key]
            c.execute("DELETE FROM hits WHERE at < ?", (iso(now - dt.timedelta(hours=1)),))
            c.execute("DELETE FROM signups WHERE NOT active AND created < ?",
                      (iso(now - dt.timedelta(hours=1)),))

    # -- watching ----------------------------------------------------------
    def tick(self, now):
        self.clean_up(now)
        try:
            self.refresh_competitions(now)
        except SiteError as e:
            log.warning("could not list competitions: %s", e)
        with self.db.open() as c:
            comps = c.execute(
                "SELECT * FROM competitions k WHERE start <= ? AND EXISTS"
                " (SELECT 1 FROM signups s WHERE s.comp=k.id AND s.active)",
                ((now + dt.timedelta(days=2)).date().isoformat(),)).fetchall()
        for comp in comps:
            if now < self._next.get(comp["id"], now):
                continue
            try:
                self.watch(comp, now)
                self.db.note(f"read {comp['id']}", iso(now))
            except SiteError as e:
                log.warning("competition %s: %s", comp["id"], e)
            except Exception:
                log.exception("competition %s", comp["id"])
            self._next[comp["id"]] = now + self._pause(comp, now)

    def _pause(self, comp, now):
        if comp["zone"]:
            local = now.astimezone(ZoneInfo(comp["zone"]))
            if local.hour < 6 or local.date().isoformat() < comp["start"] and local.hour < 12:
                return dt.timedelta(minutes=5)
        return dt.timedelta(seconds=self.cfg.poll_seconds)

    def _get_schedule(self, comp, now):
        old = self._schedule.get(comp["id"])
        if old and now - old[0] < dt.timedelta(minutes=5):
            return old
        try:
            html = self.source.schedule(comp["id"], comp["season"])
        except SiteError:
            if old:
                return old
            raise
        plan = build_plan(parser.parse_schedule(html))
        self._schedule[comp["id"]] = (now, plan, parser.parse_categories(html))
        return self._schedule[comp["id"]]

    def watch(self, comp, now):
        cid, season = comp["id"], comp["season"]
        _, plan, categories = self._get_schedule(comp, now)
        with self.db.open() as c:
            followed = {r[0] for r in c.execute(
                "SELECT DISTINCT category FROM signups WHERE comp=? AND active", (cid,))}
        races, loaded = [], set()
        for name in sorted(followed & categories.keys()):
            try:
                html = self.source.category(cid, season, *categories[name])
                races += self._parse((cid, name), html, parser.parse_races)
                loaded.add(name)
            except SiteError as e:  # one bad page must not stop the others
                log.warning("competition %s, one category: %s", cid, e)
        try:
            live = self._parse((cid, "live"), self.source.live(cid, season), parser.parse_races)
        except SiteError:
            live = []
        # Alerts are decided after all pages are read, so the time is the time now.
        with self.db.open() as c:
            progress = self._progress(c, comp, plan, races + live, now)
            lanes = {}  # skater -> their races
            for race in races:
                for e in race.entries:
                    lanes.setdefault((race.category, e.skater_id), []).append((race, e))
            sent = {}
            for a in c.execute("SELECT a.* FROM alerts a JOIN signups s ON s.token=a.signup WHERE s.comp=?", (cid,)):
                sent[a["signup"], a["round_key"]] = a
            for s in c.execute("SELECT * FROM signups WHERE comp=? AND active", (cid,)).fetchall():
                if s["category"] in loaded:
                    mine = lanes.get((s["category"], s["skater_id"]), [])
                    self._alert(c, comp, s, mine, sent, plan, progress, now)

    def _progress(self, c, comp, plan, races, now):
        cid = comp["id"]
        old = c.execute("SELECT * FROM progress WHERE comp=?", (cid,)).fetchone()
        done = [r.number for r in races if r.done and r.number in plan]
        if comp["zone"]:
            # A result typed into the wrong race must not make the event look hours ahead.
            limit = now.astimezone(ZoneInfo(comp["zone"])).replace(tzinfo=None) + dt.timedelta(hours=1)
            done = [n for n in done if plan[n].start <= limit]
        best = max(done, key=lambda n: plan[n].order, default=None)
        if best is not None and (not old or old["race"] not in plan
                                 or plan[best].order > plan[old["race"]].order):
            c.execute("INSERT OR REPLACE INTO progress VALUES(?,?,?,?)",
                      (cid, best, iso(now), int(old is not None)))
            return Progress(best, now, old is not None)
        if old is None:
            # Remember that we were here before the first race, so that its result counts as fresh.
            c.execute("INSERT INTO progress VALUES(?,?,?,0)", (cid, -1, iso(now)))
        return Progress(old["race"], parse_iso(old["seen"]), bool(old["exact"])) if old else None

    def _alert(self, c, comp, s, mine, sent, plan, progress, now):
        first_look = not s["seen"]
        for race, me in mine:
            old = sent.get((s["token"], race.round_key))
            outcome = f"{me.place}|{me.time}|{me.status}" if me.done else None
            if old is None:
                c.execute("INSERT INTO alerts(signup,round_key,race,heat,lane) VALUES(?,?,?,?,?)",
                          (s["token"], race.round_key, race.number, race.heat, me.lane))
            skates = bool(old and old["skates"])
            eta = estimate(plan, race.number, now, comp["zone"], progress)
            soon = eta is not None and eta - now <= dt.timedelta(minutes=self.cfg.warn_minutes)

            if outcome or race.done:
                if outcome and outcome != (old["result"] if old else None):
                    if first_look or (old and old["pending"] == outcome):
                        if not first_look:  # do not report races from before the sign-up
                            template = "result_changed" if old["result"] else "result"
                            self._send(c, comp, s, "result", template, race, me, eta, now)
                        column = "result"
                    else:
                        column = "pending"  # may still be typed in: send when it stays the same
                    c.execute(f"UPDATE alerts SET {column}=? WHERE signup=? AND round_key=?",
                              (outcome, s["token"], race.round_key))
                continue

            moved = old and (old["race"], old["heat"], old["lane"]) != (race.number, race.heat, me.lane)
            if old is None or moved:
                # If the race is close, one email says both things.
                self._send(c, comp, s, "change" if moved else "heat", "change" if moved else "heat",
                           race, me, eta, now, soon=soon)
                c.execute("UPDATE alerts SET race=?, heat=?, lane=?, skates=? WHERE signup=? AND round_key=?",
                          (race.number, race.heat, me.lane, int(skates or soon), s["token"], race.round_key))
            elif soon and not skates:
                self._send(c, comp, s, "skates", "skates", race, me, eta, now)
                c.execute("UPDATE alerts SET skates=1 WHERE signup=? AND round_key=?",
                          (s["token"], race.round_key))
        if first_look:
            c.execute("UPDATE signups SET seen=1 WHERE token=?", (s["token"],))

    def _send(self, c, comp, s, kind, template, race, me, eta, now, soon=False):
        stop = f"{self.cfg.base_url}/stop/{s['token']}"
        subject, body = messages.race_email(template, s, comp, race, me, eta, now, stop, soon)
        queue(c, now, kind, s["email"], subject, body, s["token"], stop)
