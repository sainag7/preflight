"""Embed a corpus with one model. Safe to interrupt; run the same command again to continue.

    uv run --extra bench python -m scripts.build_dense --model arctic-embed-l-v2.0 --corpus stella

It takes hours, so it waits while the laptop is on battery. Run it from its own git worktree
(docs/WALKTHROUGH.md): a build only resumes from the commit it started at.
"""

from __future__ import annotations

import argparse
import platform
import subprocess
import time
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

from preflight.data import stella
from preflight.index.embed import MODELS, SentenceTransformerEmbedder
from preflight.index.vectors import build_vectors
from preflight.paths import INDEX_DIR, STELLA_DIR
from preflight.schemas import STELLA_PASSAGES
from scripts.download_stella import verify_files


def on_battery() -> bool:
    if platform.system() != "Darwin":
        return False
    out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, check=True)
    return "'Battery Power'" in out.stdout


def wait_for_power(_: int) -> None:
    waited = False
    while on_battery():
        if not waited:
            print("waiting: on battery", flush=True)
        waited = True
        time.sleep(30)
    if waited:
        print("power is back", flush=True)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=sorted(MODELS), required=True)
    parser.add_argument("--corpus", choices=["stella", "stella_dev_corpus"], required=True)
    parser.add_argument("--index-root", type=Path, default=INDEX_DIR)
    parser.add_argument("--allow-battery", action="store_true")
    args = parser.parse_args(argv)
    index_dir = args.index_root / f"dense-{args.model}-{args.corpus}"
    if index_dir.exists():
        raise SystemExit(f"{index_dir} already exists")

    # The index will claim to be the pinned revision, so prove it before the long part.
    verify_files(STELLA_DIR)
    if args.corpus == "stella":
        passages, count = stella.iter_passages(), STELLA_PASSAGES
    else:
        passages = list(stella.iter_dev_corpus())
        count = len(passages)
    embedder = SentenceTransformerEmbedder(args.model, device="mps")
    meta = build_vectors(
        passages,
        index_dir,
        stella.dataset_ref(args.corpus, count),
        embedder,
        params={"name": args.model, "dtype": embedder.dtype, "device": embedder.device},
        versions=f"sentence-transformers {version('sentence-transformers')}, "
        f"torch {version('torch')}, transformers {version('transformers')}",
        before_shard=(lambda _: None) if args.allow_battery else wait_for_power,
    )
    print(f"{index_dir}\n{meta.model_dump_json(indent=2)}")


if __name__ == "__main__":
    main()
