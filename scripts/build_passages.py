"""Store STELLA's passage texts for rerankers.

uv run --extra bench python -m scripts.build_passages --corpus stella
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from preflight.data import stella
from preflight.index.store import build_store
from preflight.paths import INDEX_DIR, STELLA_DIR
from preflight.retrieve.factory import store_path
from preflight.schemas import STELLA_PASSAGES
from scripts.download_stella import verify_files


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", choices=["stella"], required=True)
    args = parser.parse_args(argv)
    # The store will claim to be the pinned revision, so prove it first.
    verify_files(STELLA_DIR)
    dataset = stella.dataset_ref(args.corpus, STELLA_PASSAGES)
    meta = build_store(stella.iter_passages(), store_path(args.corpus, INDEX_DIR), dataset)
    print(meta.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
