"""Turns shorttrackonline.info pages into the same objects as parser.py. No network here."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

from .parser import MONTHS, Block, Competition, Entry, Participant, Race, _clean

COUNTRIES = {
    "netherlands": "ned", "belgium": "bel", "luxembourg": "lux", "germany": "ger", "france": "fra", "italy": "ita",
    "great britain": "gbr", "united kingdom": "gbr", "austria": "aut", "switzerland": "sui", "poland": "pol",
    "hungary": "hun", "czech republic": "cze", "czechia": "cze", "slovakia": "svk", "slovenia": "slo",
    "croatia": "cro", "serbia": "srb", "bulgaria": "bul", "romania": "rou", "norway": "nor", "sweden": "swe",
    "finland": "fin", "denmark": "den", "latvia": "lat", "lithuania": "ltu", "estonia": "est", "ukraine": "ukr",
    "turkey": "tur", "india": "ind", "japan": "jpn", "south korea": "kor", "korea": "kor", "china": "chn",
    "new zealand": "nzl", "canada": "can", "australia": "aus", "u.s.a.": "usa", "usa": "usa",
}
# English and Dutch names as the site writes them.
ROUNDS = [("quarter", "QUARTER-FINAL"), ("kwart", "QUARTER-FINAL"), ("semi", "SEMI-FINAL"), ("halve", "SEMI-FINAL"),
          ("super", "SUPER FINAL"), ("heat", "HEATS"), ("final", "FINAL")]
STATUS = {"DNF": "no finish", "DNS": "no start", "PEN": "penalty"}


@dataclass(frozen=True)
class Link:
    """A round whose start list or result is posted."""
    href: str
    first: int  # number of its first race

    @property
    def key(self) -> str:
        """The round without its groups: organisers merge and split groups during the day."""
        return re.sub(r"&g[12]=\d+", "", self.href)


def _month(name: str) -> int:
    return next(i for i, m in enumerate(MONTHS, 1) if m.startswith(name.lower()[:3]))


def parse_dates(text: str) -> tuple[dt.date, dt.date] | None:
    """"30 Dec 2026", "2-3 Jan 2027", "31 Mar-1 Apr 2007"."""
    m = re.fullmatch(r"(\d+)(?: ([A-Za-z]{3,}))?(?: (\d{4}))?(?: ?- ?(\d+) ([A-Za-z]{3,}))? ?(\d{4})?", text.strip())
    if not m:
        return None
    d1, m1, y1, d2, m2, y2 = m.groups()
    try:
        year = int(y2 or y1)
        end = dt.date(year, _month(m2 or m1), int(d2 or d1))
        start = dt.date(int(y1 or year), _month(m1 or m2), int(d1))
        if start > end:
            start = start.replace(year=year - 1)
        return start, end
    except (ValueError, TypeError, StopIteration):
        return None


def parse_competitions(html: str) -> list[Competition]:
    out = []
    for o in BeautifulSoup(html, "lxml").find_all("option"):
        link = re.fullmatch(r"\?comp=(\d+)", o.get("value", ""))
        parts = _clean(o.get_text()).rsplit(", ", 2)
        dates = parse_dates(parts[-1]) if link and len(parts) == 3 else None
        if dates:
            out.append(Competition(int(link[1]), 0, f"{parts[0]}, {parts[1]}", *dates,
                                   COUNTRIES.get(parts[1].strip().lower(), "")))
    return out


def _skater_id(row) -> int | None:
    a = row.find("a", href=re.compile(r"skaterbio\.php\?id=\d+"))
    return int(re.search(r"id=(\d+)", a["href"])[1]) if a else None


def parse_participants(html: str) -> list[Participant]:
    """A skater can be listed in several categories; once is enough here."""
    out, category = {}, ""
    for tag in BeautifulSoup(html, "lxml").find_all(["h3", "tr"]):
        if tag.name == "h3":
            category = _clean(tag.get_text())
        elif not tag.find("table") and (sid := _skater_id(tag)):
            cells = [_clean(td.get_text()) for td in tag.find_all("td")]
            if len(cells) >= 4 and cells[1]:
                out.setdefault(sid, Participant(cells[1], cells[3], sid, category, None))
    return list(out.values())


def parse_program(html: str) -> tuple[list[Block], list[Link]]:
    """The schedule. Races are numbered through the whole competition."""
    blocks, links, day, number = [], [], None, 1
    for tag in BeautifulSoup(html, "lxml").find_all(["h3", "tr"]):
        text = _clean(tag.get_text(" "))
        if tag.name == "h3":
            if m := re.fullmatch(r"\w+, (\d+) (\w+) (\d{4})", text):
                day = dt.date(int(m[3]), _month(m[2]), int(m[1]))
            continue
        cells = tag.find_all("td", recursive=False)
        if tag.find("table") or day is None or len(cells) < 6:
            continue
        words = [_clean(c.get_text(" ")) for c in cells]
        t = re.fullmatch(r"(\d{1,2}):(\d\d)", words[0])
        time = dt.time(int(t[1]) % 24, int(t[2])) if t else None
        count = next((int(m[1]) for w in words if (m := re.fullmatch(r"(\d+) Races?", w))), 0)
        label = next((w for w in words[1:] if w), "")
        if count:
            dist = re.search(r"(\d{3,}) ?m", label)
            blocks.append(Block(day, time, number, number + count - 1, label, int(dist[1]) if dist else 0))
            a = tag.find("a", href=re.compile(r"^compresult\.php\?.*round="))
            if a:
                links.append(Link(re.sub(r"&reload=.*$", "", a["href"]), number))
            number += count
        elif label and not label.startswith("- "):
            blocks.append(Block(day, time, None, None, label))
    return blocks, links


def round_code(text: str) -> str:
    low = text.lower()
    return next((code for word, code in ROUNDS if word in low), text)


HEAD = re.compile(r"^(?P<round>.*?) (?P<dist>\d+ ?(?:meter|m)\b(?: (?:TT|SF|Relay|TimeTrial))?(?: ?\(\d+\)|\.)?) (?P<cat>.+)$")


def parse_races(html: str, key: str = "") -> list[Race]:
    soup = BeautifulSoup(html, "lxml")
    head = soup.find("td", class_="racehead")
    title = _clean(head.get_text(" ")) if head else ""
    m = HEAD.match(title)
    round_, distance, category = (round_code(m["round"]), m["dist"].rstrip("."), m["cat"]) if m else (title, "", "")
    distance = re.sub(r" meter\b", " m", distance)
    goal = re.search(r"qualif(?:y|ies) for the (.+?), total", _clean(soup.get_text(" ")))
    following = round_code(goal[1]) if goal else "?"
    races, groups = [], []
    for table in soup.find_all("table", class_="race"):
        th = table.find("th")
        m = re.match(r"Race (\d+)(?:, \w+ (\d+))?(?: \((\d+) of \d+\))?", _clean(th.get_text(" "))) if th else None
        if not m:
            continue
        race = Race(int(m[1]), m[3] or "1", "", category, round_, distance, "", key=key)
        for tr in table.find_all("tr"):
            sid = _skater_id(tr)
            cells = [_clean(td.get_text()) for td in tr.find_all("td")]
            if sid is None or len(cells) < 9:
                continue
            outcome = cells[6]
            is_time = re.fullmatch(r"(?:\d+:)?\d+\.\d+", outcome)
            status = "" if is_time or outcome in ("", "-") else STATUS.get(outcome, outcome)
            race.entries.append(Entry(
                bib=cells[2], name=cells[4], skater_id=sid, lane=cells[1], place=cells[0].rstrip("."),
                qualified=following if cells[8] else "", time=outcome if is_time else "", status=status))
        races.append(race)
        groups.append(m[2])
    if len(set(groups)) > 1:  # several finals on one page: Group 1 is the best one
        for race, group in zip(races, groups):
            race.round = f"{race.round} (Group {group})"
    return races
