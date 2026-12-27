"""The Phase 2 tables: setup checks, the ladder, tuning on dev, and the planned test comparisons.

Everything is computed from saved runs and results/tuning/fusion_dev.json. The comparisons are
exactly the five listed in EVAL.md, so none can be added or dropped after seeing the results.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from preflight.eval.harness import MetricSummary
from preflight.eval.report import Comparison, Run, compare, holm
from preflight.paths import REPO_ROOT

TUNING = REPO_ROOT / "results" / "tuning" / "fusion_dev.json"
PUBLISHED = REPO_ROOT / "results" / "published" / "stella_table6.json"

# Our config -> the paper's name for the model.
REPRODUCED = {"dense_arctic_l": "Arctic-Embed-2.0-L", "dense_bge_m3": "BGE-M3"}
TOLERANCE = 0.02
NAMES = {
    "bm25_default": "BM25",
    "dense_arctic_l": "Arctic-L v2.0",
    "dense_arctic_m": "Arctic-M v1.5",
    "dense_bge_m3": "BGE-M3",
    "hybrid_rrf_even": "BM25 + dense, RRF, equal weights",
    "hybrid_rrf": "BM25 + dense, RRF, tuned",
    "hybrid_normalized_avg": "BM25 + dense, normalized average, tuned",
}
DENSE = ("dense_arctic_l", "dense_arctic_m", "dense_bge_m3")

# (config ID, split) -> run
Load = Callable[[str, str], Run]


def load_tuning() -> dict[str, Any]:
    return json.loads(TUNING.read_text())


def hybrids(tuning: dict[str, Any]) -> tuple[str, str]:
    """Config IDs of "the hybrid" (best on dev) and of the other fusion method."""
    best = tuning["best"]["method"]
    (other,) = {"rrf", "normalized_avg"} - {best}
    return f"hybrid_{best}", f"hybrid_{other}"


def planned_comparisons(load: Load, tuning: dict[str, Any]) -> list[tuple[Comparison, float]]:
    """The five comparisons in EVAL.md, each with its Holm-corrected p-value."""
    best, other = hybrids(tuning)
    pairs = [("bm25_default", d) for d in DENSE] + [("bm25_default", best), (other, best)]
    found = [compare(load(a, "test"), load(b, "test")) for a, b in pairs]
    return list(zip(found, holm([c.p_value for c in found]), strict=True))


def _interval(s: MetricSummary) -> str:
    return f"{s.value:.3f} [{s.ci_low:.3f}, {s.ci_high:.3f}]"


def setup_block(load: Load) -> str:
    models = json.loads(PUBLISHED.read_text())["models"]
    lines = [
        "| Model | Queries | Published | Ours | Difference | Within 0.02? |",
        "|---|---|---|---|---|---|",
    ]
    for config_id, paper_name in REPRODUCED.items():
        metrics, published = load(config_id, "full").metrics, models[paper_name]
        ours = metrics.get("ndcg_at_10").value
        difference = ours - published["overall"]
        verdict = "yes" if abs(difference) <= TOLERANCE else "**no**"
        lines.append(
            f"| {NAMES[config_id]} | All | {published['overall']:.3f} | {ours:.3f} "
            f"| {difference:+.3f} | {verdict} |"
        )
        for qtype in ("TCQ", "TAQ"):
            theirs, value = published[qtype]["Avg"], metrics.get("ndcg_at_10", qtype).value
            lines.append(f"| | {qtype} | {theirs:.3f} | {value:.3f} | {value - theirs:+.3f} | |")
    return "\n".join(lines)


def ladder_block(load: Load, split: str) -> str:
    lines = [
        "| System | nDCG@10 | TCQ | TAQ | Recall@100 | MRR@10 |",
        "|---|---|---|---|---|---|",
    ]
    for config_id, name in NAMES.items():
        m = load(config_id, split).metrics
        lines.append(
            f"| {name} | {_interval(m.get('ndcg_at_10'))} | {m.get('ndcg_at_10', 'TCQ').value:.3f} "
            f"| {m.get('ndcg_at_10', 'TAQ').value:.3f} | {m.get('recall_at_100').value:.3f} "
            f"| {m.get('mrr_at_10').value:.3f} |"
        )
    if split == "dev":
        lines += ["", "Settings were chosen on these queries, so the hybrid scores are flattering."]
    return "\n".join(lines)


def tuning_block(tuning: dict[str, Any]) -> str:
    tenths = sorted({r["dense_tenths"] for r in tuning["rows"]})
    lines = [
        f"| Embedder and method | {' | '.join(f'{t / 10:.1f}' for t in tenths)} |",
        "|---" * (len(tenths) + 1) + "|",
    ]
    for chosen in tuning["chosen"]:
        setup = (chosen["dense"], chosen["method"])
        scores = {
            r["dense_tenths"]: r["ndcg_at_10"]
            for r in tuning["rows"]
            if (r["dense"], r["method"]) == setup
        }
        cells = [
            f"**{scores[t]:.3f}**" if t == chosen["dense_tenths"] else f"{scores[t]:.3f}"
            for t in tenths
        ]
        lines.append(f"| {NAMES[setup[0]]}, {setup[1]} | {' | '.join(cells)} |")
    return "\n".join(lines)


def comparisons_block(load: Load, tuning: dict[str, Any]) -> str:
    return comparison_rows(planned_comparisons(load, tuning), NAMES)


def comparison_rows(found: list[tuple[Comparison, float]], names: dict[str, str]) -> str:
    lines = [
        "| Comparison | Difference in nDCG@10 | p | p, corrected | Verdict |",
        "|---|---|---|---|---|",
    ]
    for c, corrected in found:
        if corrected >= 0.05:
            verdict = "no reliable difference"
        else:
            verdict = f"{'better' if c.difference > 0 else 'worse'}"
        lines.append(
            f"| {names[c.b]} vs {names[c.a]} "
            f"| {c.difference:+.3f} [{c.ci_low:+.3f}, {c.ci_high:+.3f}] "
            f"| {c.p_value:.4f} | {corrected:.4f} | {verdict} |"
        )
    return "\n".join(lines)
