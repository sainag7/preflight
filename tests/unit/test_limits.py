"""Rate limits: fair to a room that shares one address, and quick to forget."""

from __future__ import annotations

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
