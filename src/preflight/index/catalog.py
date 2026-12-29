"""What the app shows next to a passage: its document, section and place in the source.

Search indexes know only passage IDs. The text itself stays in `PassageStore`, so there is one copy.
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
import tempfile
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from preflight.index.fingerprint import passage_row
from preflight.manifest import describe_hardware, git_state
from preflight.schemas import Contract, DatasetRef, Document, IndexMeta, Passage

IMPL = "sqlite_catalog"
META_FILE = "index_meta.json"
DB_FILE = "catalog.sqlite"


class Place(Contract):
    """Where a passage sits in its document."""

    passage_id: str
    doc_id: str
    section: str | None
    locator: str | None
    ordinal: int


def build_catalog(
    documents: Sequence[Document], passages: Sequence[Passage], out_dir: Path, dataset: DatasetRef
) -> IndexMeta:
    if out_dir.exists():
        raise FileExistsError(f"{out_dir} already exists")
    known = {d.doc_id for d in documents}
    if len(known) != len(documents):
        raise ValueError("two documents share an ID")
    if orphans := {p.doc_id for p in passages} - known:
        raise ValueError(f"passages without a document: {sorted(orphans)[:5]}")
    if len(passages) != dataset.n_passages:
        raise ValueError(f"got {len(passages):,} passages, expected {dataset.n_passages:,}")
    git_sha, git_dirty = git_state()
    started = time.perf_counter()
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{out_dir.name}.building-", dir=out_dir.parent))
    try:
        db = sqlite3.connect(work / DB_FILE)
        with db:
            db.execute("CREATE TABLE documents (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            db.execute(
                "CREATE TABLE places (id TEXT PRIMARY KEY, doc_id TEXT NOT NULL, section TEXT,"
                " locator TEXT, ordinal INTEGER NOT NULL)"
            )
            db.executemany(
                "INSERT INTO documents VALUES (?, ?)",
                ((d.doc_id, d.model_dump_json()) for d in documents),
            )
            db.executemany(
                "INSERT INTO places VALUES (?, ?, ?, ?, ?)",
                ((p.passage_id, p.doc_id, p.section, p.locator, p.ordinal) for p in passages),
            )
        db.close()
        digest = hashlib.sha256()
        for passage in passages:
            digest.update(passage_row(passage).encode())
        meta = IndexMeta(
            dataset=dataset,
            impl=IMPL,
            impl_version=sqlite3.sqlite_version,
            params={"documents": len(documents)},
            hardware=describe_hardware(),
            built_at=datetime.now(UTC),
            build_seconds=time.perf_counter() - started,
            size_bytes=(work / DB_FILE).stat().st_size,
            git_sha=git_sha,
            git_dirty=git_dirty,
            text_sha256=digest.hexdigest(),
        )
        (work / META_FILE).write_text(meta.model_dump_json(indent=2) + "\n")
        work.rename(out_dir)
        return meta
    finally:
        shutil.rmtree(work, ignore_errors=True)


class Catalog:
    def __init__(self, path: Path) -> None:
        self.meta = IndexMeta.model_validate_json((path / META_FILE).read_text())
        self._db = sqlite3.connect(f"{(path / DB_FILE).resolve().as_uri()}?mode=ro", uri=True)

    def place(self, passage_id: str) -> Place:
        row = self._db.execute(
            "SELECT id, doc_id, section, locator, ordinal FROM places WHERE id = ?", (passage_id,)
        ).fetchone()
        if row is None:
            raise KeyError(passage_id)
        names = ("passage_id", "doc_id", "section", "locator", "ordinal")
        return Place(**dict(zip(names, row, strict=True)))

    def document(self, doc_id: str) -> Document:
        row = self._db.execute("SELECT body FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            raise KeyError(doc_id)
        return Document.model_validate_json(row[0])
