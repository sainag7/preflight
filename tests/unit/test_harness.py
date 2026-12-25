from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from preflight.config import PipelineConfig
from preflight.eval import harness
from preflight.eval.harness import Evaluation, Metrics, QueryRow, evaluate, write_run
from preflight.eval.stats import bootstrap_ci
from preflight.schemas import Candidate, DatasetRef, Qrel, Query, RetrievalResult, RunManifest

CONFIG = PipelineConfig.model_validate(
    {"id": "fake", "corpus": "fixture", "retrievers": {"r": {"impl": "x", "top_k": 200}}}
)


def query(qid: str, qtype: Any, intent: str, doc: str) -> Query:
    return Query(query_id=qid, text="t", qtype=qtype, intent=intent, source_doc_id=doc)


def result(qid: str, rank: int | None, depth: int = 150, config_id: str = "fake"):
    """The relevant passage of query X is "X-rel"; every other passage is a filler."""
    ids = [f"filler{i:03}" for i in range(depth)]
    if rank:
        ids[rank - 1] = f"{qid}-rel"
    return RetrievalResult(
        query_id=qid,
        candidates=[Candidate(passage_id=p, score=float(-i)) for i, p in enumerate(ids)],
        timings_ms={},
        config_id=config_id,
    )


QUERIES = [
    query("q1", "TCQ", "risk", "d1"),
    query("q2", "TAQ", "risk", "d1"),
    query("q3", "TCQ", "risk", "d2"),
    query("q4", "TAQ", "steps", "d3"),
]
QRELS = [Qrel(query_id=q.query_id, passage_id=f"{q.query_id}-rel", relevance=1) for q in QUERIES]
RESULTS = [result("q1", 1), result("q2", 3), result("q3", 50), result("q4", None)]


@pytest.fixture
def evaluation() -> Evaluation:
    return evaluate(RESULTS, QUERIES, QRELS)


def test_per_query_rows(evaluation: Evaluation):
    q1, q2, q3, q4 = evaluation.per_query
    assert [r.rank for r in (q1, q2, q3, q4)] == [1, 3, 50, None]
    assert (q2.ndcg_at_10, q2.mrr_at_10, q2.recall_at_100) == (1 / math.log2(4), 1 / 3, 1)
    assert (q3.ndcg_at_10, q3.mrr_at_10, q3.recall_at_100) == (0, 0, 1)
    assert (q4.ndcg_at_10, q4.mrr_at_10, q4.recall_at_100) == (0, 0, 0)
    assert q1.top_10[0] == "q1-rel"
    assert len(q1.top_10) == 10
    assert (q1.source_doc_id, q1.intent, q1.qtype, q1.n_retrieved) == ("d1", "risk", "TCQ", 150)


def test_slices_have_the_right_queries_documents_and_values(evaluation: Evaluation):
    m = evaluation.metrics
    sizes = {
        (s.qtype, s.intent): (s.n_queries, s.n_documents, s.value)
        for s in m.summaries
        if s.metric == "recall_at_100"
    }
    assert sizes == {
        (None, None): (4, 3, 0.75),
        (None, "risk"): (3, 2, 1),
        (None, "steps"): (1, 1, 0),
        ("TCQ", None): (2, 2, 1),
        ("TAQ", None): (2, 2, 0.5),
        ("TCQ", "risk"): (2, 2, 1),
        ("TAQ", "risk"): (1, 1, 1),
        ("TAQ", "steps"): (1, 1, 0),
    }
    assert m.get("ndcg_at_10").value == pytest.approx((1 + 0.5) / 4)
    assert m.get("mrr_at_10", qtype="TCQ").value == 0.5
    with pytest.raises(KeyError):
        m.get("ndcg_at_10", qtype="TCQ", intent="steps")


def test_intervals_resample_documents(evaluation: Evaluation):
    overall = evaluation.metrics.get("ndcg_at_10")
    expected = bootstrap_ci([1, 0.5, 0, 0], ["d1", "d1", "d2", "d3"])
    assert (overall.ci_low, overall.ci_high) == expected
    # One document cannot show how much documents vary, so no interval is claimed.
    single = evaluation.metrics.get("ndcg_at_10", intent="steps")
    assert (single.ci_low, single.ci_high) == (None, None)


def test_an_empty_result_list_is_a_miss_not_an_error():
    evaluation = evaluate([*RESULTS[:3], result("q4", None, depth=0)], QUERIES, QRELS)
    assert evaluation.per_query[3].n_retrieved == 0
    assert evaluation.metrics.get("recall_at_100").value == 0.75


def test_qrels_may_cover_more_queries_than_were_run():
    evaluation = evaluate(RESULTS[:2], QUERIES[:2], QRELS)
    assert evaluation.metrics.get("ndcg_at_10").n_queries == 2


