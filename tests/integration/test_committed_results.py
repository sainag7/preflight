"""Committed splits and runs stay internally consistent. Needs neither STELLA nor Java."""

from __future__ import annotations

import json

import pytest

from preflight.eval.harness import Metrics, QueryRow, summarize
from preflight.eval.splits import load_split
from preflight.paths import RUNS_DIR, SPLITS_DIR
from preflight.schemas import RunManifest
from scripts.diagnose.bm25_gap import BASELINE
from scripts.render_results import CHECK, DOC, GAP, load_run, render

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
