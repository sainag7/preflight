"""The evaluation script, with the index and the benchmark files replaced by small fakes."""

from __future__ import annotations

from pathlib import Path

import pytest

from preflight.config import PipelineConfig
from preflight.data.stella import dataset_ref, load_qrels
from preflight.eval.harness import Metrics, QueryRow
from preflight.eval.splits import make_split
from preflight.manifest import RunStart
from preflight.paths import REPO_ROOT
from preflight.retrieve.pipeline import Pipeline
from preflight.schemas import STELLA_PASSAGES, IndexMeta, Passage, Query, RunManifest
from scripts import run_eval
from tests.conftest import MINI
from tests.fakes import OverlapRetriever
from tests.unit.test_factory import _meta

CONFIG = str(REPO_ROOT / "configs" / "bm25_default.yaml")


@pytest.fixture
def fake_benchmark(
    passages: list[Passage],
    queries: list[Query],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    def pipeline(config: PipelineConfig, _: Path) -> tuple[Pipeline, dict[str, IndexMeta]]:
        meta = _meta(6).model_copy(update={"dataset": dataset_ref("stella", STELLA_PASSAGES)})
        return Pipeline(config, {"bm25": OverlapRetriever(passages)}), {"bm25": meta}

    split_file = tmp_path / "split.json"
    split_file.write_text(make_split(queries, dev_fraction=0.4).model_dump_json())
    monkeypatch.setattr(run_eval, "SPLIT_FILE", split_file)
    monkeypatch.setattr(run_eval, "build_pipeline", pipeline)
    monkeypatch.setattr(run_eval, "verify_files", lambda *_: None)
    monkeypatch.setattr(run_eval, "load_queries", lambda: queries)
    monkeypatch.setattr(run_eval, "load_qrels", lambda: load_qrels(MINI))
    return tmp_path / "runs"


def _run(runs: Path, split: str, *extra: str) -> Path:
    args = ["--config", CONFIG, "--split", split, "--tuned-on", "none", "--runs-dir", str(runs)]
    before = set(runs.glob("*"))
    assert run_eval.main([*args, *extra]) == 0
    (new,) = set(runs.glob("*")) - before
    return new


def test_each_split_scores_only_its_own_queries(fake_benchmark: Path, queries: list[Query]):
    ids: dict[str, set[str]] = {}
    for split in ("dev", "test", "full"):
        run = _run(fake_benchmark, split, "--allow-dirty")
        rows = (run / "per_query.jsonl").read_text().splitlines()
        ids[split] = {QueryRow.model_validate_json(r).query_id for r in rows}
        manifest = RunManifest.model_validate_json((run / "manifest.json").read_text())
        assert (manifest.split, manifest.split_hash is not None) == (split, True)
        metrics = Metrics.model_validate_json((run / "metrics.json").read_text())
        assert metrics.get("ndcg_at_10").n_queries == len(rows)
    assert ids["dev"].isdisjoint(ids["test"])
    assert ids["dev"] | ids["test"] == ids["full"] == {q.query_id for q in queries}


def test_uncommitted_code_is_refused(fake_benchmark: Path, monkeypatch: pytest.MonkeyPatch):
    dirty = RunStart(RunStart.capture().started_at, "a" * 40, True)
    monkeypatch.setattr(run_eval.RunStart, "capture", lambda: dirty)
    with pytest.raises(SystemExit):
        _run(fake_benchmark, "test")
    assert not fake_benchmark.exists()
