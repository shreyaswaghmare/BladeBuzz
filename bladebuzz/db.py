from __future__ import annotations

import datetime as dt
import hashlib
import os
import secrets
import sqlite3
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS competitions(
  id INTEGER PRIMARY KEY, season INTEGER, name TEXT, start TEXT, end TEXT, country TEXT,
  zone TEXT);
CREATE TABLE IF NOT EXISTS athletes(
  comp INTEGER NOT NULL, skater_id INTEGER NOT NULL, code TEXT NOT NULL UNIQUE, bib TEXT, name TEXT,
  category TEXT, PRIMARY KEY(comp, skater_id));
CREATE TABLE IF NOT EXISTS signups(
  token TEXT PRIMARY KEY, comp INTEGER NOT NULL, skater_id INTEGER NOT NULL, bib TEXT, name TEXT,
  category TEXT, role TEXT, lang TEXT, email TEXT, minor INTEGER, consent_at TEXT,
  active INTEGER NOT NULL DEFAULT 0, seen INTEGER NOT NULL DEFAULT 0,
  otp_hash TEXT, otp_expires TEXT, otp_tries INTEGER DEFAULT 0, created TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS one_per_email ON signups(comp, skater_id, email) WHERE active;
CREATE TABLE IF NOT EXISTS alerts(
  signup TEXT NOT NULL REFERENCES signups(token) ON DELETE CASCADE, round_key TEXT NOT NULL,
  race INTEGER, heat TEXT, lane TEXT, skates INTEGER DEFAULT 0, pending TEXT, result TEXT,
  PRIMARY KEY(signup, round_key));
CREATE TABLE IF NOT EXISTS outbox(
  id INTEGER PRIMARY KEY, signup TEXT REFERENCES signups(token) ON DELETE CASCADE,
  to_addr TEXT, subject TEXT, body TEXT, kind TEXT, priority INTEGER, stop_url TEXT,
  expires TEXT, next_try TEXT, tries INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sent(at TEXT);
CREATE TABLE IF NOT EXISTS progress(
  comp INTEGER PRIMARY KEY, race INTEGER, seen TEXT, exact INTEGER);
CREATE TABLE IF NOT EXISTS hits(key TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS health(key TEXT PRIMARY KEY, value TEXT);
"""
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_code() -> str:
    """An athlete code: easy to read out, hard to guess."""
    return "".join(secrets.choice(ALPHABET) for _ in range(6))


def iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def parse_iso(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s)


class Database:
    def __init__(self, folder: str):
        os.makedirs(folder, mode=0o700, exist_ok=True)
        self.path = os.path.join(folder, "bladebuzz.sqlite")
        with self.open() as c:
            c.executescript(SCHEMA)
        os.chmod(self.path, 0o600)
        self._salt = secrets.token_bytes(16)  # forgotten at every restart

    @contextmanager
    def open(self):
        """One transaction. Commits at the end, rolls back on an error."""
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA secure_delete=ON")  # overwrite deleted rows on disk
        try:
            c.execute("BEGIN IMMEDIATE")
            yield c
            if c.in_transaction:
                c.execute("COMMIT")
        except BaseException:
            if c.in_transaction:
                c.execute("ROLLBACK")
            raise
        finally:
            c.close()

    def save_competitions(self, comps, zones):
        with self.open() as c:
            for x in comps:
                c.execute(
                    """INSERT INTO competitions VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                    season=excluded.season, name=excluded.name, start=excluded.start, end=excluded.end,
                    country=excluded.country""",
                    (x.id, x.season, x.name, x.start.isoformat(), x.end.isoformat(), x.country,
                     zones.get(x.country)))

    def too_many(self, key: str, limit: int, minutes: int, now: dt.datetime) -> bool:
        """Counts a try and says whether it is over the limit. Keeps a hash, not the address."""
        key = hashlib.sha256(self._salt + key.encode()).hexdigest()
        with self.open() as c:
            c.execute("DELETE FROM hits WHERE at < ?", (iso(now - dt.timedelta(hours=1)),))
            c.execute("INSERT INTO hits VALUES(?,?)", (key, iso(now)))
            n = c.execute("SELECT count(*) FROM hits WHERE key=? AND at>=?",
                          (key, iso(now - dt.timedelta(minutes=minutes)))).fetchone()[0]
        return n > limit

    def note(self, key: str, value: str):
        with self.open() as c:
            c.execute("INSERT OR REPLACE INTO health VALUES(?,?)", (key, value))
