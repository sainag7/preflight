"""Build a BM25 index: uv run --extra bench python -m scripts.build_bm25 --corpus stella"""

from __future__ import annotations

import argparse
import shutil
from collections.abc import Iterable, Sequence
from pathlib import Path

from preflight.data import stella
from preflight.index.bm25 import META_FILE, build_index
from preflight.paths import INDEX_DIR, STELLA_DIR
from preflight.schemas import STELLA_PASSAGES, DatasetRef, IndexMeta, Passage
from scripts.download_stella import verify_files


def build(
    passages: Iterable[Passage], index_dir: Path, dataset: DatasetRef, threads: int, force: bool
) -> IndexMeta:
    """Build an index, replacing an old one only when `force` is set and the new one is ready."""
    if not index_dir.exists():
        return build_index(passages, index_dir, dataset, threads)
    refuse_overwrite(index_dir, force)
    replacement = index_dir.with_name(index_dir.name + ".new")
    meta = build_index(passages, replacement, dataset, threads)
    shutil.rmtree(index_dir)
    replacement.rename(index_dir)
    return meta


def refuse_overwrite(index_dir: Path, force: bool) -> None:
    if not index_dir.exists():
        return
    if not force:
        raise SystemExit(f"{index_dir} already exists; pass --force to replace it")
    # --index-dir is typed by hand, and --force deletes what it points at.
    if not (index_dir / META_FILE).is_file():
        raise SystemExit(f"{index_dir} is not a BM25 index; refusing to delete it")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", choices=["stella", "stella_dev_corpus"], required=True)
    parser.add_argument("--index-dir", type=Path, help="default: INDEX_DIR/bm25-<corpus>")
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--force", action="store_true", help="replace an existing index")
    args = parser.parse_args(argv)
    index_dir = args.index_dir or INDEX_DIR / f"bm25-{args.corpus}"
    # Before the corpus is read, so a refusal is immediate.
    refuse_overwrite(index_dir, args.force)

    # The index will claim to be the pinned revision, so prove it before indexing.
    verify_files(STELLA_DIR)
    if args.corpus == "stella":
        passages, count = stella.iter_passages(), STELLA_PASSAGES
    else:
        # About 200,000 passages, so they fit in memory and can be counted first.
        passages = list(stella.iter_dev_corpus())
        count = len(passages)
    meta = build(
        passages, index_dir, stella.dataset_ref(args.corpus, count), args.threads, args.force
    )
    print(f"{index_dir}\n{meta.model_dump_json(indent=2)}")


if __name__ == "__main__":
    main()
