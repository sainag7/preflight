from __future__ import annotations

import pytest

from preflight.retrieve.rerank import RERANKERS
from scripts.measure_latency import summarize
from scripts.tune_rerank import choices, choose, rerank_config


def _row(ndcg: float, model: str = "bge-v2-m3", depth: int = 100, tenths: int = 5, start="b"):
    return {"start": start, "model": model, "depth": depth, "tenths": tenths, "ndcg_at_10": ndcg}


def test_the_fastest_setting_close_to_the_best_wins():
    best = _row(0.900)
    assert choose([best, _row(0.894, "minilm-l6")]) == best
    small = _row(0.896, "minilm-l6")
    assert choose([best, small]) == small
    # Model size counts before depth, and depth before the score.
    shallow = _row(0.899, "gte-modernbert", 50)
    assert choose([best, shallow, small]) == small
    assert choose([_row(0.9), _row(0.897, depth=50), _row(0.898, depth=50)]) == _row(
        0.898, depth=50
    )
    assert choose([_row(0.9, tenths=7), _row(0.9, tenths=3)])["tenths"] == 3


def test_models_are_listed_from_fastest_to_slowest():
    assert list(RERANKERS) == ["minilm-l6", "gte-modernbert", "bge-v2-m3"]


def test_each_config_is_chosen_from_its_own_settings():
    rows = [
        _row(0.80, start="bm25_default"),
        _row(0.95, start="hybrid_normalized_avg"),
        _row(0.70, start="bm25_default", tenths=10),
        _row(0.60, start="hybrid_normalized_avg", tenths=10),
    ]
    found = choices(rows)
    assert found == {"rerank_bm25": rows[0], "rerank_hybrid": rows[1], "rerank_alone": rows[2]}


def test_the_config_says_what_was_tuned():
    config = rerank_config("minilm-l6", 50, 3)
    assert (config.top_k, config.out_k) == (50, 50)
    assert (config.params["model"], config.params["weight"]) == ("minilm-l6", 0.3)


def test_percentiles_are_per_stage():
    timings = [{"bm25": float(i), "total": 10.0 * i} for i in range(101)]
    assert summarize(timings) == {
        "bm25": pytest.approx({"p50": 50, "p95": 95}),
        "total": pytest.approx({"p50": 500, "p95": 950}),
    }
