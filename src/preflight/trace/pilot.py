"""What people thought of the results, and how the server is doing.

A hosted server stops when nobody uses it and starts again later, perhaps before the old one is
quite gone. Two servers writing one SQLite file on a network disk could lose what one of them wrote,
so each start gets a file of its own, and reading goes over all of them.
"""

from __future__ import annotations

import logging
import sqlite3
import uuid
from collections.abc import Iterator, Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from pydantic import AwareDatetime

from preflight.schemas import Contract
from preflight.trace.record import Trace
from preflight.trace.store import TraceStore

log = logging.getLogger(__name__)

FEEDBACK = """
CREATE TABLE IF NOT EXISTS feedback (
    trace_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, helpful INTEGER NOT NULL, comment TEXT
)"""


class Feedback(Contract):
    trace_id: str
    created_at: AwareDatetime
    helpful: bool
    comment: str | None = None


class PilotLog:
    """Writes to `own`. `folder` holds the files of this server and the ones before it."""

    def __init__(self, own: Path, folder: Path | None = None, wait_s: float = 0.5) -> None:
        self.traces = TraceStore(own, wait_s)
        self._own = own
        self._folder = folder
        self._wait_s = wait_s

    @classmethod
    def start(cls, folder: Path) -> PilotLog:
        name = f"{datetime.now(UTC):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}.sqlite"
        return cls(folder / name, folder)

    def knows(self, trace_id: str) -> bool:
        """Feedback on a search that never happened would only be noise."""
        sql = "SELECT 1 FROM traces WHERE trace_id = ?"
        return any(self._read(file, sql, (trace_id,)) for file in self._files())

    def save(self, feedback: Feedback) -> None:
        """A second opinion on the same search replaces the first."""
        self._own.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self._own, timeout=self._wait_s)) as db, db:
            db.execute(FEEDBACK)
            db.execute(
                "INSERT OR REPLACE INTO feedback VALUES (?, ?, ?, ?)",
                (
                    feedback.trace_id,
                    feedback.created_at.isoformat(),
                    feedback.helpful,
                    feedback.comment,
                ),
            )

    def feedback(self) -> list[Feedback]:
        """Oldest first, one per search. The newest wins if two servers each saved one."""
        sql = "SELECT trace_id, created_at, helpful, comment FROM feedback"
        rows = [row for file in self._files() for row in self._read(file, sql)]
        found = [
            Feedback(
                trace_id=t, created_at=datetime.fromisoformat(at), helpful=bool(h), comment=comment
            )
            for t, at, h, comment in rows
        ]
        newest = {f.trace_id: f for f in sorted(found, key=lambda f: f.created_at)}
        return list(newest.values())

    def search_ms(self) -> list[float]:
        """How long each search took. Written answers are left out: they searched before."""
        sql = "SELECT json_extract(body, '$.timings_ms.total') FROM traces WHERE outcome IS NULL"
        rows = [row for file in self._files() for row in self._read(file, sql)]
        return [float(ms) for (ms,) in rows if ms is not None]

    def spent_today(self) -> float:
        """What written answers cost since midnight UTC."""
        sql = "SELECT body FROM traces WHERE outcome IS NOT NULL AND created_at >= ?"
        today = f"{datetime.now(UTC):%Y-%m-%d}"
        rows = [row for file in self._files() for row in self._read(file, sql, (today,))]
        return sum(Trace.model_validate_json(body).cost_usd for (body,) in rows)

    def __iter__(self) -> Iterator[Trace]:
        for file in self._files():
            yield from TraceStore(file, self._wait_s)

    def unreadable(self) -> int:
        """Files that the counts leave out, so a low count doesn't pass for a full one."""
        bad = 0
        for file in self._files():
            try:
                self._rows(file, "SELECT COUNT(*) FROM traces", ())
            except sqlite3.DatabaseError:
                bad += 1
        return bad

    def _files(self) -> list[Path]:
        files = sorted(self._folder.glob("*.sqlite")) if self._folder else [self._own]
        return [f for f in files if f.exists()]

    def _read(self, file: Path, sql: str, values: Sequence[str] = ()) -> list[tuple]:
        """A server that was stopped while writing can leave a file that only a repair can read.
        That must not take feedback away from everyone who comes later."""
        try:
            return self._rows(file, sql, values)
        except sqlite3.DatabaseError:
            if file == self._own:
                raise
            log.warning("left out a file that can't be read: %s", file.name)
            return []

    def _rows(self, file: Path, sql: str, values: Sequence[str]) -> list[tuple]:
        # Read-only, so looking at an older server's file can never change it.
        uri = f"{file.resolve().as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=self._wait_s)) as db:
            tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master")}
            wanted = "feedback" if "FROM feedback" in sql else "traces"
            return db.execute(sql, values).fetchall() if wanted in tables else []
