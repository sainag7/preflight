"""Compares saved runs query by query. Reads only committed files, so anyone can redo it."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from pydantic import Field, FiniteFloat

from preflight.eval.harness import MetricName, Metrics, QueryRow
from preflight.eval.stats import bootstrap_ci, paired_permutation_test
from preflight.schemas import Contract, QueryType, RunManifest


class Run(Contract):
    manifest: RunManifest
    metrics: Metrics
    rows: tuple[QueryRow, ...]


class Comparison(Contract):
    """`b` minus `a` on the same queries. Positive means `b` is better."""

    a: str
    b: str
    metric: MetricName
    qtype: QueryType | None
    difference: FiniteFloat
    ci_low: FiniteFloat
    ci_high: FiniteFloat
    p_value: float = Field(gt=0, le=1)
    n_queries: int


def load_run(runs_dir: Path, config_id: str, split: str, *, reportable: bool = True) -> Run:
    """The latest run of a config on a split. Never falls back to one that can't be reported."""
    found = []
    for path in runs_dir.glob("*/manifest.json"):
        manifest = RunManifest.model_validate_json(path.read_text())
        if (manifest.config["id"], manifest.split) != (config_id, split):
            continue
        if manifest.is_reportable or not reportable:
            found.append((manifest.started_at, path.parent, manifest))
    if not found:
        raise ValueError(f"no usable run of {config_id} on {split}")
    _, directory, manifest = max(found)
    lines = (directory / "per_query.jsonl").read_text().splitlines()
    return Run(
        manifest=manifest,
        metrics=Metrics.model_validate_json((directory / "metrics.json").read_text()),
        rows=tuple(QueryRow.model_validate_json(line) for line in lines),
    )


def compare(
    a: Run, b: Run, metric: MetricName = "ndcg_at_10", qtype: QueryType | None = None
) -> Comparison:
    """Paired, because both systems answered the same queries: the difference on each query
    is far less noisy than the two averages are.
    """
    if a.manifest.split_hash != b.manifest.split_hash or a.manifest.split != b.manifest.split:
        raise ValueError("the runs used different splits")
    if a.manifest.dataset != b.manifest.dataset:
        raise ValueError("the runs searched different corpora")
    ours = {r.query_id: r for r in a.rows if qtype in (None, r.qtype)}
    theirs = {r.query_id: r for r in b.rows if qtype in (None, r.qtype)}
    if ours.keys() != theirs.keys():
        raise ValueError("the runs answered different queries")
    ids = sorted(ours)
    x = [getattr(ours[i], metric) for i in ids]
    y = [getattr(theirs[i], metric) for i in ids]
    documents = [ours[i].source_doc_id for i in ids]
    differences = [after - before for before, after in zip(x, y, strict=True)]
    low, high = bootstrap_ci(differences, documents)
    return Comparison(
        a=a.manifest.config["id"],
        b=b.manifest.config["id"],
        metric=metric,
        qtype=qtype,
        difference=sum(differences) / len(differences),
        ci_low=low,
        ci_high=high,
        p_value=paired_permutation_test(x, y, documents),
        n_queries=len(ids),
    )


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm's correction for making several comparisons at once.

    Try enough systems and one will look better by luck. The smallest p-value is multiplied by
    the number of comparisons, the next by one fewer, and so on, never decreasing.
    """
    order = sorted(range(len(p_values)), key=lambda i: p_values[i])
    adjusted = [0.0] * len(p_values)
    running = 0.0
    for position, i in enumerate(order):
        running = max(running, min(1.0, p_values[i] * (len(p_values) - position)))
        adjusted[i] = running
    return adjusted
