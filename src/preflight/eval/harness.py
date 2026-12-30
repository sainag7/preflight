"""Scores a set of rankings and saves the run.

The main risk here is a silently wrong average, so `evaluate` checks that every query was
answered exactly once before it computes anything.
"""

from __future__ import annotations

import tempfile
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, get_args

from pydantic import Field, FiniteFloat

from preflight.eval.metrics import mrr_at_k, ndcg_at_k, recall_at_k
from preflight.eval.stats import bootstrap_ci
from preflight.llm.record import FILE
from preflight.manifest import write_manifest
from preflight.retrieve.checks import check_ranking
from preflight.schemas import Contract, Qrel, Query, QueryType, RetrievalResult, RunManifest

MetricName = Literal["ndcg_at_10", "recall_at_100", "mrr_at_10"]


class IntervalSettings(Contract):
    """How the intervals were made, stored next to them so they can be reproduced."""

    method: str = "percentile bootstrap over source documents"
    n_resamples: int = 1000
    seed: int = 0
    level: float = 0.95


class QueryRow(Contract):
    """One query's outcome. A paired test between two runs needs only these rows."""

    query_id: str
    qtype: QueryType
    intent: str | None
    source_doc_id: str
    # Rank of the first relevant passage at any depth; null if it was not retrieved.
    rank: int | None = Field(ge=1)
    # How deep the list went. Recall@100 of a 10-item list is really Recall@10.
    n_retrieved: int = Field(ge=0)
    ndcg_at_10: FiniteFloat
    recall_at_100: FiniteFloat
    mrr_at_10: FiniteFloat
    top_10: tuple[str, ...]


class MetricSummary(Contract):
    """One metric on one slice. A null qtype or intent means "all of them"."""

    metric: MetricName
    qtype: QueryType | None
    intent: str | None
    value: FiniteFloat
    # Null when the slice has a single document, which cannot give an interval.
    ci_low: FiniteFloat | None
    ci_high: FiniteFloat | None
    n_queries: int = Field(gt=0)
    n_documents: int = Field(gt=0)


class Metrics(Contract):
    """The contents of metrics.json."""

    config_id: str
    intervals: IntervalSettings
    summaries: tuple[MetricSummary, ...]

    def get(
        self, metric: MetricName, qtype: QueryType | None = None, intent: str | None = None
    ) -> MetricSummary:
        for s in self.summaries:
            if (s.metric, s.qtype, s.intent) == (metric, qtype, intent):
                return s
        raise KeyError((metric, qtype, intent))


class Evaluation(Contract):
    metrics: Metrics
    per_query: tuple[QueryRow, ...]


def evaluate(
    results: Sequence[RetrievalResult], queries: Sequence[Query], qrels: Sequence[Qrel]
) -> Evaluation:
    """Score `results` for exactly `queries`. Raises rather than average over a gap.

    `qrels` may cover more queries than were run, so dev can use the full file. A query
    that retrieved nothing still needs a result, with an empty list, and scores 0.
    """
    if not queries:
        raise ValueError("no queries to evaluate")
    query_ids = _unique("query", [q.query_id for q in queries])
    result_ids = _unique("result for query", [r.query_id for r in results])
    if missing := query_ids - result_ids:
        raise ValueError(f"{len(missing)} queries have no result, e.g. {min(missing)}")
    if extra := result_ids - query_ids:
        raise ValueError(f"{len(extra)} results have no query, e.g. {min(extra)}")
    config_ids = {r.config_id for r in results}
    if len(config_ids) != 1:
        raise ValueError(f"results come from several configs: {sorted(config_ids)}")

    _unique("qrel", [(q.query_id, q.passage_id) for q in qrels])
    relevant: dict[str, dict[str, int]] = defaultdict(dict)
    for qrel in qrels:
        relevant[qrel.query_id][qrel.passage_id] = qrel.relevance

    by_query = {r.query_id: r for r in results}
    rows = tuple(_score(q, by_query[q.query_id], relevant.get(q.query_id, {})) for q in queries)
    metrics = Metrics(
        config_id=config_ids.pop(), intervals=IntervalSettings(), summaries=summarize(rows)
    )
    return Evaluation(metrics=metrics, per_query=rows)


