"""The Phase 2 tables on made-up runs, written before any real result existed."""

from __future__ import annotations

from typing import Any

import pytest

from preflight.eval.harness import evaluate
from preflight.eval.report import Run
from preflight.schemas import Candidate, Qrel, Query, RetrievalResult
from scripts import hybrid_tables
from scripts.hybrid_tables import (
    DENSE,
    NAMES,
    comparisons_block,
    hybrids,
    ladder_block,
    planned_comparisons,
    setup_block,
    tuning_block,
)
from tests.unit.test_report import _run

# Rank of the relevant passage for every query, per system.
RANKS = dict.fromkeys(NAMES, 2) | {"hybrid_rrf": 1, "dense_bge_m3": 9}
TUNING: dict[str, Any] = {
    "rows": [
        {"dense": d, "method": m, "dense_tenths": t, "ndcg_at_10": 0.5 + t / 100}
        for d in DENSE
        for m in ("rrf", "normalized_avg")
        for t in (0, 5, 10)
    ],
    "chosen": [
        {"dense": d, "method": m, "dense_tenths": 10}
        for d in DENSE
        for m in ("rrf", "normalized_avg")
    ],
    "best": {"dense": "dense_arctic_l", "method": "rrf", "dense_tenths": 10},
}


def load(config_id: str, _: str) -> Run:
    return ranked_run(config_id, RANKS[config_id])


def ranked_run(config_id: str, rank: int) -> Run:
    """A run in which the relevant passage has the same rank for every query."""
    queries = [
        Query(
            query_id=f"q{i:02d}",
            text="t",
            qtype="TCQ" if i % 2 else "TAQ",
            intent="x",
            source_doc_id=f"d{i // 2}",
        )
        for i in range(40)
    ]
    results = []
    for q in queries:
        ids = [f"filler{n}" for n in range(10)]
        ids[rank - 1] = q.query_id
        found = [Candidate(passage_id=p, score=float(-n)) for n, p in enumerate(ids)]
        results.append(
            RetrievalResult(
                query_id=q.query_id, candidates=found, timings_ms={}, config_id=config_id
            )
        )
    qrels = [Qrel(query_id=q.query_id, passage_id=q.query_id, relevance=1) for q in queries]
    evaluation = evaluate(results, queries, qrels)
    base = _run(config_id, [1, 1])
    return base.model_copy(update={"metrics": evaluation.metrics, "rows": evaluation.per_query})


def test_exactly_the_five_planned_comparisons():
    found = planned_comparisons(load, TUNING)
    assert [(c.a, c.b) for c, _ in found] == [
        ("bm25_default", "dense_arctic_l"),
        ("bm25_default", "dense_arctic_m"),
        ("bm25_default", "dense_bge_m3"),
        ("bm25_default", "hybrid_rrf"),
        ("hybrid_normalized_avg", "hybrid_rrf"),
    ]
    assert all(corrected >= c.p_value for c, corrected in found)


def test_the_hybrid_is_whichever_method_won_on_dev():
    assert hybrids(TUNING) == ("hybrid_rrf", "hybrid_normalized_avg")
    other = TUNING | {"best": TUNING["best"] | {"method": "normalized_avg"}}
    assert hybrids(other) == ("hybrid_normalized_avg", "hybrid_rrf")


def test_verdicts_follow_direction_and_corrected_p():
    lines = comparisons_block(load, TUNING).splitlines()[2:]
    verdicts = [line.split(" | ")[-1].strip(" |") for line in lines]
    same = "no reliable difference"
    assert verdicts == [same, same, "worse", "better", "better"]


def test_the_verdict_uses_the_corrected_p(monkeypatch: pytest.MonkeyPatch):
    c = planned_comparisons(load, TUNING)[3][0].model_copy(update={"p_value": 0.03})
    monkeypatch.setattr(hybrid_tables, "planned_comparisons", lambda *_: [(c, 0.09), (c, 0.04)])
    lines = comparisons_block(load, TUNING).splitlines()[2:]
    assert ["no reliable difference" in line for line in lines] == [True, False]


def test_every_system_and_weight_appears():
    ladder = ladder_block(load, "test")
    assert all(f"| {name} |" in ladder for name in NAMES.values())
    assert "flattering" in ladder_block(load, "dev")
    assert "flattering" not in ladder
    assert tuning_block(TUNING).count("**0.600**") == 6


@pytest.mark.parametrize("model", ["Arctic-L v2.0", "BGE-M3"])
def test_a_missed_setup_check_is_visible(model: str):
    # Made-up ranks, so neither lands on its published score.
    (line,) = [x for x in setup_block(load).splitlines() if x.startswith(f"| {model}")]
    assert "**no**" in line or "yes" in line
