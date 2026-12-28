"""The Phase 3 tables on made-up runs, written before any real reranker score existed."""

from __future__ import annotations

from typing import Any

import pytest

from preflight.eval.report import Run
from preflight.schemas import config_digest
from scripts import rerank_tables
from scripts.rerank_tables import (
    LADDER,
    NAMES,
    comparisons_block,
    default_block,
    default_steps,
    ladder_block,
    latency_block,
    planned_comparisons,
    tuning_block,
)
from tests.unit.test_hybrid_tables import ranked_run

SAME = "no reliable difference"


def loader(ranks: dict[str, int], seen: list[str] | None = None, twins: tuple[str, ...] = ()):
    """Runs in which every query has the same rank. `twins` share one configuration."""

    def load(config_id: str, split: str) -> Run:
        if seen is not None:
            seen.append(split)
        run = ranked_run(config_id, ranks[config_id])
        config = run.manifest.config | {"note": "twin" if config_id in twins else config_id}
        manifest = run.manifest.model_copy(
            update={"config": config, "config_hash": config_digest(config)}
        )
        return run.model_copy(update={"manifest": manifest})

    return load


RANKS = {
    "bm25_default": 3,
    "rerank_bm25": 2,
    "hybrid_normalized_avg": 3,
    "rerank_hybrid": 2,
    "rerank_alone": 5,
}


def test_exactly_the_planned_comparisons_on_test():
    seen: list[str] = []
    found = planned_comparisons(loader(RANKS, seen))
    assert [(c.a, c.b) for c, _ in found] == [
        ("bm25_default", "rerank_bm25"),
        ("hybrid_normalized_avg", "rerank_hybrid"),
        ("bm25_default", "rerank_hybrid"),
        ("rerank_bm25", "rerank_hybrid"),
        ("bm25_default", "rerank_alone"),
    ]
    assert set(seen) == {"test"}
    # The smallest of five p-values is multiplied by five.
    assert found[0][1] == pytest.approx(found[0][0].p_value * 5)
    lines = comparisons_block(loader(RANKS)).splitlines()[2:]
    verdicts = [line.split(" | ")[-1].strip(" |") for line in lines]
    assert verdicts == ["better", "better", "better", SAME, "worse"]


def test_two_names_for_one_system_are_compared_once():
    ranks = RANKS | {"rerank_alone": 2}
    found = planned_comparisons(loader(ranks, twins=("rerank_bm25", "rerank_alone")))
    assert len(found) == 4
    assert "rerank_alone" not in {c.b for c, _ in found}


@pytest.mark.parametrize(
    ("ranks", "default"),
    [
        ((3, 3, 3, 3), "bm25_default"),
        ((3, 2, 3, 2), "rerank_bm25"),
        ((3, 2, 3, 1), "rerank_hybrid"),
        ((3, 4, 2, 3), "hybrid_normalized_avg"),
        ((1, 2, 3, 4), "bm25_default"),
    ],
)
def test_the_default_moves_only_for_a_reliable_gain_on_dev(ranks: tuple[int, ...], default: str):
    seen: list[str] = []
    load = loader(dict(zip(LADDER, ranks, strict=True)), seen)
    chosen, steps = default_steps(load)
    assert chosen == default
    assert set(seen) == {"dev"}
    assert len(steps) == 3
    assert f"**Default system: {NAMES[default]}**" in default_block(load)


def test_a_gain_that_could_be_luck_is_not_enough(monkeypatch: pytest.MonkeyPatch):
    real = rerank_tables.compare
    monkeypatch.setattr(
        rerank_tables, "compare", lambda a, b: real(a, b).model_copy(update={"p_value": 0.05})
    )
    assert default_steps(loader(RANKS))[0] == "bm25_default"


def test_recall_at_100_is_not_claimed_for_shorter_lists():
    # The made-up lists hold 10 passages.
    lines = ladder_block(loader(RANKS), "test").splitlines()[2:]
    assert len(lines) == len(NAMES)
    assert all("| n/a |" in line for line in lines)
    assert "flattering" in ladder_block(loader(RANKS), "dev")


def test_the_tuning_table_marks_both_choices():
    rows: list[dict[str, Any]] = [
        {"start": s, "model": m, "depth": d, "tenths": t, "ndcg_at_10": 0.5 + t / 100}
        for m in ("minilm-l6", "bge-v2-m3")
        for s in ("bm25_default", "hybrid_normalized_avg")
        for d in (50, 100)
        for t in (1, 10)
    ]
    tuning = {"rows": rows, "chosen": {"rerank_bm25": rows[1], "rerank_hybrid": rows[4]}}
    lines = tuning_block(tuning).splitlines()
    assert len(lines) == 2 + 8
    assert lines[2] == "| BM25, minilm-l6, 50 | 0.510 | **0.600** |"
    assert sum(line.count("**") for line in lines) == 4


def test_latency_is_shown_in_seconds_with_the_cost(monkeypatch: pytest.MonkeyPatch):
    def saved(config_id: str) -> dict[str, Any]:
        stages = {"bm25": {"p50": 120, "p95": 200}, "total": {"p50": 1500.0, "p95": 2500.0}}
        return {"stages_ms": stages, "disk_bytes": 2.5e9, "queries": 100, "hardware": "a Mac"}

    def load(config_id: str, split: str) -> Run:
        run = loader(RANKS)(config_id, split)
        return run.model_copy(
            update={"manifest": run.manifest.model_copy(update={"llm_cost_usd": 0.02})}
        )

    monkeypatch.setattr(rerank_tables, "load_latency", saved)
    lines = latency_block(load).splitlines()
    # 40 made-up queries for $0.02 is $0.50 per 1,000.
    assert lines[2] == "| BM25 | 1.50 s | 2.50 s | 0.12 s |  |  | 2.5 GB | $0.50 |"
    assert lines[-1] == "100 dev queries, one at a time, on: a Mac."
