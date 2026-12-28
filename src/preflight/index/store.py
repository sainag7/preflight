"""Passage texts by ID. Search indexes hold only IDs and numbers, but a reranker has to read.

SQLite, because it is one file, needs no server and finds a row without loading the rest.
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
import tempfile
import time
from collections.abc import Iterable, Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path

from preflight.index.fingerprint import passage_row
from preflight.manifest import describe_hardware, git_state
from preflight.schemas import DatasetRef, IndexMeta, Passage

IMPL = "sqlite_passages"
META_FILE = "index_meta.json"
DB_FILE = "passages.sqlite"


def build_store(passages: Iterable[Passage], store_dir: Path, dataset: DatasetRef) -> IndexMeta:
    """Save every text, or raise and leave nothing at `store_dir`."""
    if store_dir.exists():
        raise FileExistsError(f"{store_dir} already exists")
    store_dir.parent.mkdir(parents=True, exist_ok=True)
    git_sha, git_dirty = git_state()
    started = time.perf_counter()
    work = Path(tempfile.mkdtemp(prefix=f".{store_dir.name}.building-", dir=store_dir.parent))
    try:
        # The same fingerprint as the search indexes, so a manifest shows that the reranker
        # read exactly the text that was searched.
        digest = hashlib.sha256()

        def rows() -> Iterator[tuple[str, str]]:
            for p in passages:
                digest.update(passage_row(p).encode())
                yield p.passage_id, p.text

        db = sqlite3.connect(work / DB_FILE)
        with db:
            db.execute("CREATE TABLE passages (id TEXT PRIMARY KEY, text TEXT NOT NULL)")
            db.executemany("INSERT INTO passages VALUES (?, ?)", rows())
        ((n,),) = db.execute("SELECT count(*) FROM passages")
        db.close()
        if n != dataset.n_passages:
            raise ValueError(f"stored {n:,} passages, expected {dataset.n_passages:,}")
        meta = IndexMeta(
            dataset=dataset,
            impl=IMPL,
            impl_version=sqlite3.sqlite_version,
            hardware=describe_hardware(),
            built_at=datetime.now(UTC),
            build_seconds=time.perf_counter() - started,
            size_bytes=(work / DB_FILE).stat().st_size,
            git_sha=git_sha,
            git_dirty=git_dirty,
            text_sha256=digest.hexdigest(),
        )
        (work / META_FILE).write_text(meta.model_dump_json(indent=2) + "\n")
        work.rename(store_dir)
        return meta
    finally:
        shutil.rmtree(work, ignore_errors=True)


class PassageStore:
    def __init__(self, store_dir: Path) -> None:
        self.meta = IndexMeta.model_validate_json((store_dir / META_FILE).read_text())
        # Read-only, so nothing can change the texts under a finished fingerprint.
        self._db = sqlite3.connect(f"{(store_dir / DB_FILE).resolve().as_uri()}?mode=ro", uri=True)

    def texts(self, passage_ids: Sequence[str]) -> list[str]:
        """Texts in the order asked for. Raises on an unknown ID instead of leaving a gap."""
        found: list[str] = []
        for pid in passage_ids:
            row = self._db.execute("SELECT text FROM passages WHERE id = ?", (pid,)).fetchone()
            if row is None:
                raise KeyError(pid)
            found.append(row[0])
        return found
