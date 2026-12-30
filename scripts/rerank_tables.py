"""The Phase 3 tables: tuning on dev, the ladder, the planned comparisons, the default, latency.

Everything is computed from saved runs, results/tuning/rerank_dev.json and results/latency/. The
comparisons and the rule for the default are the ones in EVAL.md.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from preflight.eval.harness import MetricSummary
from preflight.eval.report import Comparison, Run, compare, holm
from preflight.paths import REPO_ROOT
from scripts.hybrid_tables import Load, comparison_rows

TUNING = REPO_ROOT / "results" / "tuning" / "rerank_dev.json"
LATENCY_DIR = REPO_ROOT / "results" / "latency"
NAMES = {
    "bm25_default": "BM25",
    "rerank_bm25": "BM25, reranked",
    "hybrid_normalized_avg": "Hybrid",
    "rerank_hybrid": "Hybrid, reranked",
    "rerank_alone": "Cross-encoder's own order",
}
PLANNED = [
    ("bm25_default", "rerank_bm25"),
    ("hybrid_normalized_avg", "rerank_hybrid"),
    ("bm25_default", "rerank_hybrid"),
    ("rerank_bm25", "rerank_hybrid"),
    ("bm25_default", "rerank_alone"),
]
# From simplest to most complex. The default only moves along when the next one is better on dev.
LADDER = ("bm25_default", "rerank_bm25", "hybrid_normalized_avg", "rerank_hybrid")


def load_tuning() -> dict[str, Any]:
    return json.loads(TUNING.read_text())


def planned_comparisons(load: Load) -> list[tuple[Comparison, float]]:
    """The planned pairs on test. Two that turn out to be the same systems count once."""
    found: dict[tuple[str, str], Comparison] = {}
    for a, b in PLANNED:
        before, after = load(a, "test"), load(b, "test")
        same_systems = (before.manifest.config_hash, after.manifest.config_hash)
        if same_systems not in found:
            found[same_systems] = compare(before, after)
    comparisons = list(found.values())
    return list(zip(comparisons, holm([c.p_value for c in comparisons]), strict=True))


def comparisons_block(load: Load) -> str:
    return comparison_rows(planned_comparisons(load), NAMES)


def default_steps(
    load: Load, ladder: Sequence[str] = LADDER
) -> tuple[str, list[tuple[Comparison, bool]]]:
    """The default system, and each step of the rule that chose it. Reads dev runs only."""
    current, steps = ladder[0], []
    for candidate in ladder[1:]:
        c = compare(load(current, "dev"), load(candidate, "dev"))
        moves = c.difference > 0 and c.p_value < 0.05
        steps.append((c, moves))
        if moves:
            current = candidate
    return current, steps


def default_block(
    load: Load, ladder: Sequence[str] = LADDER, names: Mapping[str, str] = NAMES
) -> str:
    chosen, steps = default_steps(load, ladder)
    lines = ["| Step, on dev | Difference in nDCG@10 | p | Result |", "|---|---|---|---|"]
    for c, moves in steps:
        lines.append(
            f"| {names[c.b]} vs {names[c.a]} "
            f"| {c.difference:+.3f} [{c.ci_low:+.3f}, {c.ci_high:+.3f}] | {c.p_value:.4f} "
            f"| {f'move to {names[c.b]}' if moves else f'keep {names[c.a]}'} |"
        )
    return "\n".join(
        [*lines, "", f"**Default system: {names[chosen]}** (`configs/{chosen}.yaml`)."]
    )


def _interval(s: MetricSummary) -> str:
    return f"{s.value:.3f} [{s.ci_low:.3f}, {s.ci_high:.3f}]"


def _recall(run: Run) -> str:
    # A list that was cut to 50 passages can't have a recall at 100.
    if max(r.n_retrieved for r in run.rows) < 100:
        return "n/a"
    return f"{run.metrics.get('recall_at_100').value:.3f}"


def ladder_block(load: Load, split: str) -> str:
    lines = [
        "| System | nDCG@10 | TCQ | TAQ | Recall@100 | MRR@10 |",
        "|---|---|---|---|---|---|",
    ]
    for config_id, name in NAMES.items():
        run = load(config_id, split)
        m = run.metrics
        lines.append(
            f"| {name} | {_interval(m.get('ndcg_at_10'))} | {m.get('ndcg_at_10', 'TCQ').value:.3f} "
            f"| {m.get('ndcg_at_10', 'TAQ').value:.3f} | {_recall(run)} "
            f"| {m.get('mrr_at_10').value:.3f} |"
        )
    if split == "dev":
        lines += ["", "Settings were chosen on these queries, so tuned scores are flattering."]
    return "\n".join(lines)


def _setting(row: dict[str, Any]) -> tuple[str, str, int]:
    return row["start"], row["model"], row["depth"]


def tuning_block(tuning: dict[str, Any]) -> str:
    rows = tuning["rows"]
    tenths = sorted({r["tenths"] for r in rows})
    # Bold marks the settings behind rerank_bm25 and rerank_hybrid.
    chosen = [tuning["chosen"][c] for c in ("rerank_bm25", "rerank_hybrid")]
    bold = {(*_setting(c), c["tenths"]) for c in chosen}
    lines = [
        f"| Start, model, passages read | {' | '.join(f'{t / 10:.1f}' for t in tenths)} |",
        "|---" * (len(tenths) + 1) + "|",
    ]
    for setting in dict.fromkeys(map(_setting, rows)):
        scores = {r["tenths"]: r["ndcg_at_10"] for r in rows if _setting(r) == setting}
        cells = [
            f"**{scores[t]:.3f}**" if (*setting, t) in bold else f"{scores[t]:.3f}" for t in tenths
        ]
        start, model, depth = setting
        lines.append(f"| {NAMES[start]}, {model}, {depth} | {' | '.join(cells)} |")
    return "\n".join(lines)


def load_latency(config_id: str) -> dict[str, Any]:
    return json.loads((LATENCY_DIR / f"{config_id}.json").read_text())


def latency_block(load: Load) -> str:
    lines = [
        "| System | Total p50 | Total p95 | BM25 p50 | Dense p50 | Rerank p50 | Disk "
        "| LLM cost per 1,000 queries |",
        "|---" * 8 + "|",
    ]
    for config_id, name in NAMES.items():
        saved, run = load_latency(config_id), load(config_id, "test")
        stages = saved["stages_ms"]
        cost = run.manifest.llm_cost_usd / len(run.rows) * 1000
        cells = [f"{stages['total'][p] / 1000:.2f} s" for p in ("p50", "p95")]
        cells += [
            f"{stages[s]['p50'] / 1000:.2f} s" if s in stages else ""
            for s in ("bm25", "dense", "rerank")
        ]
        cells += [f"{saved['disk_bytes'] / 1e9:.1f} GB", f"${cost:.2f}"]
        lines.append(f"| {name} | {' | '.join(cells)} |")
    saved = load_latency("bm25_default")
    note = f"{saved['queries']} dev queries, one at a time, on: {saved['hardware']}."
    return "\n".join([*lines, "", note])
