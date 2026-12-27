"""Stores a corpus as passage vectors, built by a job that can be stopped and resumed.

Embedding 2.4M passages takes many hours on a laptop, which will sleep, run low on battery
or be needed for something else. So vectors are saved in small files ("shards") as they are
made, and a new run skips the ones that are already there.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime
from itertools import batched
from pathlib import Path
from typing import Any

import numpy as np

from preflight.index.fingerprint import passage_row
from preflight.interfaces import Embedder, Vectors
from preflight.manifest import describe_hardware, git_state
from preflight.schemas import DatasetRef, IndexMeta, Passage

IMPL = "dense_exact"
META_FILE = "index_meta.json"
IDS_FILE = "passage_ids.txt"
JOB_FILE = "job.json"
LOG_FILE = "shards.jsonl"
SHARD_SIZE = 20_000


def build_vectors(
    passages: Iterable[Passage],
    index_dir: Path,
    dataset: DatasetRef,
    embedder: Embedder,
    *,
    params: dict[str, Any],
    versions: str,
    shard_size: int = SHARD_SIZE,
    before_shard: Callable[[int], None] = lambda _: None,
) -> IndexMeta:
    """Embed every passage into `index_dir`, continuing an interrupted build if there is one.

    Work happens in a hidden sibling directory, renamed when complete, so an unfinished index
    can't be searched. `params` and `versions` describe the embedding setup; a build only
    resumes if they, the commit and the corpus are all unchanged. `before_shard` runs before
    each shard that still needs work, for example to wait for mains power.
    """
    if index_dir.exists():
        raise FileExistsError(f"{index_dir} already exists")
    work = index_dir.with_name(f".{index_dir.name}.building")
    work.mkdir(parents=True, exist_ok=True)
    sha, dirty = git_state()
    job = {
        "dataset": dataset.model_dump(),
        "model": embedder.model_id,
        "params": params | {"shard_size": shard_size},
        "versions": versions,
        "git_sha": sha,
        "git_dirty": dirty,
    }
    _start_or_resume(work, job)

    digest = hashlib.sha256()
    n = 0
    with (work / IDS_FILE).open("w", encoding="utf-8") as ids:
        for number, shard in enumerate(batched(passages, shard_size)):
            # Every passage is read again on resuming, so the IDs and the fingerprint always
            # describe the whole corpus and not just the part this run embedded.
            for p in shard:
                digest.update(passage_row(p).encode())
                ids.write(p.passage_id + "\n")
            n += len(shard)
            path = work / f"{number:05d}.npy"
            if path.exists():
                check_vectors(np.load(path, mmap_mode="r"), len(shard), embedder.dim)
                continue
            before_shard(number)
            started = time.perf_counter()
            vectors = embedder.embed_passages([p.text for p in shard]).astype(np.float16)
            check_vectors(vectors, len(shard), embedder.dim)
            _save(vectors, path)
            entry = {
                "shard": number,
                "passages": len(shard),
                "seconds": round(time.perf_counter() - started, 1),
                "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
            }
            with (work / LOG_FILE).open("a") as log:
                log.write(json.dumps(entry) + "\n")
            print(json.dumps(entry), flush=True)

    if n != dataset.n_passages:
        raise ValueError(f"embedded {n:,} passages, expected {dataset.n_passages:,}")
    seconds = sum(json.loads(row)["seconds"] for row in (work / LOG_FILE).read_text().splitlines())
    meta = IndexMeta(
        dataset=dataset,
        impl=IMPL,
        impl_version=versions,
        params=job["params"] | {"model": embedder.model_id, "dim": embedder.dim},
        hardware=describe_hardware(),
        built_at=datetime.now(UTC),
        build_seconds=seconds,
        size_bytes=sum(f.stat().st_size for f in work.glob("*.npy")),
        git_sha=sha,
        git_dirty=dirty,
        text_sha256=digest.hexdigest(),
    )
    (work / META_FILE).write_text(meta.model_dump_json(indent=2) + "\n")
    work.rename(index_dir)
    return meta


def _start_or_resume(work: Path, job: dict[str, Any]) -> None:
    """Refuse to mix vectors from two setups in one index: nothing later would reveal it."""
    path = work / JOB_FILE
    if not path.exists():
        path.write_text(json.dumps(job, indent=2) + "\n")
        return
    before = json.loads(path.read_text())
    if before != job:
        changed = sorted(k for k in job if before.get(k) != job[k])
        raise ValueError(f"{work} was started with a different {', '.join(changed)}")


def _save(vectors: Vectors, path: Path) -> None:
    """Write, flush to disk, then rename, so a crash can't leave half a shard behind."""
    partial = path.with_suffix(".partial")
    with partial.open("wb") as f:
        np.save(f, vectors)
        f.flush()
        os.fsync(f.fileno())
    partial.rename(path)


def check_vectors(vectors: Vectors, rows: int, dim: int) -> None:
    """Catch a model that failed quietly: half precision can overflow to NaN, and a NaN
    passage would simply never be found.
    """
    if vectors.shape != (rows, dim):
        raise ValueError(f"vectors have shape {vectors.shape}, expected {(rows, dim)}")
    lengths = np.linalg.norm(vectors.astype(np.float32), axis=1)
    # A NaN fails this comparison too.
    if not (np.abs(lengths - 1) < 0.01).all():
        raise ValueError("some vectors are not finite and of length 1")


class VectorIndex:
    """A finished index. Vectors stay on disk and are read one shard at a time."""

    def __init__(self, index_dir: Path) -> None:
        self.meta = IndexMeta.model_validate_json((index_dir / META_FILE).read_text())
        self.passage_ids = (index_dir / IDS_FILE).read_text(encoding="utf-8").splitlines()
        self._paths = sorted(index_dir.glob("*.npy"))
        self._shards = [np.load(p, mmap_mode="r") for p in self._paths]
        rows, expected = sum(len(s) for s in self._shards), self.meta.dataset.n_passages
        if not rows == len(self.passage_ids) == expected:
            raise ValueError(
                f"{rows:,} vectors and {len(self.passage_ids):,} IDs, expected {expected:,}"
            )

    def blocks(self) -> Iterator[Vectors]:
        # Read whole files here instead of the memory maps. A full scan through the maps took
        # several times longer when the index did not fit in memory (docs/RESULTS.md).
        for path in self._paths:
            yield np.load(path)

    def rows(self, numbers: np.ndarray) -> Vectors:
        """The vectors at these positions, wherever they are stored."""
        size = len(self._shards[0])
        out = np.empty((len(numbers), self._shards[0].shape[1]), dtype=np.float16)
        for shard in np.unique(numbers // size):
            here = numbers // size == shard
            out[here] = self._shards[shard][numbers[here] % size]
        return out
