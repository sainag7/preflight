from __future__ import annotations

from scripts.tune_fusion import GRID, choose, fusion_config


def _row(tenths: int, value: float) -> dict:
    return {"dense_tenths": tenths, "ndcg_at_10": value}


def test_the_best_score_wins_and_ties_go_to_the_more_even_weight():
    assert choose([_row(1, 0.8), _row(9, 0.9), _row(5, 0.7)])["dense_tenths"] == 9
    assert choose([_row(0, 0.8), _row(3, 0.8), _row(4, 0.8), _row(6, 0.8)])["dense_tenths"] == 4


def test_the_grid_runs_from_keyword_only_to_dense_only():
    ends = [fusion_config("rrf", t).params["weights"] for t in (GRID[0], GRID[-1])]
    assert ends == [{"bm25": 1.0, "dense": 0.0}, {"bm25": 0.0, "dense": 1.0}]
    for tenths in GRID:
        assert sum(fusion_config("rrf", tenths).params["weights"].values()) == 1
