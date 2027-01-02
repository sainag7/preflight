"""How much one person may search, on a public site without logins.

Addresses are kept in memory for about an hour, as the website promises, and never saved or logged.
"""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

HOUR = 3600.0
# Enough people to fill memory would be an attack. Forgetting everyone is the cheap way out.
MAX_PEOPLE = 10_000


@dataclass
class RateLimit:
    """A whole team in one room can share one address, so these are for a room, not a person."""

    per_minute: int = 60
    per_hour: int = 600
    clock: Callable[[], float] = time.monotonic
    _seen: dict[str, deque[tuple[float, int]]] = field(default_factory=dict)
    _swept: float = -math.inf

    def wait(self, who: str, cost: int = 1) -> int:
        """0 and counted, or the seconds until `who` may ask again and not counted."""
        now = self.clock()
        self._forget(now)
        if who not in self._seen and len(self._seen) >= MAX_PEOPLE:
            self._seen.clear()
        past = self._seen.get(who, deque())
        while past and past[0][0] <= now - HOUR:
            past.popleft()
        waits = [
            self._until_free(past, now, cost, limit, window)
            for limit, window in ((self.per_minute, 60.0), (self.per_hour, HOUR))
        ]
        if (longest := max(waits)) > 0:
            return math.ceil(longest)
        past.append((now, cost))
        self._seen[who] = past
        return 0

    def _forget(self, now: float) -> None:
        """Drop everyone who hasn't searched for an hour, not only whoever is asking."""
        if now - self._swept < 60:
            return
        self._swept = now
        self._seen = {
            who: past for who, past in self._seen.items() if past and past[-1][0] > now - HOUR
        }

    @staticmethod
    def _until_free(
        past: deque[tuple[float, int]], now: float, cost: int, limit: int, window: float
    ) -> float:
        recent = [(at, n) for at, n in past if at > now - window]
        over = sum(n for _, n in recent) + cost - limit
        if over <= 0:
            return 0.0
        for at, n in recent:
            over -= n
            if over <= 0:
                return at + window - now
        # More in one request than the limit ever allows.
        return window
