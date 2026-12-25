"""Run one config over STELLA's queries and save a traceable result.

    uv run python -m scripts.run_eval --config configs/bm25_default.yaml \
        --split full --tuned-on none

Commit first: a run from uncommitted code can't be reported, so this refuses to start one.
"""

from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path

from preflight.config import PipelineConfig
from preflight.data.stella import load_qrels, load_queries
from preflight.eval.harness import evaluate, write_run
from preflight.eval.splits import check_split, load_split
from preflight.manifest import RunStart, build_manifest
from preflight.paths import INDEX_DIR, RUNS_DIR, SPLITS_DIR, STELLA_DIR
from preflight.retrieve.factory import build_pipeline, shared_dataset
from scripts.download_stella import verify_files

SPLIT_FILE = SPLITS_DIR / "stella_split_v1.json"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--split", choices=["dev", "test", "full"], required=True)
    # No default: whoever starts the run has to say whether the config was tuned.
    parser.add_argument("--tuned-on", choices=["none", "dev"], required=True)
    parser.add_argument("--index-root", type=Path, default=INDEX_DIR)
    parser.add_argument("--runs-dir", type=Path, default=RUNS_DIR)
    parser.add_argument("--allow-dirty", action="store_true", help="for debugging only")
    args = parser.parse_args(argv)

    start = RunStart.capture()
    if start.git_dirty and not args.allow_dirty:
        parser.error("uncommitted changes: commit first, or pass --allow-dirty to debug")

    config = PipelineConfig.from_yaml(args.config)
    split = load_split(SPLIT_FILE)
    verify_files(STELLA_DIR, ["queries_en.jsonl", "qrels/test.tsv"])
    queries, qrels = load_queries(), load_qrels()
    check_split(split, queries)
    if args.split != "full":
        keep = set(split.dev if args.split == "dev" else split.test)
        queries = [q for q in queries if q.query_id in keep]

    pipeline, metas = build_pipeline(config, args.index_root)
    evaluation = evaluate(pipeline.run_batch(queries), queries, qrels)

    manifest = build_manifest(
        start,
        config,
        dataset=shared_dataset(metas),
        split=args.split,
        split_hash=split.hash,
        tuned_on=args.tuned_on,
        command=shlex.join(["python", "-m", "scripts.run_eval", *argv]),
        model_ids={name: f"{m.impl} {m.impl_version}" for name, m in metas.items()},
    )
    run_dir = write_run(manifest, evaluation, args.runs_dir)
    print(f"{run_dir}  reportable={manifest.is_reportable}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
