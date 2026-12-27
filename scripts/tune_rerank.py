"""Choose reranking settings on the dev queries. Test queries are never loaded into a search.

    uv run --extra bench python -m scripts.tune_rerank

The grid and the rule for choosing are in EVAL.md and were fixed before any reranker score
existed. Every score is saved to results/tuning/rerank_dev.json.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from typing import Any

from preflight.config import PipelineConfig, RerankConfig
from preflight.data.stella import load_queries
from preflight.eval.splits import check_split, load_split
from preflight.index.store import PassageStore
from preflight.manifest import RunStart
from preflight.paths import INDEX_DIR, REPO_ROOT, SPLITS_DIR, STELLA_DIR
from preflight.retrieve.factory import build_pipeline, store_path
from preflight.retrieve.rerank import RERANKERS, CrossEncoderScorer, blend
from scripts.download_stella import verify_files
from scripts.tune_fusion import dev_only, score

OUT = REPO_ROOT / "results" / "tuning" / "rerank_dev.json"
STARTS = ("bm25_default", "hybrid_normalized_avg")
MODELS = tuple(RERANKERS)  # smallest first
DEPTHS = (50, 100)
# Tenths, so that weights are exact in the configs.
GRID = tuple(range(1, 11))
# Not tuned. Half precision on the GPU; passages are far shorter than 512 tokens.
FIXED: dict[str, Any] = {"device": "mps", "batch_size": 25, "max_length": 512}
TOLERANCE = 0.005


def rerank_config(model: str, depth: int, tenths: int) -> RerankConfig:
    params = {"model": model, "weight": tenths / 10} | FIXED
    return RerankConfig(method="cross_encoder", top_k=depth, out_k=depth, params=params)


def choose(rows: Sequence[dict]) -> dict:
    """The fastest setting within TOLERANCE of the best dev nDCG@10 (EVAL.md)."""
    best = max(r["ndcg_at_10"] for r in rows)
    close = [r for r in rows if r["ndcg_at_10"] >= best - TOLERANCE]
    return min(
        close,
        key=lambda r: (MODELS.index(r["model"]), r["depth"], -r["ndcg_at_10"], r["tenths"]),
    )


def choices(rows: Sequence[dict]) -> dict[str, dict]:
    """Config ID -> the setting it stands for."""
    return {
        "rerank_bm25": choose([r for r in rows if r["start"] == "bm25_default"]),
        "rerank_hybrid": choose([r for r in rows if r["start"] == "hybrid_normalized_avg"]),
        "rerank_alone": choose([r for r in rows if r["tenths"] == 10]),
    }


def main() -> None:
    start = RunStart.capture()
    if start.git_dirty:
        sys.exit("uncommitted changes: commit first")
    verify_files(STELLA_DIR, ["queries_en.jsonl", "qrels/test.tsv"])
    split = load_split(SPLITS_DIR / "stella_split_v2.json")
    everything = load_queries()
    check_split(split, everything)
    queries = dev_only(everything, split)

    pools = {}
    for name in STARTS:
        config = PipelineConfig.from_yaml(REPO_ROOT / "configs" / f"{name}.yaml")
        pipeline, _ = build_pipeline(config)
        pools[name] = [r.candidates[: max(DEPTHS)] for r in pipeline.run_batch(queries)]
        del pipeline

    store = PassageStore(store_path("stella", INDEX_DIR))
    rows = []
    for model in MODELS:
        scorer = CrossEncoderScorer(model, **FIXED)
        for name, pool in pools.items():
            raw = [
                scorer.scores(q.text, store.texts([c.passage_id for c in found]))
                for q, found in zip(queries, pool, strict=True)
            ]
            tried = [
                {"start": name, "model": model, "depth": depth, "tenths": tenths}
                | score(
                    [
                        blend(found[:depth], scores[:depth], tenths / 10)
                        for found, scores in zip(pool, raw, strict=True)
                    ],
                    queries,
                )
                for depth in DEPTHS
                for tenths in GRID
            ]
            rows += tried
            print(json.dumps(max(tried, key=lambda r: r["ndcg_at_10"])), flush=True)
    out = {
        "provenance": {
            "git_sha": start.git_sha,
            "git_dirty": start.git_dirty,
            "started_at": start.started_at.isoformat(),
        },
        "split_hash": split.hash,
        "queries": len(queries),
        "fixed": FIXED,
        "tolerance": TOLERANCE,
        "chosen": choices(rows),
        "rows": rows,
    }
    OUT.write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
