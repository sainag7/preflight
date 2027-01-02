"""Saved questions and feedback, across servers that start and stop."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from preflight.trace.pilot import Feedback, PilotLog
from tests.unit.test_service import make_service


def opinion(trace_id: str, helpful: bool, minute: int = 0, comment: str | None = None) -> Feedback:
    at = datetime(2027, 1, 2, 12, minute, tzinfo=UTC)
    return Feedback(trace_id=trace_id, created_at=at, helpful=helpful, comment=comment)


def search(log: PilotLog, tmp_path: Path) -> str:
    service = make_service(tmp_path, ["ntrs-1-2"], log.traces)
    found = service.search("bolts", 3).trace_id
    assert found
    return found


def test_a_new_server_sees_what_the_last_one_saved(tmp_path: Path) -> None:
    folder = tmp_path / "pilot"
    first, second = PilotLog.start(folder), PilotLog.start(folder)
    old = search(first, tmp_path / "a")
    first.save(opinion(old, True))
    new = search(second, tmp_path / "b")
    assert len(list(folder.glob("*.sqlite"))) == 2
    assert second.knows(old)
    assert second.knows(new)
    assert not second.knows("nope")
    assert {t.trace_id for t in second} == {old, new}
    assert second.search_ms() == [5.0, 5.0]
    # Changing one's mind counts once, even if another server took the second click.
    second.save(opinion(old, False, minute=1, comment="Wrong part"))
    assert [(f.helpful, f.comment) for f in second.feedback()] == [(False, "Wrong part")]


def test_nothing_saved_yet(tmp_path: Path) -> None:
    log = PilotLog.start(tmp_path / "pilot")
    assert (log.search_ms(), log.feedback(), log.spent_today(), list(log)) == ([], [], 0, [])


def test_a_search_that_was_not_saved_offers_no_feedback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = PilotLog(tmp_path / "t.sqlite")

    def full(_: object) -> None:
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(log.traces, "save", full)
    response = make_service(tmp_path, ["ntrs-1-2"], log.traces).search("bolts", 3)
    assert response.trace_id is None
    assert response.results
