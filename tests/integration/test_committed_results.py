"""Committed splits and runs stay internally consistent. Needs neither STELLA nor Java."""

from __future__ import annotations

import json

import pytest

from preflight.config import PipelineConfig
from preflight.eval.harness import Metrics, QueryRow, summarize
from preflight.eval.splits import load_split
from preflight.paths import REPO_ROOT, RUNS_DIR, SPLITS_DIR
from preflight.schemas import RunManifest
from scripts import rerank_tables, tune_rerank
from scripts.diagnose.bm25_gap import BASELINE
from scripts.hybrid_tables import hybrids, load_tuning
from scripts.render_results import CHECK, DOC, GAP, load_run, render
from scripts.tune_fusion import DENSE_CONFIGS, GRID, METHODS, choose, fusion_config

# Published numbers refer to this split. Changing it needs a new file, not a new hash here.
SPLIT_V2 = "d8158ea01e07e970"


def test_the_split_has_not_changed():
    split = load_split(SPLITS_DIR / "stella_split_v2.json")
    assert (split.hash, len(split.dev), len(split.test)) == (SPLIT_V2, 300, 700)


def test_every_committed_metric_follows_from_its_per_query_rows():
    """A hand-edited number, or one from other code, cannot pass."""
    split = load_split(SPLITS_DIR / "stella_split_v2.json")
    members = {"dev": split.dev, "test": split.test, "full": split.dev + split.test}
    for run in RUNS_DIR.glob("*/manifest.json"):
        manifest = RunManifest.model_validate_json(run.read_text())
        rows = tuple(
            QueryRow.model_validate_json(line)
            for line in (run.parent / "per_query.jsonl").read_text().splitlines()
        )
        metrics = Metrics.model_validate_json((run.parent / "metrics.json").read_text())
        for ours, saved in zip(summarize(rows), metrics.summaries, strict=True):
            # Approximate only because the last digits of a float sum differ between CPUs.
            assert ours.model_dump() == pytest.approx(saved.model_dump(), abs=1e-9), run
        assert manifest.split_hash == split.hash
        assert {r.query_id for r in rows} == set(members[manifest.split]), run


def test_results_tables_match_the_saved_runs():
    text = DOC.read_text()
    assert render(text) == text, "run: uv run python -m scripts.render_results"


def test_the_gap_diagnosis_measured_the_same_baseline_as_the_real_run():
    """Two separate programs, one number: the diagnosis is about the system we report."""
    _, metrics = load_run("bm25_default", "full")
    baseline = json.loads(GAP.read_text())["rows"][0]
    assert baseline["variant"] == BASELINE
    assert baseline["ndcg_at_10"]["overall"] == pytest.approx(metrics.get("ndcg_at_10").value)


def test_a_separate_searcher_and_scorer_agree_with_the_real_run():
    _, metrics = load_run("bm25_default", "full")
    check = json.loads(CHECK.read_text())
    assert check["queries"] == metrics.get("ndcg_at_10").n_queries
    # Not exact: Anserini and trec_eval each order ties in their own way.
    assert check["ndcg_at_10"] == pytest.approx(metrics.get("ndcg_at_10").value, abs=1e-3)
    assert check["recall_at_100"] == pytest.approx(metrics.get("recall_at_100").value, abs=1e-3)


def test_tuning_saw_only_dev_and_chose_by_the_rule():
    tuning, split = load_tuning(), load_split(SPLITS_DIR / "stella_split_v2.json")
    assert (tuning["split_hash"], tuning["queries"]) == (split.hash, len(split.dev))
    assert tuning["provenance"]["git_dirty"] is False
    setups = [(d, m) for d in DENSE_CONFIGS for m in METHODS]
    tried = [(r["dense"], r["method"], r["dense_tenths"]) for r in tuning["rows"]]
    assert tried == [(d, m, t) for d, m in setups for t in GRID]
    chosen = [
        choose([r for r in tuning["rows"] if (r["dense"], r["method"]) == setup])
        for setup in setups
    ]
    assert (chosen, choose(chosen)) == (tuning["chosen"], tuning["best"])


