"""Saved questions and feedback, across servers that start and stop."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from preflight.trace.pilot import Feedback, PilotLog
from tests.fakes import reply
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


def test_searches_before_the_first_feedback(tmp_path: Path) -> None:
    log = PilotLog(tmp_path / "t.sqlite")
    search(log, tmp_path / "a")
    assert (log.feedback(), log.unreadable()) == ([], 0)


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


def leave_a_journal(file: Path) -> None:
    """What a server leaves behind if it is stopped halfway through a write."""
    with closing(sqlite3.connect(file)) as db:
        db.execute("CREATE TABLE traces (trace_id TEXT, outcome TEXT, body TEXT)")
        db.executemany("INSERT INTO traces VALUES (?, ?, ?)", [("x", None, "{}" * 900)] * 200)
        db.commit()
        db.execute("PRAGMA cache_size = 1")
        db.execute("PRAGMA cache_spill = 1")
        db.execute("UPDATE traces SET body = body || 'y'")
        journal = file.with_name(file.name + "-journal")
        kept = file.read_bytes(), journal.read_bytes()
    file.write_bytes(kept[0])
    journal.write_bytes(kept[1])


@pytest.mark.parametrize("kind", ["garbage", "cut short", "journal"])
def test_one_bad_file_does_not_take_feedback_away_from_everyone(tmp_path: Path, kind: str) -> None:
    folder = tmp_path / "pilot"
    old, log = PilotLog(folder / "0-old.sqlite"), PilotLog.start(folder)
    if kind == "garbage":
        folder.mkdir()
        (folder / "0-old.sqlite").write_bytes(b"not a database" * 100)
    elif kind == "cut short":
        search(old, tmp_path / "a")
        whole = (folder / "0-old.sqlite").read_bytes()
        (folder / "0-old.sqlite").write_bytes(whole[: len(whole) // 2])
    else:
        folder.mkdir()
        leave_a_journal(folder / "0-old.sqlite")
    before = (folder / "0-old.sqlite").read_bytes()
    trace_id = search(log, tmp_path / "b")
    assert log.knows(trace_id)
    log.save(opinion(trace_id, True))
    assert [f.helpful for f in log.feedback()] == [True]
    assert log.search_ms() == [5.0]
    # Said openly, and left as it is for a repair at home.
    assert log.unreadable() == 1
    assert (folder / "0-old.sqlite").read_bytes() == before


def test_a_problem_with_the_servers_own_file_is_not_hidden(tmp_path: Path) -> None:
    own = tmp_path / "own.sqlite"
    own.write_bytes(b"not a database" * 100)
    with pytest.raises(sqlite3.DatabaseError):
        PilotLog(own).knows("x")


def test_written_answers_count_as_cost_and_not_as_searches(tmp_path: Path) -> None:
    log = PilotLog(tmp_path / "t.sqlite")
    search(log, tmp_path / "a")
    (trace,) = log
    yesterday = trace.created_at - timedelta(days=1)
    for name, at, cost in (("today", trace.created_at, 0.02), ("yesterday", yesterday, 0.05)):
        paid = reply({}, cost=cost)
        update = {"trace_id": name, "created_at": at, "outcome": "answered", "written": paid}
        log.traces.save(trace.model_copy(update=update))
    assert log.search_ms() == [5.0]
    assert log.spent_today() == pytest.approx(0.02)
