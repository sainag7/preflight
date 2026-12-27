"""Choose fusion weights on the dev queries. Test queries are never loaded into a search.

    uv run --extra bench python -m scripts.tune_fusion

For every embedder and both fusion methods, tries the dense weight from 0.0 to 1.0 in steps of
0.1 and saves every score to results/tuning/fusion_dev.json. The rule for choosing is in
EVAL.md and was fixed before any dense result existed.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence

from preflight.config import FusionConfig, PipelineConfig
from preflight.data.stella import load_qrels, load_queries
from preflight.eval.harness import evaluate
from preflight.eval.splits import Split, check_split, load_split
from preflight.manifest import RunStart
from preflight.paths import INDEX_DIR, REPO_ROOT, SPLITS_DIR, STELLA_DIR
from preflight.retrieve.factory import make_retriever
from preflight.retrieve.fusion import make_fuser
from preflight.schemas import Candidate, Query, RetrievalResult
from scripts.download_stella import verify_files

OUT = REPO_ROOT / "results" / "tuning" / "fusion_dev.json"
DENSE_CONFIGS = ("dense_arctic_l", "dense_arctic_m", "dense_bge_m3")
METHODS = ("rrf", "normalized_avg")
# Tenths, so that weights are exact in the configs.
GRID = tuple(range(11))
# The usual constant, not tuned (EVAL.md).
RRF_K = 60


def fusion_config(method: str, dense_tenths: int) -> FusionConfig:
    weights = {"bm25": (10 - dense_tenths) / 10, "dense": dense_tenths / 10}
    constant = {"k": RRF_K} if method == "rrf" else {}
    return FusionConfig(method=method, top_k=1000, params={"weights": weights} | constant)


def dev_only(queries: Sequence[Query], split: Split) -> list[Query]:
    keep = set(split.dev)
    return [q for q in queries if q.query_id in keep]


def choose(rows: Sequence[dict]) -> dict:
    """Best dev nDCG@10; if tied, the weight nearest one half, then the smaller weight."""
    return min(
        rows, key=lambda r: (-r["ndcg_at_10"], abs(r["dense_tenths"] - 5), r["dense_tenths"])
    )


def score(found: list[list[Candidate]], queries: Sequence[Query]) -> dict[str, float]:
    results = [
        RetrievalResult(query_id=q.query_id, candidates=c, timings_ms={}, config_id="tuning")
        for q, c in zip(queries, found, strict=True)
    ]
    metrics = evaluate(results, queries, load_qrels()).metrics
    return {
        "ndcg_at_10": metrics.get("ndcg_at_10").value,
        "ndcg_at_10_tcq": metrics.get("ndcg_at_10", "TCQ").value,
        "ndcg_at_10_taq": metrics.get("ndcg_at_10", "TAQ").value,
        "recall_at_100": metrics.get("recall_at_100").value,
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

    def search(config_id: str) -> list[list[Candidate]]:
        config = PipelineConfig.from_yaml(REPO_ROOT / "configs" / f"{config_id}.yaml")
        (cfg,) = config.retrievers.values()
        return make_retriever(cfg, config.corpus, INDEX_DIR).search_batch(queries, cfg.top_k)

    bm25 = search("bm25_default")
    rows, chosen = [], []
    for config_id in DENSE_CONFIGS:
        dense = search(config_id)
        for method in METHODS:
            tried = []
            for tenths in GRID:
                fuser = make_fuser(fusion_config(method, tenths))
                fused = [
                    fuser.fuse({"bm25": b, "dense": d}, 1000)
                    for b, d in zip(bm25, dense, strict=True)
                ]
                setup = {"dense": config_id, "method": method, "dense_tenths": tenths}
                tried.append(setup | score(fused, queries))
            rows += tried
            chosen.append(choose(tried))
            print(json.dumps(chosen[-1]), flush=True)
    out = {
        "provenance": {
            "git_sha": start.git_sha,
            "git_dirty": start.git_dirty,
            "started_at": start.started_at.isoformat(),
        },
        "split_hash": split.hash,
        "queries": len(queries),
        "chosen": chosen,
        "best": choose(chosen),
        "rows": rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
