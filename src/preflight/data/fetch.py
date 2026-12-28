"""A polite, cached download: at most one request per second, and never the same URL twice.

Sources here publish no rate limit, so we keep to a slow one. Everything is cached on disk
because parsing changes often, and changing it must not mean asking NASA for the files again.
"""

from __future__ import annotations

import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from http.client import HTTPException
from pathlib import Path

# Generic on purpose: it says what we are without naming a person or a repository.
USER_AGENT = "preflight-research/0.1"
SECONDS_BETWEEN = 1.0
TIMEOUT = 90
# Reports above this are scans, which take minutes and rarely hold usable text.
MAX_BYTES = 25_000_000
# Waits before the second, third and fourth try.
BACKOFF = (5, 20, 60)

Open = Callable[[str], bytes]


class TooLarge(Exception):
    pass


def http_get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        expected = response.headers.get("Content-Length")
        if expected is not None and int(expected) > MAX_BYTES:
            raise TooLarge(f"{int(expected):,} bytes")
        body = response.read()
    if expected is not None and len(body) != int(expected):
        raise HTTPException(f"got {len(body)} of {expected} bytes")
    return body


class Fetcher:
    """`offline` makes a cache miss an error, so an index build can prove it used only the cache."""

    def __init__(
        self,
        opener: Open = http_get,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        offline: bool = False,
    ) -> None:
        self._open = opener
        self._sleep = sleep
        self._clock = clock
        self._offline = offline
        # Downloads may overlap, but their starts stay a second apart.
        self._turn = threading.Lock()
        self._last: float | None = None
        self.requests = 0

    def get(self, url: str, path: Path) -> bytes:
        """The file at `path`, downloading it first if it isn't there."""
        if path.exists():
            return path.read_bytes()
        if self._offline:
            raise FileNotFoundError(f"{path} is not cached, and this run may not download")
        body = self._download(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Renamed at the end, so an interrupted write can't pass for a finished file.
        partial = path.with_name(path.name + ".part")
        partial.write_bytes(body)
        partial.rename(path)
        return body

    def _download(self, url: str) -> bytes:
        for wait in (*BACKOFF, None):
            self._throttle()
            try:
                return self._open(url)
            except urllib.error.HTTPError as error:
                # "Slow down" and server faults pass. Anything else, such as 404, won't.
                if wait is None or (error.code != 429 and error.code < 500):
                    raise
                asked = error.headers.get("Retry-After", "") if error.headers else ""
                wait = max(wait, int(asked)) if asked.isdigit() else wait
            except (OSError, HTTPException):
                if wait is None:
                    raise
            self._sleep(wait)
        raise AssertionError("unreachable")

    def _throttle(self) -> None:
        with self._turn:
            if self._last is not None:
                self._sleep(max(0.0, SECONDS_BETWEEN - (self._clock() - self._last)))
            self._last = self._clock()
            self.requests += 1
