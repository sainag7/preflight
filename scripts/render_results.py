"""Fill the generated blocks in docs/RESULTS.md from results/. Never edit those by hand.

uv run python -m scripts.render_results
"""

from __future__ import annotations

import json

from preflight.eval import report
from preflight.eval.harness import Metrics, MetricSummary
from preflight.eval.report import Run
from preflight.paths import REPO_ROOT, RUNS_DIR
from preflight.schemas import RunManifest
from scripts import hybrid_tables as hybrid
from scripts import llm_tables as llm
from scripts import rerank_tables as rerank
from scripts.answer_tables import abstain_block, answers_block, groups_block
from scripts.cat45_tables import cat45_block, cat45_passes_block, judge_test_block
from scripts.diagnose.bm25_gap import INTENTS
from scripts.failure_tables import failures_block, support_block
from scripts.label_tables import passes_block, rounds_block
from scripts.phase6_tables import judge_block, refusals_block, second_try_block

DOC = REPO_ROOT / "docs" / "RESULTS.md"
GAP = REPO_ROOT / "results" / "diagnostics" / "bm25_gap.json"
CHECK = REPO_ROOT / "results" / "diagnostics" / "bm25_cross_check.json"
METRICS = ("ndcg_at_10", "recall_at_100", "mrr_at_10")


def load_run(config_id: str, split: str) -> tuple[RunManifest, Metrics]:
    run = saved_run(config_id, split)
    return run.manifest, run.metrics


def saved_run(config_id: str, split: str) -> Run:
    return report.load_run(RUNS_DIR, config_id, split)


def _cell(s: MetricSummary) -> str:
    if s.ci_low is None or s.ci_high is None:
        return f"{s.value:.3f}"
    return f"{s.value:.3f} [{s.ci_low:.3f}, {s.ci_high:.3f}]"


def scores_block(config_id: str, split: str) -> str:
    manifest, metrics = load_run(config_id, split)
    lines = ["| Queries | n | nDCG@10 | Recall@100 | MRR@10 |", "|---|---|---|---|---|"]
    slices = [("**All**", None, None), ("TCQ", "TCQ", None), ("TAQ", "TAQ", None)]
    slices += [(name, None, name) for name in INTENTS.values()]
    for label, qtype, intent in slices:
        found = [metrics.get(m, qtype, intent) for m in METRICS]  # pyright: ignore[reportArgumentType]
        lines.append(f"| {label} | {found[0].n_queries} | {' | '.join(map(_cell, found))} |")
    note = f"Run `{manifest.run_id}`, commit `{manifest.git_sha[:7]}`."
    if manifest.caveat:
        note += f" **Caveat:** {manifest.caveat}."
    return "\n".join([*lines, "", note])


def headline(config_id: str, split: str) -> str:
    """One sentence for a run that is worth disclosing but not a table."""
    manifest, metrics = load_run(config_id, split)
    return f"nDCG@10 {_cell(metrics.get('ndcg_at_10'))}, run `{manifest.run_id}`."


def check_block() -> str:
    check = json.loads(CHECK.read_text())
    _, metrics = load_run("bm25_default", "full")
    lines = ["| Path | nDCG@10 | Recall@100 |", "|---|---|---|"]
    ours = [metrics.get("ndcg_at_10").value, metrics.get("recall_at_100").value]
    lines.append(f"| Our code | {ours[0]:.4f} | {ours[1]:.4f} |")
    lines.append(f"| Separate path | {check['ndcg_at_10']:.4f} | {check['recall_at_100']:.4f} |")
    return "\n".join(lines)


def gap_block() -> str:
    gap = json.loads(GAP.read_text())
    head = ["Setup", "k1 / b", "Overall", "TCQ", "TAQ", "Mean cell gap", "Largest"]
    lines = [f"| {' | '.join(head)} |", "|---" * len(head) + "|"]
    p = gap["published"]
    published = [p["overall"], p["TCQ"]["Avg"], p["TAQ"]["Avg"]]
    lines.append(
        f"| **Published** | not stated | {' | '.join(f'{v:.3f}' for v in published)} | | |"
    )
    for r in gap["rows"]:
        n, v = r["ndcg_at_10"], r["vs_published"]
        values = [n["overall"], n["TCQ"]["Avg"], n["TAQ"]["Avg"]]
        values += [v["mean_abs_cell_diff"], v["max_abs_cell_diff"]]
        lines.append(
            f"| {r['engine']}: {r['variant']} | {r['k1']} / {r['b']} "
            f"| {' | '.join(f'{x:.3f}' for x in values)} |"
        )
    return "\n".join(lines)


