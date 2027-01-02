"""Rate limits: fair to a room that shares one address, and quick to forget."""

from __future__ import annotations

import pytest

from preflight.api import limits
from preflight.api.limits import HOUR, RateLimit


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_the_limit_is_per_address_and_says_how_long_to_wait() -> None:
    clock = Clock()
    limit = RateLimit(per_minute=2, per_hour=100, clock=clock)
    assert [limit.wait("a"), limit.wait("a")] == [0, 0]
    clock.now = 20
    assert limit.wait("a") == 40
    assert limit.wait("b") == 0
    clock.now = 60
    assert limit.wait("a") == 0


def test_a_review_counts_every_item() -> None:
    limit = RateLimit(per_minute=10, per_hour=100, clock=Clock())
    assert limit.wait("a", 9) == 0
    assert limit.wait("a", 2) == 60
    assert limit.wait("a", 1) == 0


def test_the_hourly_limit_outlasts_the_minute() -> None:
    clock = Clock()
    limit = RateLimit(per_minute=2, per_hour=3, clock=clock)
    for minute in range(3):
        clock.now = minute * 60
        assert limit.wait("a") == 0
    clock.now = 180
    assert limit.wait("a") == HOUR - 180


def test_a_refused_search_does_not_make_the_wait_longer() -> None:
    clock = Clock()
    limit = RateLimit(per_minute=1, per_hour=100, clock=clock)
    limit.wait("a")
    clock.now = 30
    assert [limit.wait("a") for _ in range(5)] == [30] * 5


def test_addresses_are_forgotten_after_an_hour() -> None:
    """The About page promises this."""
    clock = Clock()
    limit = RateLimit(clock=clock)
    limit.wait("a")
    clock.now = HOUR + 1
    limit.wait("b")
    assert list(limit._seen) == ["b"]


def test_waits_are_rounded_up_to_whole_seconds() -> None:
    """Rounded down, the next try would be refused again."""
    clock = Clock()
    limit = RateLimit(per_minute=1, per_hour=100, clock=clock)
    limit.wait("a")
    clock.now = 29.5
    assert limit.wait("a") == 31


def test_a_request_over_the_whole_limit_does_no_harm() -> None:
    clock = Clock()
    limit = RateLimit(per_minute=5, per_hour=100, clock=clock)
    limit.wait("a")
    clock.now = HOUR - 10
    limit.wait("b")
    clock.now = HOUR + 1
    assert limit.wait("a", 6) == 60
    clock.now = HOUR + 120
    assert limit.wait("b") == 0


def test_too_many_addresses_cannot_fill_the_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(limits, "MAX_PEOPLE", 3)
    limit = RateLimit(clock=Clock())
    for who in "abcd":
        limit.wait(who)
    assert list(limit._seen) == ["d"]
