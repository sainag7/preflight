"""Choose how to use rewritten questions, on the dev queries. Test queries are never sent anywhere.

    uv run --extra bench --extra llm python -m scripts.tune_rewrite

Prints what it would cost and stops. Add --confirm-spend to go on. The grid and the rule are in
EVAL.md and were fixed before any reply existed.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Sequence
from typing import Any

from preflight.config import FusionConfig, ModelConfig, PipelineConfig, RewriteConfig
from preflight.data.stella import load_queries
from preflight.eval.splits import check_split, load_split
from preflight.interfaces import LLMClient
from preflight.llm.record import FILE
from preflight.manifest import RunStart
from preflight.paths import INDEX_DIR, REPO_ROOT, SPLITS_DIR, STELLA_DIR
from preflight.retrieve.factory import make_retriever, make_rewriter
from preflight.retrieve.fusion import make_fuser
from preflight.retrieve.pipeline import Pipeline
from preflight.schemas import Query
from scripts.download_stella import verify_files
from scripts.llm_replies import TUNING_DIR, open_client, print_price
from scripts.tune_fusion import dev_only, score

OUT = TUNING_DIR / "rewrite_dev.json"
REPLIES = TUNING_DIR / f"rewrite_dev_{FILE}"
METHODS = ("terms", "hyde")
# Tenths, so that shares are exact in the configs.
GRID = tuple(range(1, 11))
MODEL = ModelConfig(name="claude-haiku-5-5", max_tokens=1500, effort="low")
TOLERANCE = 0.005


def rewrite_config(method: str, tenths: int) -> PipelineConfig:
    base = PipelineConfig.from_yaml(REPO_ROOT / "configs" / "bm25_default.yaml")
    params = {"model": MODEL.name, "max_tokens": MODEL.max_tokens, "effort": MODEL.effort}
    weights = {"weights": {"bm25": 1.0}, "rewrite_share": tenths / 10}
    return base.model_copy(
        update={
            "id": "rewrite_bm25",
            "rewrite": RewriteConfig(method=method, keep_original=True, params=params),
            "fusion": FusionConfig(method="normalized_avg", top_k=1000, params=weights),
        }
    )


def choose(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The smallest share within TOLERANCE of the best dev nDCG@10, then the higher score."""
    best = max(r["ndcg_at_10"] for r in rows)
    close = [r for r in rows if r["ndcg_at_10"] >= best - TOLERANCE]
    return min(close, key=lambda r: (r["tenths"], -r["ndcg_at_10"]))


def try_all(queries: Sequence[Query], retriever: Any, client: LLMClient) -> list[dict[str, Any]]:
    """Every setting, run through the same pipeline that the benchmark uses."""
    rows = []
    for method in METHODS:
        for tenths in GRID:
            config = rewrite_config(method, tenths)
            assert config.rewrite
            assert config.fusion
            pipeline = Pipeline(
                config,
                {"bm25": retriever},
                fuser=make_fuser(config.fusion),
                rewriter=make_rewriter(config.rewrite, client),
            )
            found = [r.candidates for r in pipeline.run_batch(queries)]
            rows.append({"method": method, "tenths": tenths} | score(found, queries))
            print(json.dumps(rows[-1]), flush=True)
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-spend", action="store_true")
    args = parser.parse_args(argv)
    start = RunStart.capture()
    if start.git_dirty and args.confirm_spend:
        parser.error("uncommitted changes: commit first")
    verify_files(STELLA_DIR, ["queries_en.jsonl", "qrels/test.tsv"])
    split = load_split(SPLITS_DIR / "stella_split_v2.json")
    everything = load_queries()
    check_split(split, everything)
    queries = dev_only(everything, split)

    client, dry = open_client(confirm_spend=args.confirm_spend)
    # Ask for every rewrite first. Later settings use the same replies.
    for method in METHODS:
        rewrite = rewrite_config(method, 1).rewrite
        assert rewrite
        make_rewriter(rewrite, client).rewrite_batch(queries)
    if dry.calls:
        print_price(dry)
        return 0
    base = PipelineConfig.from_yaml(REPO_ROOT / "configs" / "bm25_default.yaml")
    retriever = make_retriever(base.retrievers["bm25"], base.corpus, INDEX_DIR)
    rows = try_all(queries, retriever, client)
    out = {
        "provenance": {
            "git_sha": start.git_sha,
            "git_dirty": start.git_dirty,
            "started_at": start.started_at.isoformat(),
        },
        "split_hash": split.hash,
        "queries": len(queries),
        "model": MODEL.model_dump(),
        "tolerance": TOLERANCE,
        "replies": dict(Counter(r.stop_reason for r in client.used.values())),
        "unusable": client.unusable,
        "cost_usd": round(client.cost_usd, 6),
        "chosen": choose(rows),
        "rows": rows,
    }
    REPLIES.write_text(client.dump())
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out["chosen"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