def test_the_hybrid_configs_are_what_tuning_chose():
    tuning = load_tuning()
    embedder = tuning["best"]["dense"]
    dense = PipelineConfig.from_yaml(REPO_ROOT / "configs" / f"{embedder}.yaml")
    bm25 = PipelineConfig.from_yaml(REPO_ROOT / "configs" / "bm25_default.yaml")
    weights = {r["method"]: r["dense_tenths"] for r in tuning["chosen"] if r["dense"] == embedder}
    expected = {f"hybrid_{method}": (method, tenths) for method, tenths in weights.items()}
    assert set(hybrids(tuning)) == set(expected)
    for config_id, (method, tenths) in (expected | {"hybrid_rrf_even": ("rrf", 5)}).items():
        config = PipelineConfig.from_yaml(REPO_ROOT / "configs" / f"{config_id}.yaml")
        assert config.id == config_id
        assert config.retrievers == bm25.retrievers | dense.retrievers
        assert config.fusion == fusion_config(method, tenths)


def test_a_hybrid_run_scores_what_tuning_said_it_would():
    """The benchmark pipeline and the tuning script are separate callers of the same parts."""
    tuning = load_tuning()
    for row in tuning["chosen"]:
        if row["dense"] == tuning["best"]["dense"]:
            _, metrics = load_run(f"hybrid_{row['method']}", "dev")
            assert metrics.get("ndcg_at_10").value == pytest.approx(row["ndcg_at_10"], abs=1e-12)


def test_reranking_was_tuned_on_dev_and_chosen_by_the_rule():
    tuning, split = rerank_tables.load_tuning(), load_split(SPLITS_DIR / "stella_split_v2.json")
    assert (tuning["split_hash"], tuning["queries"]) == (split.hash, len(split.dev))
    assert tuning["provenance"]["git_dirty"] is False
    assert (tuning["fixed"], tuning["tolerance"]) == (tune_rerank.FIXED, tune_rerank.TOLERANCE)
    tried = [(r["model"], r["start"], r["depth"], r["tenths"]) for r in tuning["rows"]]
    assert tried == [
        (m, s, d, t)
        for m in tune_rerank.MODELS
        for s in tune_rerank.STARTS
        for d in tune_rerank.DEPTHS
        for t in tune_rerank.GRID
    ]
    assert tune_rerank.choices(tuning["rows"]) == tuning["chosen"]


def test_the_rerank_configs_are_what_tuning_chose():
    for config_id, row in rerank_tables.load_tuning()["chosen"].items():
        config = PipelineConfig.from_yaml(REPO_ROOT / "configs" / f"{config_id}.yaml")
        start = PipelineConfig.from_yaml(REPO_ROOT / "configs" / f"{row['start']}.yaml")
        assert config.id == config_id
        assert (config.retrievers, config.fusion) == (start.retrievers, start.fusion)
        assert config.rerank == tune_rerank.rerank_config(row["model"], row["depth"], row["tenths"])


def test_a_reranked_run_scores_what_tuning_said_it_would():
    for config_id, row in rerank_tables.load_tuning()["chosen"].items():
        _, metrics = load_run(config_id, "dev")
        assert metrics.get("ndcg_at_10").value == pytest.approx(row["ndcg_at_10"], abs=1e-12)


def test_latency_was_measured_on_the_configs_we_report():
    for config_id in rerank_tables.NAMES:
        saved = rerank_tables.load_latency(config_id)
        config = PipelineConfig.from_yaml(REPO_ROOT / "configs" / f"{config_id}.yaml")
        assert (saved["config_id"], saved["config_hash"]) == (config_id, config.config_hash)
        assert (saved["provenance"]["git_dirty"], saved["queries"]) == (False, 100)
