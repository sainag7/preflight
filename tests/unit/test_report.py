from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from preflight.eval.harness import Metrics, MetricSummary, QueryRow
from preflight.eval.report import Run, compare, holm, load_run
from preflight.schemas import DatasetRef, RunManifest, config_digest


def _run(config_id: str, ranks: list[int | None], split_hash: str = "s") -> Run:
    config = {"id": config_id, "corpus": "stella_dev_corpus"}
    now = datetime.now(UTC)
    manifest = RunManifest(
        run_id=f"r-{config_id}",
        git_sha="a" * 40,
        git_dirty=False,
        command="c",
        config=config,
        config_hash=config_digest(config),
        dataset=DatasetRef(
            name="stella_dev_corpus", revision="a" * 40, n_passages=9, is_full_corpus=False
        ),
        split="test",
        split_hash=split_hash,
        tuned_on="none",
        hardware="h",
        started_at=now,
        finished_at=now,
    )
    rows = tuple(
        QueryRow(
            query_id=f"q{i:03d}",
            qtype="TCQ" if i % 2 else "TAQ",
            intent="x",
            source_doc_id=f"d{i // 2}",
            rank=rank,
            n_retrieved=100,
            ndcg_at_10=0.0 if rank is None else 1.0 / rank,
            recall_at_100=float(rank is not None),
            mrr_at_10=0.0 if rank is None else 1.0 / rank,
            top_10=(),
        )
        for i, rank in enumerate(ranks)
    )
    summary = MetricSummary(
        metric="ndcg_at_10",
        qtype=None,
        intent=None,
        value=0,
        ci_low=None,
        ci_high=None,
        n_queries=1,
        n_documents=1,
    )
    metrics = Metrics.model_validate(
        {"config_id": config_id, "intervals": {}, "summaries": [summary]}
    )
    return Run(manifest=manifest, metrics=metrics, rows=rows)


def test_a_clear_improvement_and_its_mirror_image():
    worse, better = _run("a", [2] * 60), _run("b", [1] * 60)
    up, down = compare(worse, better), compare(better, worse)
    assert (up.a, up.b, up.n_queries) == ("a", "b", 60)
    assert (up.difference, up.ci_low, up.ci_high) == (0.5, 0.5, 0.5)
    assert up.p_value < 0.001
    assert down.difference == -0.5


def test_identical_runs_show_no_difference():
    run = _run("a", [1, 3, None, 2] * 10)
    same = compare(run, run)
    assert (same.difference, same.p_value) == (0, 1)


def test_one_query_type_at_a_time():
    a = _run("a", [2, 1] * 20)
    b = _run("b", [1, 1] * 20)
    assert compare(a, b, qtype="TAQ").difference == 0.5
    assert compare(a, b, qtype="TCQ").difference == 0


def test_runs_that_are_not_comparable_are_refused():
    with pytest.raises(ValueError, match="different splits"):
        compare(_run("a", [1, 2]), _run("b", [1, 2], split_hash="other"))
    with pytest.raises(ValueError, match="different queries"):
        compare(_run("a", [1, 2, 1]), _run("b", [1, 2]))


def _save(run: Run, runs_dir: Path) -> None:
    directory = runs_dir / run.manifest.run_id
    directory.mkdir()
    (directory / "manifest.json").write_text(run.manifest.model_dump_json())
    (directory / "metrics.json").write_text(run.metrics.model_dump_json())
    (directory / "per_query.jsonl").write_text(
        "\n".join(r.model_dump_json() for r in run.rows) + "\n"
    )


def test_a_run_that_cannot_be_traced_is_not_used(tmp_path: Path):
    run = _run("a", [1, 2])
    _save(run, tmp_path)
    with pytest.raises(ValueError, match="no usable run"):
        load_run(tmp_path, "a", "test")
    assert load_run(tmp_path, "a", "test", traceable=False) == run


def test_the_latest_run_is_used(tmp_path: Path):
    run = _run("a", [1, 2])
    # Named so that neither alphabetical nor creation order gives the right answer by luck.
    for name, days in (("r-b", 1), ("r-a", 2), ("r-c", 0)):
        start = run.manifest.started_at + timedelta(days=days)
        update = {"run_id": name, "started_at": start, "finished_at": start}
        _save(run.model_copy(update={"manifest": run.manifest.model_copy(update=update)}), tmp_path)
    assert load_run(tmp_path, "a", "test", traceable=False).manifest.run_id == "r-a"


def test_holm_by_hand():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert holm([0.6, 0.7]) == [1.0, 1.0]
    assert holm([]) == []
