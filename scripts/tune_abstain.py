"""Choose when to say "no source found", then measure that choice.

    uv run --extra bench python -m scripts.tune_abstain

The rule is in EVAL.md and was committed before any of these scores existed. The threshold is
fixed from the dev questions before a test question is searched.
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Sequence
from typing import Any

import numpy as np

from preflight.config import PipelineConfig
from preflight.data.stella import load_qrels, load_queries
from preflight.eval.questions import STANDINS, load_questions
from preflight.eval.splits import check_split, load_split
from preflight.generate.abstain import confidence
from preflight.manifest import RunStart
from preflight.paths import REPO_ROOT, SPLITS_DIR, STELLA_DIR
from preflight.retrieve.factory import build_pipeline
from preflight.retrieve.pipeline import Pipeline
from preflight.schemas import Query, RetrievalResult
from scripts.download_stella import verify_files

OUT = REPO_ROOT / "results" / "tuning" / "abstain.json"
PASSAGES = 8
PERCENTILE = 5


def threshold(scores: Sequence[float]) -> float:
    """Rounded down, so rounding never refuses more questions."""
    return math.floor(float(np.percentile(scores, PERCENTILE)) * 10) / 10


def refused(scores: Sequence[float], limit: float) -> dict[str, Any]:
    n = sum(s < limit for s in scores)
    return {"questions": len(scores), "refused": n, "share": round(n / len(scores), 3)}


def answerable(results: Sequence[RetrievalResult], right: dict[str, str]) -> list[float]:
    """Confidence for each question whose right passage is among those we would write from."""
    kept = []
    for result in results:
        top = result.candidates[:PASSAGES]
        if right[result.query_id] in {c.passage_id for c in top}:
            kept.append(confidence(top))
    return kept


def search(
    pipeline: Pipeline, queries: Sequence[Query], ids: Sequence[str]
) -> list[RetrievalResult]:
    keep = set(ids)
    return pipeline.run_batch([q for q in queries if q.query_id in keep])


def main() -> None:
    start = RunStart.capture()
    if start.git_dirty:
        sys.exit("uncommitted changes: commit first")
    verify_files(STELLA_DIR, ["queries_en.jsonl", "qrels/test.tsv"])
    split = load_split(SPLITS_DIR / "stella_split_v2.json")
    queries = load_queries()
    check_split(split, queries)
    right = {q.query_id: q.passage_id for q in load_qrels()}

    config = PipelineConfig.from_yaml(REPO_ROOT / "configs" / "rerank_bm25.yaml")
    pipeline, _ = build_pipeline(config)

    dev = answerable(search(pipeline, queries, split.dev), right)
    limit = threshold(dev)
    print(f"threshold {limit} from {len(dev)} dev questions", flush=True)
    test = answerable(search(pipeline, queries, split.test), right)
    del pipeline  # its model, before the next one is loaded

    product, _ = build_pipeline(PipelineConfig.from_yaml(REPO_ROOT / "configs" / "product.yaml"))
    asked = load_questions(STANDINS)
    found = product.run_batch(
        [Query(query_id=q.question_id, text=q.text, qtype="user") for q in asked]
    )
    scores = [confidence(r.candidates[:PASSAGES]) for r in found]
    standins = [
        {"question_id": q.question_id, "expected": q.expected, "confidence": round(s, 3)}
        for q, s in zip(asked, scores, strict=True)
    ]
    out = {
        "provenance": {
            "git_sha": start.git_sha,
            "git_dirty": start.git_dirty,
            "started_at": start.started_at.isoformat(),
        },
        "split_hash": split.hash,
        "config_id": config.id,
        "passages": PASSAGES,
        "percentile": PERCENTILE,
        "threshold": limit,
        "answerable_dev": refused(dev, limit),
        "answerable_test": refused(test, limit),
        "standins": {
            kind: refused(
                [s for q, s in zip(asked, scores, strict=True) if q.expected == kind], limit
            )
            for kind in ("covered", "outside")
        },
        "standin_scores": standins,
    }
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps({k: out[k] for k in ("answerable_dev", "answerable_test", "standins")}))


if __name__ == "__main__":
    main()
