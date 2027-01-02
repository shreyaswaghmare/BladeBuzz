"""Estimates when a race starts.

The site prints a time only for some blocks of races. Races in between are spread
over the gap, then moved by how far ahead or behind the event really is.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from .parser import Block

UTC = dt.timezone.utc

# Countries with one time zone, by the code the site uses for flags. For others
# (USA, Canada, Australia...) the organiser picks the zone on the admin page.
ZONES = {
    "ind": "Asia/Kolkata", "hun": "Europe/Budapest", "pol": "Europe/Warsaw", "svk": "Europe/Bratislava",
    "cze": "Europe/Prague", "aut": "Europe/Vienna", "ger": "Europe/Berlin", "ned": "Europe/Amsterdam", "lux": "Europe/Luxembourg",
    "bel": "Europe/Brussels", "fra": "Europe/Paris", "ita": "Europe/Rome", "gbr": "Europe/London",
    "nor": "Europe/Oslo", "swe": "Europe/Stockholm", "fin": "Europe/Helsinki", "den": "Europe/Copenhagen",
    "lat": "Europe/Riga", "ltu": "Europe/Vilnius", "est": "Europe/Tallinn", "ukr": "Europe/Kyiv",
    "rou": "Europe/Bucharest", "bul": "Europe/Sofia", "srb": "Europe/Belgrade", "cro": "Europe/Zagreb",
    "slo": "Europe/Ljubljana", "bih": "Europe/Sarajevo", "tur": "Europe/Istanbul", "sui": "Europe/Zurich",
    "phi": "Asia/Manila", "sgp": "Asia/Singapore", "mas": "Asia/Kuala_Lumpur", "tha": "Asia/Bangkok",
    "jpn": "Asia/Tokyo", "kor": "Asia/Seoul", "chn": "Asia/Shanghai", "hkg": "Asia/Hong_Kong",
    "tpe": "Asia/Taipei", "uae": "Asia/Dubai", "nzl": "Pacific/Auckland", "irl": "Europe/Dublin",
}


@dataclass
class Slot:
    order: int
    start: dt.datetime  # local time at the rink, without zone
    end: dt.datetime
    break_id: int  # goes up after every long break (lunch, ceremony)


def _long_break(b: Block) -> bool:
    return b.first is None and any(w in b.label.lower() for w in ("lunch", "award", "ceremon", "dinner", "break", "pause", "pauze", "prijsuitreiking", "siegerehrung"))


def _minutes(b: Block) -> list[float]:
    if b.first is not None:
        return [2.5 + b.distance_m / 500] * (b.last - b.first + 1)
    if _long_break(b):
        given = re.search(r"(\d+) ?min", b.label.lower())  # "Break 30 min"
        return [float(given[1]) if given else 45.0]
    label = b.label.lower()
    return [10.0] if any(w in label for w in ("resurf", "ice res", "ijsverz", "eis")) else [0.0]


def build_plan(blocks: list[Block]) -> dict[int, Slot]:
    plan: dict[int, Slot] = {}
    order = breaks = 0
    days: dict[dt.date, list[Block]] = {}
    for b in blocks:
        if b.day:
            days.setdefault(b.day, []).append(b)
    for day, items in days.items():
        breaks += 1
        # Cumulative minutes at the start of every block, and the printed times.
        offsets, total = [], 0.0
        for b in items:
            offsets.append(total)
            total += sum(_minutes(b))
        anchors: list[tuple[float, float]] = []  # (offset, minutes after midnight)
        for b, off in zip(items, offsets):
            if b.time:
                clock = b.time.hour * 60 + b.time.minute
                if anchors and off == anchors[-1][0] and clock > anchors[-1][1]:
                    anchors.pop()  # "9:00 Registration" before "10:15 first race"
                if not anchors or (clock > anchors[-1][1] and off > anchors[-1][0]):
                    anchors.append((off, clock))
        if not anchors:
            continue

        def clock_at(x: float) -> dt.datetime:
            prev = anchors[0]
            minutes = prev[1] + (x - prev[0])
            for a, b in zip(anchors, anchors[1:]):
                if a[0] <= x <= b[0]:
                    minutes = a[1] + (x - a[0]) * (b[1] - a[1]) / (b[0] - a[0])
                    break
            else:
                if x > anchors[-1][0]:
                    minutes = anchors[-1][1] + (x - anchors[-1][0])
            return dt.datetime.combine(day, dt.time()) + dt.timedelta(minutes=minutes)

        for b, off in zip(items, offsets):
            if _long_break(b):
                breaks += 1
            if b.first is None:
                continue
            for i, length in enumerate(_minutes(b)):
                x = off + i * length
                plan[b.first + i] = Slot(order, clock_at(x), clock_at(x + length), breaks)
                order += 1
    return plan


@dataclass
class Progress:
    """The latest finished race, and when we saw its result."""
    race: int
    seen: dt.datetime
    exact: bool  # False when it may have ended long before: first look, or many results posted at once


def estimate(plan: dict[int, Slot], race: int, now: dt.datetime, zone: str | None,
             progress: Progress | None) -> dt.datetime | None:
    """Expected start in UTC, or None when nothing is known yet."""
    slot = plan.get(race)
    if not slot:
        return None
    planned = slot.start.replace(tzinfo=ZoneInfo(zone)).astimezone(UTC) if zone else None
    last = plan.get(progress.race) if progress else None
    if last and last.start.date() == slot.start.date() and last.order < slot.order:
        eta = progress.seen + (slot.start - last.end)
        if planned and not progress.exact:
            eta = min(eta, planned)  # rather warn too early than too late
        if planned and last.break_id != slot.break_id:
            eta = max(eta, planned)  # nobody races before the printed time after lunch
        return max(eta, now)
    return max(planned, now) if planned else None
