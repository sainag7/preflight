"""What happened to the questions that CAT-45 members wrote. Nobody marked which we should cover."""

from __future__ import annotations

from typing import Any

from preflight.eval.stats import wilson
from preflight.paths import REPO_ROOT
from scripts.answer_tables import OUTCOMES, load_answers
from scripts.failure_tables import read_labels
from scripts.label_tables import share
from scripts.phase6_tables import AFTER, BEFORE, chosen_judge, load_judge, rate
from scripts.support_floor import FLOOR

CAT45 = "cat45_questions_v1.txt"
CAT45_LABELS = REPO_ROOT / "labels" / "human" / "cat45-2027-01-02.jsonl"


def cat45_block() -> str:
    """One search against two, on the same questions. All of them, also the refused ones."""
    batches = [load_answers(CAT45, config_id) for config_id in (BEFORE, AFTER)]
    n = len(batches[0]["rows"])
    lines = [f"| Of {n} questions | One search | With a second search |", "|---|---|---|"]
    for outcome, name in OUTCOMES.items():
        counts = [sum(r["outcome"] == outcome for r in b["rows"]) for b in batches]
        if any(counts):
            lines.append(f"| {name} | {counts[0]} | {counts[1]} |")
    shares = []
    for batch in batches:
        verdicts = [v for row in batch["rows"] for v in row["support"]]
        right = verdicts.count("supported")
        low, high = wilson(right, len(verdicts))
        share = f"{right} of {len(verdicts)}, {right / len(verdicts):.1%}"
        shares.append(f"{share} [{low:.0%}, {high:.0%}]")
    lines.append(f"| Sentences the checking model called supported | {' | '.join(shares)} |")
    cost = sum(batch["charged_usd"] for batch in batches)
    shas = " and ".join(f"`{b['provenance']['git_sha'][:7]}`" for b in batches)
    return "\n".join(
        [
            *lines,
            "",
            f"The floor for the stand-ins is {FLOOR:.0%} (D-049). "
            f"Both runs cost ${cost:.2f} together, commits {shas}.",
        ]
    )


def verdicts() -> dict[str, bool]:
    """Whether Sai passed each final result, by question."""
    return {x["question_id"]: x["verdict"] == "pass" for x in read_labels(CAT45_LABELS)}


def cat45_passes_block() -> str:
    """Answers that both runs share were labeled once. A first refusal that later became an answer
    has no label of its own, so only answers are compared, not refusals.
    """
    sai = verdicts()
    found = [load_answers(CAT45, config_id)["rows"] for config_id in (BEFORE, AFTER)]
    answered = [[r for r in rows if r["outcome"] == "answered"] for rows in found]
    helped = [[r for r in rows if sai[r["question_id"]]] for rows in answered]
    lines = ["| | One search | With a second search |", "|---|---|---|"]
    of_all = [share(len(h), len(rows)) for h, rows in zip(helped, found, strict=True)]
    of_written = [share(len(h), len(rows)) for h, rows in zip(helped, answered, strict=True)]
    lines.append(f"| Questions with an answer that Sai passed | {' | '.join(of_all)} |")
    lines.append(f"| Of the written answers alone | {' | '.join(of_written)} |")
    refused = [r for r in found[1] if r["outcome"] != "answered"]
    kept = sum(sai[r["question_id"]] for r in refused)
    passed, failed = (
        [r for r in answered[1] if sai[r["question_id"]] is verdict] for verdict in (True, False)
    )
    return "\n".join(
        [
            *lines,
            "",
            f"Sai passed {kept} of the {len(refused)} results without an answer. "
            f"With the second search, {_flagged(passed)} of the {len(passed)} answers that Sai "
            f"passed have a sentence that wasn't called supported, and {_flagged(failed)} of the "
            f"{len(failed)} that Sai failed.",
        ]
    )


def _flagged(rows: list[dict[str, Any]]) -> int:
    return sum(any(v != "supported" for v in r["support"]) for r in rows)


def judge_test_block() -> str:
    """The one test, next to the same prompt's score on the answers it was built on."""
    (test,) = load_judge("test")
    chosen = chosen_judge()
    lines = ["| Answers | TPR: Sai's fails it caught | TNR: Sai's passes it kept | Mean |"]
    lines.append("|---|---|---|---|")
    for name, run in (("Built on (dev)", chosen), ("**New (test)**", test)):
        a = run["agreement"]
        lines.append(f"| {name} | {rate(a['tpr'])} | {rate(a['tnr'])} | {a['balanced']:.3f} |")
    rows = test["rows"]
    ours = [r for r in rows if r["question_id"].startswith("cat45")]
    failed = sum(r["passes"] is False for r in rows)
    return "\n".join(
        [
            *lines,
            "",
            f"It failed {failed} of the {len(rows)} new answers, and "
            f"{sum(r['passes'] is False for r in ours)} of the {len(ours)} to CAT-45's questions. "
            f"A judge that fails everything has a mean of 0.5. Prompt {test['version']}, "
            f"commit `{test['provenance']['git_sha'][:7]}`.",
        ]
    )
