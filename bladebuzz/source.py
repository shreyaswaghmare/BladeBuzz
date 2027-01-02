"""Reads the two results sites, gently: one page at a time, never in a hurry."""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
from dataclasses import replace

import threading
import time
import urllib.request

from . import parser, parser_online

log = logging.getLogger("bladebuzz.source")

class SiteError(Exception):
    pass


class Fetcher:
    base = agent = ""
    pause = 0.5  # seconds between two pages

    def __init__(self):
        self._lock = threading.Lock()
        self._last = 0.0

    def _get(self, query: str, must_have: str) -> str:
        """Both sites now and then drop a request or answer with an error page: try twice."""
        try:
            return self._read(query, must_have)
        except SiteError:
            time.sleep(self.pause * 3)
            return self._read(query, must_have)

    def _read(self, query: str, must_have: str) -> str:
        with self._lock:
            time.sleep(max(0.0, self._last + self.pause - time.monotonic()))
            req = urllib.request.Request(self.base + query, headers={"User-Agent": self.agent})
            try:
                with urllib.request.urlopen(req, timeout=15) as r:
                    html = r.read(5_000_000).decode("utf-8", "replace")
            except OSError as e:
                raise SiteError(str(e)) from e
            finally:
                self._last = time.monotonic()
        if must_have not in html:
            raise SiteError("unexpected page")
        return html


class LiveSource(Fetcher):
    """Pages of shorttracklive.info."""
    base = "https://shorttracklive.info/index.php?"
    agent = "BladeBuzz/0.1"

    def home(self) -> str:
        return self._get("", "event-row-wrapper")

    def schedule(self, comp: int, season: int) -> str:
        return self._get(f"comp={comp}&cat=-1&categ=-1&m=6&saison={season}", 'id="mitte"')

    def participants(self, comp: int, season: int) -> str:
        return self._get(f"comp={comp}&cat=-1&categ=-1&m=9&saison={season}", 'id="mitte"')

    def live(self, comp: int, season: int) -> str:
        return self._get(f"comp={comp}&cat=-1&categ=-1&m=25&saison={season}", 'id="mitte"')

    def category(self, comp: int, season: int, cat: int, categ: int) -> str:
        return self._get(f"saison={season}&comp={comp}&cat={cat}&categ={categ}&m=1", 'id="mitte"')


class OnlineSource(Fetcher):
    """Pages of shorttrackonline.info."""
    base = "https://shorttrackonline.info/"
    agent = "Mozilla/5.0 (compatible; BladeBuzz/0.1)"

    def home(self) -> str:
        return self._get("live.php", "?comp=")

    def program(self, comp: int) -> str:
        return self._get(f"live.php?comp={comp}", "COMPETITION PROGRAM")

    def participants(self, comp: int) -> str:
        return self._get(f"live.php?comp={comp}&list=competitors", "LIST OF COMPETITORS")

    def round(self, href: str) -> str:
        return self._get(href, "racehead")


class _Cache:
    """Parses a page again only when it changed."""
    def __init__(self):
        self.pages = {}

    def parse(self, comp, what, html, fn):
        digest = hashlib.sha1(html.encode()).digest()
        old = self.pages.get((comp, what))
        if not old or old[0] != digest:
            old = self.pages[comp, what] = (digest, fn(html))
        return old[1]

    def forget(self, comp):
        for key in [k for k in self.pages if k[0] == comp]:
            del self.pages[key]


class LiveSite:
    """shorttracklive.info: one page for each category, with all its rounds."""
    name = "shorttracklive.info"
    offset = 0  # added to the site's competition numbers, so that two sites never clash

    def __init__(self, pages=None):
        self.pages, self.cache = pages or LiveSource(), _Cache()
        self.schedules = {}

    def competitions(self):
        return parser.parse_competitions(self.pages.home())

    def participants(self, comp):
        return parser.parse_participants(self.pages.participants(comp["id"], comp["season"]))

    def _schedule(self, comp, now):
        old = self.schedules.get(comp["id"])
        if old and now - old[0] < dt.timedelta(minutes=5):
            return old[1:]
        try:
            html = self.pages.schedule(comp["id"], comp["season"])
        except SiteError:
            if old:
                return old[1:]
            raise
        self.schedules[comp["id"]] = (now, parser.parse_schedule(html, dt.date.fromisoformat(comp["start"])),
                                     parser.parse_categories(html))
        return self.schedules[comp["id"]][1:]

    def read(self, comp, followed, now):
        """Returns the schedule, the races, and the categories that could be read."""
        cid, season = comp["id"], comp["season"]
        blocks, categories = self._schedule(comp, now)
        races, loaded = [], set()
        for name in sorted(followed & categories.keys()):
            try:
                html = self.pages.category(cid, season, *categories[name])
            except SiteError as e:  # one bad page must not stop the others
                log.warning("competition %s, one category: %s", cid, e)
                continue
            races += self.cache.parse(cid, name, html, parser.parse_races)
            loaded.add(name)
        try:
            live = self.cache.parse(cid, "live", self.pages.live(cid, season), parser.parse_races)
        except SiteError:
            live = []
        seen = {r.number for r in races}
        return blocks, races + [r for r in live if r.number not in seen], loaded

    def forget(self, cid):
        self.schedules.pop(cid, None)
        self.cache.forget(cid)


class OnlineSite:
    """shorttrackonline.info: a program that links to one page for each posted round."""
    name = "shorttrackonline.info"
    offset = 1_000_000

    def __init__(self, pages=None):
        self.pages, self.cache = pages or OnlineSource(), _Cache()
        self.rounds = {}  # (comp, link) -> [read at, races, was already finished the time before]

    def competitions(self):
        return [replace(c, id=c.id + self.offset) for c in parser_online.parse_competitions(self.pages.home())]

    def participants(self, comp):
        return parser_online.parse_participants(self.pages.participants(comp["id"] - self.offset))

    def read(self, comp, followed, now):
        cid = comp["id"]
        blocks, links = self.cache.parse(cid, "program", self.pages.program(cid - self.offset),
                                         parser_online.parse_program)
        races, complete, waiting = [], True, 0
        for link in links:
            old = self.rounds.get((cid, link.href))
            finished = bool(old) and bool(old[1]) and all(r.done for r in old[1])
            waiting += not finished
            # Read the next few rounds every time. Finished and far rounds change rarely.
            rest = old and now - old[0] < dt.timedelta(minutes=5) and (old[2] if finished else waiting > 4)
            if not rest:
                try:
                    found = self.cache.parse(cid, link.href, self.pages.round(link.href),
                                             lambda html, key=link.key: parser_online.parse_races(html, key))
                    old = self.rounds[cid, link.href] = [now, found, finished]
                except SiteError as e:
                    log.warning("competition %s, one round: %s", cid, e)
                    complete = complete and old is not None
            races += old[1] if old else []
        # Category names differ between the list of skaters and the races, so go by skater only.
        return blocks, races, None if complete else set()

    def forget(self, cid):
        self.cache.forget(cid)
        for key in [k for k in self.rounds if k[0] == cid]:
            del self.rounds[key]


class Sites:
    def __init__(self, *sites):
        self.all = sites or (LiveSite(), OnlineSite())

    def of(self, comp_id: int):
        return max((s for s in self.all if s.offset <= comp_id), key=lambda s: s.offset)
