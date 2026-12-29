"""Build everything the app searches, from files already downloaded. No network.

uv run --extra bench --extra product python -m scripts.build_product
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from preflight.data.fetch import Fetcher
from preflight.data.product import Corpus, build_ntrs, build_standards
from preflight.data.standards import STANDARDS
from preflight.index.bm25 import build_index
from preflight.index.catalog import build_catalog
from preflight.index.store import build_store
from preflight.paths import INDEX_DIR, NTRS_DIR, REPO_ROOT, STANDARDS_DIR
from preflight.schemas import DatasetRef, IndexMeta
from scripts import fetch_ntrs, fetch_standards

PARTS = ("bm25", "passages", "catalog")
MAX_MISSING = 0.1
REPORT = REPO_ROOT / "results" / "product" / "corpus.json"


def load_corpus(ntrs_root: Path = NTRS_DIR, standards_root: Path = STANDARDS_DIR) -> Corpus:
    offline = Fetcher(offline=True)
    reports = build_ntrs(fetch_ntrs.load_records(offline, ntrs_root), ntrs_root / "pdfs")
    pages = [
        (s, fetch_standards.load(offline, s, standards_root), fetch_standards.pdf_path(s))
        for s in STANDARDS
    ]
    rules = build_standards(pages)
    return Corpus(
        rules.documents + reports.documents,
        rules.passages + reports.passages,
        {"ntrs": reports.report, "standards": rules.report},
    )


def check_complete(report: dict[str, Any]) -> None:
    """A few reports always fail to download. Many missing means the download was never finished."""
    missing = report["ntrs"]["pdfs"].get("missing", 0)
    allowed = report["ntrs"]["allowed_use"].get("full_text", 0)
    if missing > MAX_MISSING * allowed:
        raise ValueError(
            f"{missing:,} of {allowed:,} PDFs are missing. Run scripts.fetch_ntrs --pdfs first, "
            "or pass --allow-missing"
        )


def revision(corpus: Corpus) -> str:
    """A hash of everything the app can show. Two builds with the same hash are the same corpus."""
    digest = hashlib.sha256()
    for row in (*corpus.documents, *corpus.passages):
        digest.update(row.model_dump_json().encode() + b"\n")
    return digest.hexdigest()


def build(corpus: Corpus, index_root: Path, threads: int = 4) -> dict[str, IndexMeta]:
    """All three indexes, or none: a new BM25 with an old catalog would mislabel its results."""
    dataset = DatasetRef(
        name="product",
        revision=revision(corpus),
        n_passages=len(corpus.passages),
        is_full_corpus=True,
    )
    fresh = index_root / ".product-new"
    shutil.rmtree(fresh, ignore_errors=True)
    metas = {
        "bm25": build_index(corpus.passages, fresh / "bm25-product", dataset, threads),
        "passages": build_store(corpus.passages, fresh / "passages-product", dataset),
        "catalog": build_catalog(
            corpus.documents, corpus.passages, fresh / "catalog-product", dataset
        ),
    }
    for part in PARTS:
        shutil.rmtree(index_root / f"{part}-product", ignore_errors=True)
        (fresh / f"{part}-product").rename(index_root / f"{part}-product")
    fresh.rmdir()
    return metas


def summary(corpus: Corpus, metas: dict[str, IndexMeta]) -> dict[str, Any]:
    meta = metas["bm25"]
    return {
        "revision": meta.dataset.revision,
        "git_sha": meta.git_sha,
        "git_dirty": meta.git_dirty,
        "built_at": meta.built_at.isoformat(timespec="seconds"),
        "size_bytes": sum(m.size_bytes for m in metas.values()),
        **corpus.report,
    }


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index-root", type=Path, default=INDEX_DIR)
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--allow-missing", action="store_true", help="build without most PDFs")
    args = parser.parse_args(argv)
    corpus = load_corpus()
    print(json.dumps(corpus.report, indent=2), flush=True)
    if not args.allow_missing:
        check_complete(corpus.report)
    metas = build(corpus, args.index_root)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(summary(corpus, metas), indent=2) + "\n")
    print(args.report.read_text())


if __name__ == "__main__":
    main()