def cells_block() -> str:
    """The published cells next to our baseline and the closest setup."""
    gap = json.loads(GAP.read_text())
    closest = min(gap["rows"], key=lambda r: r["vs_published"]["mean_abs_cell_diff"])
    ours = gap["rows"][0]
    lines = [
        "| Cell | Published | Closest setup | Difference | Our baseline |",
        "|---|---|---|---|---|",
    ]
    for t in ("TCQ", "TAQ"):
        for short, name in INTENTS.items():
            a, b, c = (
                x[t][short] for x in (gap["published"], closest["ndcg_at_10"], ours["ndcg_at_10"])
            )
            lines.append(f"| {t}, {name} | {a:.3f} | {b:.3f} | {b - a:+.3f} | {c:.3f} |")
    return "\n".join([*lines, "", f"Closest setup: {closest['engine']}, {closest['variant']}."])


BLOCKS = {
    "bm25-full": lambda: scores_block("bm25_default", "full"),
    "bm25-test": lambda: scores_block("bm25_default", "test"),
    "bm25-check": check_block,
    "bm25-gap": gap_block,
    "bm25-cells": cells_block,
    "dense-setup": lambda: hybrid.setup_block(saved_run),
    "fusion-tuning": lambda: hybrid.tuning_block(hybrid.load_tuning()),
    "ladder-test": lambda: hybrid.ladder_block(saved_run, "test"),
    "ladder-dev": lambda: hybrid.ladder_block(saved_run, "dev"),
    "hybrid-full": lambda: scores_block("hybrid_normalized_avg", "full"),
    "comparisons": lambda: hybrid.comparisons_block(saved_run, hybrid.load_tuning()),
    "rerank-tuning": lambda: rerank.tuning_block(rerank.load_tuning()),
    "rerank-default": lambda: rerank.default_block(saved_run),
    "rerank-test": lambda: rerank.ladder_block(saved_run, "test"),
    "rerank-comparisons": lambda: rerank.comparisons_block(saved_run),
    "rerank-latency": lambda: rerank.latency_block(saved_run),
    "rerank-dev": lambda: rerank.ladder_block(saved_run, "dev"),
    "rerank-full": lambda: scores_block("rerank_bm25", "full"),
    "rerank-hybrid-full": lambda: headline("rerank_hybrid", "full"),
    "llm-rewrite-tuning": llm.tuning_block,
    "llm-dev": lambda: llm.scores_block(saved_run, "dev"),
    "llm-dev-comparisons": lambda: llm.dev_comparisons_block(saved_run),
    "llm-replies": lambda: llm.replies_block(saved_run, "dev"),
    "llm-test": lambda: llm.scores_block(saved_run, "test"),
    "llm-comparisons": lambda: llm.comparisons_block(saved_run),
    "llm-replies-test": lambda: llm.replies_block(saved_run, "test"),
    "llm-default": lambda: llm.default_block(saved_run),
    "abstain": abstain_block,
    "answers-standins": lambda: answers_block("standin_questions_v1.jsonl"),
    "answers-standins-2": lambda: answers_block("standin_questions_v2.jsonl"),
    "failures": failures_block,
    "failures-support": support_block,
    "refusals": refusals_block,
    "second-try": second_try_block,
    "second-try-passes": passes_block,
    "label-rounds": rounds_block,
    "judge-dev": judge_block,
    "cat45": cat45_block,
    "cat45-passes": cat45_passes_block,
    "judge-test": judge_test_block,
    "answers-standins-2-groups": lambda: groups_block("standin_questions_v2.jsonl"),
}


def render(text: str) -> str:
    for name, build in BLOCKS.items():
        start, end = f"<!-- generated:{name} -->", f"<!-- /generated:{name} -->"
        head, found_start, rest = text.partition(start)
        _, found_end, tail = rest.partition(end)
        if not (found_start and found_end):
            raise ValueError(f"RESULTS.md has no '{name}' block")
        text = f"{head}{start}\n{build()}\n{end}{tail}"
    return text


if __name__ == "__main__":
    DOC.write_text(render(DOC.read_text()))