def write_run(
    manifest: RunManifest, evaluation: Evaluation, runs_dir: Path, replies: str = ""
) -> Path:
    """Save manifest.json, metrics.json and per_query.jsonl; return the run directory. A run that
    used an LLM also saves its `replies`, so that it can be repeated (D-040).

    Files are written to a temporary directory that is renamed at the end, so a run
    directory either has all its files or does not exist.
    """
    if manifest.config.get("id") != evaluation.metrics.config_id:
        raise ValueError("the manifest and the evaluation come from different configs")
    run_dir = runs_dir / manifest.run_id
    # Checked here because write_manifest only sees the temporary directory.
    if run_dir.exists():
        raise FileExistsError(run_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".incomplete-", dir=runs_dir) as tmp:
        staged = write_manifest(manifest, Path(tmp)).parent
        (staged / "metrics.json").write_text(evaluation.metrics.model_dump_json(indent=2) + "\n")
        (staged / "per_query.jsonl").write_text(
            "".join(row.model_dump_json() + "\n" for row in evaluation.per_query)
        )
        if replies:
            (staged / FILE).write_text(replies)
        staged.rename(run_dir)
    return run_dir


def _unique[T](what: str, ids: Sequence[T]) -> set[T]:
    unique = set(ids)
    if len(unique) != len(ids):
        raise ValueError(f"duplicate {what}")
    return unique


def _score(query: Query, result: RetrievalResult, relevant: dict[str, int]) -> QueryRow:
    if query.source_doc_id is None:
        raise ValueError(f"{query.query_id} has no source_doc_id, which the intervals need")
    if not any(grade > 0 for grade in relevant.values()):
        raise ValueError(f"{query.query_id} has no relevant passage in the qrels")
    # Metrics use list order, so an unsorted or repeated hit would be scored wrongly.
    check_ranking(query.query_id, result.candidates, limit=len(result.candidates))
    ids = [c.passage_id for c in result.candidates]
    return QueryRow(
        query_id=query.query_id,
        qtype=query.qtype,
        intent=query.intent,
        source_doc_id=query.source_doc_id,
        rank=next((r for r, p in enumerate(ids, start=1) if relevant.get(p, 0) > 0), None),
        n_retrieved=len(ids),
        ndcg_at_10=ndcg_at_k(ids, relevant, 10),
        recall_at_100=recall_at_k(ids, relevant, 100),
        mrr_at_10=mrr_at_k(ids, relevant, 10),
        top_10=tuple(ids[:10]),
    )


def summarize(rows: Sequence[QueryRow]) -> tuple[MetricSummary, ...]:
    """Overall, by qtype, by intent, and by qtype x intent."""
    qtypes: list[QueryType] = sorted({r.qtype for r in rows})
    intents = sorted({r.intent for r in rows if r.intent is not None})
    summaries = []
    for qtype in (None, *qtypes):
        for intent in (None, *intents):
            chosen = [r for r in rows if qtype in (None, r.qtype) and intent in (None, r.intent)]
            if chosen:
                summaries += [_summary(m, qtype, intent, chosen) for m in get_args(MetricName)]
    return tuple(summaries)


def _summary(
    metric: MetricName, qtype: QueryType | None, intent: str | None, rows: Sequence[QueryRow]
) -> MetricSummary:
    values = [getattr(r, metric) for r in rows]
    documents = [r.source_doc_id for r in rows]
    n_documents = len(set(documents))
    settings = IntervalSettings()
    low, high = None, None
    if n_documents > 1:
        low, high = bootstrap_ci(
            values, documents, settings.n_resamples, settings.seed, settings.level
        )
    return MetricSummary(
        metric=metric,
        qtype=qtype,
        intent=intent,
        value=sum(values) / len(values),
        ci_low=low,
        ci_high=high,
        n_queries=len(rows),
        n_documents=n_documents,
    )
