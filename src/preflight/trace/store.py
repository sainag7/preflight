"""Keeps traces in one SQLite file on this computer. Nothing is sent anywhere."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

from preflight.trace.record import Trace

TABLE = """
CREATE TABLE IF NOT EXISTS traces (
    trace_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, outcome TEXT, body TEXT NOT NULL
)"""


class TraceStore:
    def __init__(self, path: Path, wait_s: float = 10) -> None:
        """`wait_s` is how long to wait for a file that something else has locked."""
        self._path = path
        self._wait_s = wait_s

    def save(self, trace: Trace) -> None:
        """Replaces an earlier version of the same trace, such as one saved before its checks."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # A connection each time, because answers are written on several threads and SQLite
        # connections belong to one. This happens once per question, so the cost doesn't matter.
        with closing(sqlite3.connect(self._path, timeout=self._wait_s)) as db, db:
            db.execute(TABLE)
            db.execute(
                "INSERT OR REPLACE INTO traces VALUES (?, ?, ?, ?)",
                (
                    trace.trace_id,
                    trace.created_at.isoformat(),
                    trace.outcome,
                    trace.model_dump_json(),
                ),
            )

    def __iter__(self) -> Iterator[Trace]:
        """Oldest first."""
        if not self._path.exists():
            return
        with closing(sqlite3.connect(self._path, timeout=self._wait_s)) as db:
            rows = db.execute("SELECT body FROM traces ORDER BY created_at, trace_id").fetchall()
        for (body,) in rows:
            yield Trace.model_validate_json(body)
