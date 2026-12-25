"""Committed splits and runs stay internally consistent. Needs neither STELLA nor Java."""

from __future__ import annotations

import pytest

from preflight.eval.harness import Metrics, QueryRow, summarize
from preflight.eval.splits import load_split
from preflight.paths import RUNS_DIR, SPLITS_DIR
from preflight.schemas import RunManifest

# Published numbers refer to this split. Changing it needs a new file, not a new hash here.
SPLIT_V1 = "9f524774d72302ee"


def test_the_split_has_not_changed():
    split = load_split(SPLITS_DIR / "stella_split_v1.json")
    assert (split.hash, len(split.dev), len(split.test)) == (SPLIT_V1, 300, 700)


def test_every_committed_metric_follows_from_its_per_query_rows():
    """A hand-edited number, or one from other code, cannot pass."""
    split = load_split(SPLITS_DIR / "stella_split_v1.json")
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
