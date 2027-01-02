"""Turns shorttracklive.info pages into plain Python objects. No network here."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup

WS = re.compile(r"\s+")


def _clean(text: str) -> str:
    return WS.sub(" ", text.replace("\xa0", " ")).strip()


def _cell(td) -> str:
    """Cell text. Cells often hold a full and a short version; keep the full one."""
    full = td.find("span", class_="sklive-full")
    return _clean((full or td).get_text(" "))


def _main(html: str):
    soup = BeautifulSoup(html, "lxml")
    return soup.find(id="mitte") or soup


@dataclass(frozen=True)
class Competition:
    id: int
    season: int
    name: str
    start: dt.date
    end: dt.date
    country: str  # three letters, lower case, from the flag


@dataclass(frozen=True)
class Participant:
    bib: str
    name: str
    skater_id: int
    category: str
    age: int | None


@dataclass
class Entry:
    bib: str
    name: str
    skater_id: int
    lane: str
    place: str
    qualified: str
    time: str
    status: str

    @property
    def done(self) -> bool:
        """True once the site shows an outcome. A bare "NT" without a place is not one."""
        return bool(self.place or self.time or self.status)


@dataclass
class Race:
    number: int
    heat: str
    distance_no: str
    category: str
    round: str
    distance: str
    qualifiers: str
    entries: list[Entry] = field(default_factory=list)
    key: str = ""

    @property
    def round_key(self) -> str:
        return self.key or f"{self.distance_no}|{self.category}|{self.round}|{self.distance}"

    @property
    def done(self) -> bool:
        """A skater can be marked "no start" before the race, so one status is not enough."""
        return any(e.place or e.time for e in self.entries) or (
            bool(self.entries) and all(e.done for e in self.entries))


@dataclass
class Block:
    """One line of the schedule: some races, or a break."""
    day: dt.date | None
    time: dt.time | None
    first: int | None
    last: int | None
    label: str
    distance_m: int = 0


COMP_LINK = re.compile(r"comp=(\d+)&m=0&saison=(\d+)")
COMP_TEXT = re.compile(r"(\d\d)\.(\d\d)\.\s*-\s*(\d\d)\.(\d\d)\.(\d{4}),\s*(.+)")


def parse_competitions(html: str) -> list[Competition]:
    found = []
    for row in _main(html).find_all("tr", class_="event-row-wrapper"):
        a = row.find("a", class_="event-title")
        link = COMP_LINK.search(a.get("href", "")) if a else None
        text = COMP_TEXT.match(_clean(a.get_text(" "))) if a else None
        if not link or not text:
            continue
        d1, m1, d2, m2, year, name = text.groups()
        try:
            end = dt.date(int(year), int(m2), int(d2))
            start = dt.date(end.year - (int(m1) > end.month), int(m1), int(d1))
        except ValueError:
            continue
        flag = row.find("img", src=re.compile(r"/flags/"))
        country = re.search(r"/flags/(\w+)\.", flag["src"]).group(1).lower() if flag else ""
        name = re.sub(r"\s*-?\s*\b(Live Stream|Live)$", "", name).strip(" ,")
        found.append(Competition(int(link[1]), int(link[2]), name, start, end, country))
    return found


def parse_categories(html: str) -> dict[str, tuple[int, int]]:
    """Category name -> (cat, categ) from the side menu."""
    out = {}
    for a in BeautifulSoup(html, "lxml").find_all("a", href=True):
        m = re.search(r"&cat=(\d+)&categ=(\d+)&m=1$", a["href"])
        if m:
            out[_clean(a.get_text(" "))] = (int(m[1]), int(m[2]))
    return out


def _skater(td) -> tuple[int, str] | None:
    a = td.find("a", href=re.compile(r"skaterid=\d+"))
    if not a:
        return None
    # Skaters with one name are listed as "- Name".
    name = re.sub(r"^-\s+", "", _clean(a.get_text(" ")))
    return int(re.search(r"skaterid=(\d+)", a["href"])[1]), name


def parse_participants(html: str) -> list[Participant]:
    out, category = [], ""
    for tr in _main(html).find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) == 1 and tr.find("strong"):
            category = _clean(cells[0].get_text(" "))
        elif len(cells) >= 7 and (who := _skater(cells[3])):
            age = re.fullmatch(r"A(\d\d)", _clean(cells[6].get_text()))
            out.append(Participant(_clean(cells[2].get_text()).rstrip("."), who[1], who[0],
                                   category, int(age[1]) if age else None))
    return out


ROUND = re.compile(
    r"^(?P<cat>.+?)\s+(?P<round>(?:\S*HEATS?|PRELIMINAR\w*|REPECHAGE.*?|RANKING.*?|"
    r"(?:EIGHTH|QUARTER|SEMI)-?\s?FINALS?|FINALS?(?:\s[A-Z])?|\d+\. ROUND)(?:\s.*?)?)\s+(?P<dist>\d+\s?m\b.*)$")


def _heading(b) -> tuple[str, str, str]:
    """"JUNIOR A MEN  FINAL B  1000 m" -> parts. The site separates them with two hard spaces."""
    parts = [_clean(p) for p in re.split(r"\xa0{2,}", b.get_text()) if _clean(p)]
    if len(parts) >= 3:
        return parts[0], parts[1], parts[-1]
    m = ROUND.match(_clean(b.get_text()))
    return (m["cat"], m["round"], m["dist"]) if m else (_clean(b.get_text()), "", "")


def parse_races(html: str) -> list[Race]:
    """Reads a category page (m=1), one round (m=7) or the live page (m=25)."""
    races: list[Race] = []
    distance_no, head, qualifiers = "", ("", "", ""), ""
    race = None
    for tr in _main(html).find_all("tr"):
        cells = tr.find_all("td", recursive=False)
        text = _clean(tr.get_text(" "))
        if len(cells) == 1:
            if m := re.match(r"RACE: ?(\d+).*?HEAT: ?(\w+)", text):
                race = Race(int(m[1]), m[2], distance_no, *head, qualifiers)
                races.append(race)
            elif m := re.fullmatch(r"(\d+)\. Distance", text):
                distance_no, race = m[1], None
            elif b := cells[0].find("b"):
                head, race = _heading(b), None
                q = re.search(r"Qualifiers: ?(.*)$", text)
                qualifiers = q[1] if q else ""
        elif race is not None and len(cells) >= 8 and (who := _skater(cells[4])):
            raw = _clean(cells[7].get_text(" "))
            m = re.match(r"((?:\d+:)?\d+\.\d+)?\s*(?:NT\b)?\s*(.*)$", raw)
            time = m[1] or ""
            if time and not float(time.replace(":", "")):
                time = ""
            race.entries.append(Entry(
                bib=_clean(cells[3].get_text()).rstrip("."), name=who[1], skater_id=who[0],
                lane=_clean(cells[2].get_text()).strip("()"),
                place=_clean(cells[0].get_text()).strip("-"),
                qualified=_clean(cells[1].get_text()), time=time,
                status="" if m[2].lower() == "seeded" else m[2]))  # "seeded": listed, not raced yet
    return races


DAY = re.compile(r"(\d{1,2})\w\w of (\w+), (\d{4})")
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]


def parse_schedule(html: str, start: dt.date | None = None) -> list[Block]:
    """Some organisers leave the date out of "2. DAY". Then the days are counted from `start`."""
    out, day = [], None
    for tr in _main(html).find_all("tr"):
        if tr.get("id") == "expl":
            continue
        cells = [_cell(td) for td in tr.find_all("td", recursive=False)]
        if len(cells) < 4:
            continue
        number = re.match(r"(\d+) ?\. ?D ?A ?Y\b", cells[2])
        if m := DAY.search(cells[3]):
            if m[2].lower() in MONTHS:
                day = dt.date(int(m[3]), MONTHS.index(m[2].lower()) + 1, int(m[1]))
            continue
        if number:
            day = start + dt.timedelta(days=int(number[1]) - 1) if start else None
            continue
        t = re.fullmatch(r"(\d{1,2}):(\d\d)", cells[0])
        time = dt.time(int(t[1]) % 24, int(t[2])) if t else None
        r = re.fullmatch(r"(\d+)(?: - (\d+))?", cells[1])
        if r:
            dist = re.search(r"(\d+)\s?m", cells[3])
            out.append(Block(day, time, int(r[1]), int(r[2] or r[1]), cells[2],
                             int(dist[1]) if dist else 0))
        elif cells[2]:
            out.append(Block(day, time, None, None, cells[2]))
    return out
