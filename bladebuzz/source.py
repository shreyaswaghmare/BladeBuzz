"""Fetches pages from shorttracklive.info, gently: one at a time, never in a hurry."""
from __future__ import annotations

import threading
import time
import urllib.request


class SiteError(Exception):
    pass


class LiveSource:
    base = "https://shorttracklive.info/index.php"
    pause = 0.5

    def __init__(self):
        self._lock = threading.Lock()
        self._last = 0.0

    def _get(self, query: str, must_have: str) -> str:
        with self._lock:
            time.sleep(max(0.0, self._last + self.pause - time.monotonic()))
            req = urllib.request.Request(f"{self.base}?{query}", headers={"User-Agent": "BladeBuzz/0.1"})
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
