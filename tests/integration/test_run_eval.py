"""The evaluation script, with the index and the benchmark files replaced by small fakes."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from preflight.config import PipelineConfig
from preflight.data.stella import dataset_ref, load_qrels
from preflight.eval.harness import Metrics, QueryRow
from preflight.eval.splits import Split, make_split
from preflight.interfaces import LLMClient
from preflight.llm.budget import Budget
from preflight.manifest import RunStart
from preflight.paths import REPO_ROOT
from preflight.retrieve.factory import make_reranker
from preflight.retrieve.pipeline import Pipeline
from preflight.schemas import (
    STELLA_PASSAGES,
    STELLA_TEXT_SHA256,
    IndexMeta,
    Passage,
    Query,
    RunManifest,
)
from scripts import llm_replies, run_eval
from scripts.download_stella import verify_files
from tests.conftest import MINI
from tests.fakes import OverlapRetriever, ScriptedLLM, reply
from tests.unit.test_factory import _meta

CONFIG = str(REPO_ROOT / "configs" / "bm25_default.yaml")


@pytest.fixture
def fake_benchmark(
    passages: list[Passage],
    queries: list[Query],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Path:
    def pipeline(config: PipelineConfig, *_: Any) -> tuple[Pipeline, dict[str, IndexMeta]]:
        meta = _meta(6).model_copy(
            update={
                "dataset": dataset_ref("stella", STELLA_PASSAGES),
                "text_sha256": STELLA_TEXT_SHA256,
            }
        )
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


def test_a_tuned_config_is_recorded_as_tuned(fake_benchmark: Path):
    run = _run(fake_benchmark, "full", "--allow-dirty", "--tuned-on", "dev")
    manifest = RunManifest.model_validate_json((run / "manifest.json").read_text())
    assert manifest.tuned_on == "dev"
    assert manifest.caveat


def test_wrong_label_files_stop_the_run(fake_benchmark: Path, monkeypatch: pytest.MonkeyPatch):
    # The real check, on a directory whose files have the right names but the wrong content.
    monkeypatch.setattr(run_eval, "verify_files", verify_files)
    monkeypatch.setattr(run_eval, "STELLA_DIR", MINI)
    with pytest.raises(ValueError, match="SHA-256"):
        _run(fake_benchmark, "full", "--allow-dirty")


def test_a_split_that_divides_a_document_stops_the_run(fake_benchmark: Path, queries: list[Query]):
    twins = [q.query_id for q in queries if q.source_doc_id == queries[0].source_doc_id]
    rest = [q.query_id for q in queries if q.query_id not in twins]
    bad = Split(seed=0, dev=(twins[0],), test=(*twins[1:], *rest))
    run_eval.SPLIT_FILE.write_text(bad.model_dump_json())
    with pytest.raises(ValueError, match="both sides"):
        _run(fake_benchmark, "full", "--allow-dirty")


def test_the_manifest_records_the_models_the_config_uses(
    fake_benchmark: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(run_eval, "model_ids", lambda config: {config.id: "hub/model@rev"})
    run = _run(fake_benchmark, "test", "--allow-dirty")
    manifest = RunManifest.model_validate_json((run / "manifest.json").read_text())
    assert manifest.model_ids == {"bm25_default": "hub/model@rev"}


def test_a_paid_run_needs_consent_and_can_then_be_repeated_for_free(
    fake_benchmark: Path,
    passages: list[Passage],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    llm = ScriptedLLM(**{"claude-haiku-5-5": [reply({"order": [2, 1]}, cost=0.01)]})
    fake = run_eval.build_pipeline

    class Store:
        def texts(self, passage_ids: list[str]) -> list[str]:
            return [f"text of {pid}" for pid in passage_ids]

    def pipeline(config: PipelineConfig, root: Path, client: LLMClient):
        _, metas = fake(PipelineConfig.from_yaml(CONFIG), root)
        assert config.rerank
        reranker = make_reranker(config.rerank, Store(), client)  # pyright: ignore[reportArgumentType]
        return Pipeline(config, {"bm25": OverlapRetriever(passages)}, reranker=reranker), metas

    monkeypatch.setattr(run_eval, "build_pipeline", pipeline)
    monkeypatch.setattr(llm_replies, "TUNING_DIR", fake_benchmark)
    monkeypatch.setattr(llm_replies, "RUNS_DIR", fake_benchmark)
    ledger = fake_benchmark / "ledger.jsonl"
    monkeypatch.setattr(llm_replies.Budget, "from_env", lambda: Budget(1.0, ledger))
    monkeypatch.setattr(llm_replies.AnthropicClient, "from_env", lambda: llm)
    config = str(REPO_ROOT / "configs" / "listwise_bm25.yaml")
    args = ["--config", config, "--split", "dev", "--tuned-on", "none", "--allow-dirty"]
    args += ["--runs-dir", str(fake_benchmark)]

    assert run_eval.main(args) == 0
    assert "Nothing was sent" in capsys.readouterr().out
    assert (llm.calls, list(fake_benchmark.glob("*listwise*"))) == ([], [])

    # If nothing usable comes back, the scores would be BM25's under the LLM's name.
    declined = ScriptedLLM(**{"claude-haiku-5-5": [reply(None, "refusal")]})
    monkeypatch.setattr(llm_replies.AnthropicClient, "from_env", lambda: declined)
    with pytest.raises(SystemExit):
        run_eval.main([*args, "--confirm-spend"])
    assert declined.calls
    assert list(fake_benchmark.glob("*listwise*")) == []

    monkeypatch.setattr(llm_replies.AnthropicClient, "from_env", lambda: llm)
    assert run_eval.main([*args, "--confirm-spend"]) == 0
    (paid,) = fake_benchmark.glob("*listwise*")
    manifest = RunManifest.model_validate_json((paid / "manifest.json").read_text())
    calls = len(llm.calls)
    assert calls > 0
    assert manifest.llm_cost_usd == pytest.approx(0.01 * calls)
    assert len((paid / "replies.jsonl").read_text().splitlines()) == calls

    monkeypatch.setattr(run_eval.RunStart, "capture", _an_hour_earlier())
    assert run_eval.main(args) == 0
    (again,) = set(fake_benchmark.glob("*listwise*")) - {paid}
    assert len(llm.calls) == calls
    for name in ("per_query.jsonl", "metrics.json", "replies.jsonl"):
        assert (again / name).read_text() == (paid / name).read_text()
    manifest = RunManifest.model_validate_json((again / "manifest.json").read_text())
    assert manifest.llm_cost_usd == pytest.approx(0.01 * calls)


def _an_hour_earlier() -> Any:
    start = RunStart.capture()
    earlier = RunStart(start.started_at - timedelta(hours=1), start.git_sha, start.git_dirty)
    return lambda: earlier
