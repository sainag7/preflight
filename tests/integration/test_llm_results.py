"""Committed results that used an LLM still follow from the plan and the saved replies."""

from __future__ import annotations

import json

import pytest

from preflight.config import PipelineConfig
from preflight.eval.splits import load_split
from preflight.llm.record import load_replies
from preflight.paths import REPO_ROOT, RUNS_DIR, SPLITS_DIR
from scripts import llm_tables, tune_rewrite
from scripts.render_results import saved_run

CONFIGS = REPO_ROOT / "configs"
WITH_LLM = ("rewrite_bm25", "rewrite_rerank", "listwise_bm25", "listwise_rerank")


def _config(name: str) -> PipelineConfig:
    return PipelineConfig.from_yaml(CONFIGS / f"{name}.yaml")


def test_rewriting_was_tuned_on_dev_and_chosen_by_the_rule():
    tuning, split = llm_tables.load_tuning(), load_split(SPLITS_DIR / "stella_split_v2.json")
    assert (tuning["split_hash"], tuning["queries"]) == (split.hash, len(split.dev))
    assert tuning["provenance"]["git_dirty"] is False
    assert tuning["model"] == tune_rewrite.MODEL.model_dump()
    tried = [(r["method"], r["tenths"]) for r in tuning["rows"]]
    assert tried == [(m, t) for m in tune_rewrite.METHODS for t in tune_rewrite.GRID]
    assert tune_rewrite.choose(tuning["rows"]) == tuning["chosen"]


def test_the_rewriting_configs_are_what_tuning_chose():
    chosen = llm_tables.load_tuning()["chosen"]
    expected = tune_rewrite.rewrite_config(chosen["method"], chosen["tenths"])
    assert _config("rewrite_bm25") == expected
    both = _config("rewrite_rerank")
    assert (both.retrievers, both.rewrite, both.fusion) == (
        expected.retrievers,
        expected.rewrite,
        expected.fusion,
    )
    assert both.rerank == _config("rerank_bm25").rerank


def test_a_rewriting_run_scores_what_tuning_said_it_would():
    run = saved_run("rewrite_bm25", "dev")
    chosen = llm_tables.load_tuning()["chosen"]
    assert run.metrics.get("ndcg_at_10").value == pytest.approx(chosen["ndcg_at_10"], abs=1e-12)


@pytest.mark.parametrize("split", ["dev", "test"])
@pytest.mark.parametrize("name", WITH_LLM)
def test_the_reported_cost_is_the_sum_of_the_saved_replies(name: str, split: str):
    run = saved_run(name, split)
    assert run.manifest.config_hash == _config(name).config_hash
    replies = load_replies([RUNS_DIR / run.manifest.run_id / "replies.jsonl"])
    assert run.manifest.llm_cost_usd == pytest.approx(sum(r.cost_usd for r in replies.values()))
    calls = {"listwise_bm25": 9}.get(name, 1)
    assert len(replies) == calls * len(run.rows)


def test_each_llm_system_ran_on_test_once():
    """Sai agreed to one paid run each (D-043). A second try could pick the luckier replies."""
    found = []
    for file in RUNS_DIR.glob("*/replies.jsonl"):
        manifest = json.loads((file.parent / "manifest.json").read_text())
        if manifest["split"] != "dev":
            found.append((manifest["split"], manifest["config"]["id"]))
    assert sorted(found) == sorted(("test", name) for name in WITH_LLM)


@pytest.mark.parametrize("name", WITH_LLM)
def test_test_runs_can_be_reported(name: str):
    assert saved_run(name, "test").manifest.is_reportable


def test_both_rewriting_systems_used_the_same_rewrites():
    a, b = (
        load_replies([RUNS_DIR / saved_run(name, "test").manifest.run_id / "replies.jsonl"])
        for name in ("rewrite_bm25", "rewrite_rerank")
    )
    assert a == b


def test_the_comparisons_are_the_four_in_the_plan():
    assert llm_tables.PLANNED == [
        ("bm25_default", "rewrite_bm25"),
        ("rerank_bm25", "rewrite_rerank"),
        ("rerank_bm25", "listwise_bm25"),
        ("rerank_bm25", "listwise_rerank"),
    ]
    for c, corrected in llm_tables.planned_comparisons(saved_run):
        assert c.p_value <= corrected <= 1
