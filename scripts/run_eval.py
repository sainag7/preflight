"""Run one config over STELLA's queries and save a traceable result.

    uv run python -m scripts.run_eval --config configs/bm25_default.yaml \
        --split full --tuned-on none

Commit first: a run from uncommitted code can't be reported, so this refuses to start one.

A config that calls an LLM uses the replies saved in results/. If some are missing, this prints
what they would cost and stops, unless you add --confirm-spend.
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
from preflight.retrieve.factory import build_pipeline, model_ids, needs_llm, shared_dataset
from scripts.download_stella import verify_files
from scripts.llm_replies import open_client, print_price

SPLIT_FILE = SPLITS_DIR / "stella_split_v2.json"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--split", choices=["dev", "test", "full"], required=True)
    # No default: whoever starts the run has to say whether the config was tuned.
    parser.add_argument("--tuned-on", choices=["none", "dev"], required=True)
    parser.add_argument("--index-root", type=Path, default=INDEX_DIR)
    parser.add_argument("--runs-dir", type=Path, default=RUNS_DIR)
    parser.add_argument("--allow-dirty", action="store_true", help="for debugging only")
    parser.add_argument("--confirm-spend", action="store_true", help="pay for missing replies")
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

    client, dry = (
        open_client(confirm_spend=args.confirm_spend) if needs_llm(config) else (None, None)
    )
    pipeline, metas = build_pipeline(config, args.index_root, client)
    results = pipeline.run_batch(queries)
    if dry and dry.calls:
        print_price(dry)
        return 0
    if client:
        print(f"{len(client.used)} LLM replies, {client.unusable} unusable")
        if client.unusable * 2 > len(client.used):
            # A stage that failed changes nothing, so this would look like a result.
            parser.error("most replies were unusable, so this run says nothing about the LLM")
    evaluation = evaluate(results, queries, qrels)

    manifest = build_manifest(
        start,
        config,
        dataset=shared_dataset(metas),
        split=args.split,
        split_hash=split.hash,
        tuned_on=args.tuned_on,
        command=shlex.join(["python", "-m", "scripts.run_eval", *argv]),
        indexes=metas,
        model_ids=model_ids(config),
        llm_cost_usd=client.cost_usd if client else 0.0,
    )
    run_dir = write_run(manifest, evaluation, args.runs_dir, client.dump() if client else "")
    print(f"{run_dir}  reportable={manifest.is_reportable}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