@pytest.mark.parametrize(
    ("results", "queries", "qrels", "message"),
    [
        (RESULTS[:3], QUERIES, QRELS, "1 queries have no result, e.g. q4"),
        (RESULTS, QUERIES[:3], QRELS, "1 results have no query, e.g. q4"),
        ([*RESULTS, RESULTS[0]], QUERIES, QRELS, "duplicate result"),
        (RESULTS, [*QUERIES, QUERIES[0]], QRELS, "duplicate query"),
        (RESULTS, QUERIES, [*QRELS, QRELS[0]], "duplicate qrel"),
        (RESULTS, QUERIES, QRELS[:3], "q4 has no relevant passage"),
        ([], [], QRELS, "no queries"),
        ([*RESULTS[:3], result("q4", 1, config_id="b")], QUERIES, QRELS, "several configs"),
        (
            RESULTS,
            [*QUERIES[:3], QUERIES[3].model_copy(update={"source_doc_id": None})],
            QRELS,
            "q4 has no source_doc_id",
        ),
    ],
)
def test_anything_that_would_distort_an_average_raises(
    results: list[RetrievalResult], queries: list[Query], qrels: list[Qrel], message: str
):
    with pytest.raises(ValueError, match=message):
        evaluate(results, queries, qrels)


def test_a_repeated_or_unsorted_ranking_raises():
    hits = RESULTS[0].candidates
    for broken, message in (([hits[0], hits[0]], "duplicate"), (hits[::-1], "not sorted")):
        bad = RESULTS[0].model_copy(update={"candidates": broken})
        with pytest.raises(ValueError, match=message):
            evaluate([bad, *RESULTS[1:]], QUERIES, QRELS)


@pytest.fixture
def manifest() -> RunManifest:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    return RunManifest(
        run_id="run1",
        git_sha="0" * 40,
        git_dirty=False,
        command="pytest",
        config=CONFIG.model_dump(mode="json"),
        config_hash=CONFIG.config_hash,
        dataset=DatasetRef(
            name="fixture", revision="fixture-v1", n_passages=5, is_full_corpus=False
        ),
        split="fixture",
        tuned_on="none",
        hardware="none",
        started_at=now,
        finished_at=now,
    )


def test_a_saved_run_reads_back_unchanged(
    manifest: RunManifest, evaluation: Evaluation, tmp_path: Path
):
    runs = tmp_path / "runs"
    run_dir = write_run(manifest, evaluation, runs)
    assert run_dir == runs / "run1"
    # No temporary directory is left behind.
    assert list(runs.iterdir()) == [run_dir]
    names = {"manifest.json", "metrics.json", "per_query.jsonl"}
    assert {p.name for p in run_dir.iterdir()} == names

    assert RunManifest.model_validate_json((run_dir / "manifest.json").read_text()) == manifest
    text = (run_dir / "metrics.json").read_text()
    assert Metrics.model_validate_json(text) == evaluation.metrics
    # Table scripts may read plain JSON, so these names are part of the format.
    plain = json.loads(text)
    assert plain["intervals"].items() >= {"n_resamples": 1000, "seed": 0, "level": 0.95}.items()
    assert plain["summaries"][0].keys() == {
        *("metric", "qtype", "intent", "value", "ci_low", "ci_high"),
        *("n_queries", "n_documents"),
    }
    rows = (run_dir / "per_query.jsonl").read_text().splitlines()
    assert tuple(map(QueryRow.model_validate_json, rows)) == evaluation.per_query


def test_a_past_run_is_never_overwritten(
    manifest: RunManifest, evaluation: Evaluation, tmp_path: Path
):
    before = (write_run(manifest, evaluation, tmp_path) / "metrics.json").read_bytes()
    with pytest.raises(FileExistsError):
        write_run(manifest, evaluate(RESULTS[:2], QUERIES[:2], QRELS), tmp_path)
    assert (tmp_path / "run1" / "metrics.json").read_bytes() == before


def test_a_failed_write_leaves_nothing(
    manifest: RunManifest,
    evaluation: Evaluation,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    write_text = Path.write_text

    def disk_full(self: Path, text: str) -> int:
        if self.name == "per_query.jsonl":
            raise OSError("disk full")
        return write_text(self, text)

    monkeypatch.setattr(harness.Path, "write_text", disk_full)
    with pytest.raises(OSError, match="disk full"):
        write_run(manifest, evaluation, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_scores_cannot_be_saved_under_another_config(manifest: RunManifest, tmp_path: Path):
    other = [r.model_copy(update={"config_id": "other"}) for r in RESULTS]
    with pytest.raises(ValueError, match="different configs"):
        write_run(manifest, evaluate(other, QUERIES, QRELS), tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_recall_at_100_stops_at_100():
    """A miss here would quietly report Recall@1000 under the wrong name."""
    results = [result("q1", 100), result("q2", 101), result("q3", 150), result("q4", 1)]
    rows = evaluate(results, QUERIES, QRELS).per_query
    assert [r.recall_at_100 for r in rows] == [1, 0, 0, 1]
    assert [r.rank for r in rows] == [100, 101, 150, 1]
