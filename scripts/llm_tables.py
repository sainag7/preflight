"""The tables for query rewriting and LLM reranking: tuning, dev scores, cost and the default.

Everything is computed from saved runs and results/tuning/rewrite_dev.json. The rule for the
default is the one in EVAL.md.
"""

from __future__ import annotations

import json
from typing import Any

from preflight.eval.report import Comparison, compare, holm
from preflight.paths import REPO_ROOT, RUNS_DIR
from scripts import rerank_tables as rerank
from scripts.hybrid_tables import Load, comparison_rows

TUNING = REPO_ROOT / "results" / "tuning" / "rewrite_dev.json"
NAMES = {
    "bm25_default": "BM25",
    "rewrite_bm25": "BM25, rewritten",
    "listwise_bm25": "BM25, reranked by the LLM",
    "rerank_bm25": "BM25, reranked locally",
    "rewrite_rerank": "BM25, rewritten, reranked locally",
    "listwise_rerank": "BM25, reranked locally, then by the LLM",
}
# From the plan. The default moves along only when the next one is better on dev.
LADDER = ("rerank_bm25", "rewrite_rerank", "listwise_rerank")
PLANNED = [
    ("bm25_default", "rewrite_bm25"),
    ("rerank_bm25", "rewrite_rerank"),
    ("rerank_bm25", "listwise_bm25"),
    ("rerank_bm25", "listwise_rerank"),
]


def load_tuning() -> dict[str, Any]:
    return json.loads(TUNING.read_text())


def tuning_block() -> str:
    tuning = load_tuning()
    rows, chosen = tuning["rows"], tuning["chosen"]
    tenths = sorted({r["tenths"] for r in rows})
    lines = [
        f"| Method | {' | '.join(f'{t / 10:.1f}' for t in tenths)} |",
        "|---" * (len(tenths) + 1) + "|",
    ]
    for method in dict.fromkeys(r["method"] for r in rows):
        cells = [
            f"**{r['ndcg_at_10']:.3f}**" if r == chosen else f"{r['ndcg_at_10']:.3f}"
            for r in rows
            if r["method"] == method
        ]
        lines.append(f"| {method} | {' | '.join(cells)} |")
    asked = sum(tuning["replies"].values())
    unusable = asked - tuning["replies"].get("end_turn", 0)
    note = f"{asked} rewrites, {unusable} unusable, ${tuning['cost_usd']:.2f} in all."
    return "\n".join([*lines, "", note])


def scores_block(load: Load, split: str) -> str:
    lines = [
        "| System | nDCG@10 | TCQ | TAQ | Recall@100 | LLM cost per 1,000 queries |",
        "|---|---|---|---|---|---|",
    ]
    for config_id, name in NAMES.items():
        run = load(config_id, split)
        m, s = run.metrics, run.metrics.get("ndcg_at_10")
        cost = run.manifest.llm_cost_usd / len(run.rows) * 1000
        lines.append(
            f"| {name} | {s.value:.3f} [{s.ci_low:.3f}, {s.ci_high:.3f}] "
            f"| {m.get('ndcg_at_10', 'TCQ').value:.3f} | {m.get('ndcg_at_10', 'TAQ').value:.3f} "
            f"| {m.get('recall_at_100').value:.3f} | ${cost:.2f} |"
        )
    return "\n".join(lines)


def dev_comparisons_block(load: Load) -> str:
    """For orientation: these settings were chosen on dev, and nothing is corrected for."""
    pairs = [
        ("bm25_default", "rewrite_bm25", None),
        ("bm25_default", "rewrite_bm25", "TAQ"),
        ("bm25_default", "listwise_bm25", None),
        ("rerank_bm25", "listwise_bm25", None),
    ]
    lines = ["| Comparison, on dev | Difference in nDCG@10 | p |", "|---|---|---|"]
    for a, b, qtype in pairs:
        c = compare(load(a, "dev"), load(b, "dev"), qtype=qtype)
        which = f", {qtype} queries only" if qtype else ""
        lines.append(
            f"| {NAMES[b]} vs {NAMES[a]}{which} "
            f"| {c.difference:+.3f} [{c.ci_low:+.3f}, {c.ci_high:+.3f}] | {c.p_value:.4f} |"
        )
    return "\n".join(lines)


def planned_comparisons(load: Load, split: str = "test") -> list[tuple[Comparison, float]]:
    found = [compare(load(a, split), load(b, split)) for a, b in PLANNED]
    return list(zip(found, holm([c.p_value for c in found]), strict=True))


def comparisons_block(load: Load) -> str:
    """The four planned ones, then the TAQ queries that EVAL.md also promises for the first."""
    taq = compare(load("bm25_default", "test"), load("rewrite_bm25", "test"), qtype="TAQ")
    note = (
        f"{NAMES[taq.b]} vs {NAMES[taq.a]}, TAQ queries only: {taq.difference:+.3f} "
        f"[{taq.ci_low:+.3f}, {taq.ci_high:+.3f}], p = {taq.p_value:.4f}. This one isn't corrected."
    )
    return "\n".join([comparison_rows(planned_comparisons(load), NAMES), "", note])


def count_replies(rows: list[dict[str, Any]]) -> tuple[int, int]:
    """(unusable, repaired). A repaired order left out, repeated or invented a number.

    Both configs always show 20 passages at a time, because BM25 finds at least 100.
    """
    orders = [r["parsed"]["order"] for r in rows if r["parsed"] is not None]
    repaired = sum(sorted(order) != list(range(1, 21)) for order in orders)
    return len(rows) - len(orders), repaired


def replies_block(load: Load, split: str) -> str:
    lines = ["| System | Calls | Unusable replies | Orders we had to repair |", "|---|---|---|---|"]
    for config_id in ("listwise_bm25", "listwise_rerank"):
        file = RUNS_DIR / load(config_id, split).manifest.run_id / "replies.jsonl"
        rows = [json.loads(line) for line in file.read_text().splitlines()]
        unusable, repaired = count_replies(rows)
        lines.append(f"| {NAMES[config_id]} | {len(rows)} | {unusable} | {repaired} |")
    return "\n".join(lines)


def default_block(load: Load) -> str:
    return rerank.default_block(load, LADDER, NAMES)
