"""What happened to the questions that CAT-45 members wrote. Nobody marked which we should cover."""

from __future__ import annotations

from preflight.eval.stats import wilson
from preflight.paths import REPO_ROOT
from scripts.answer_tables import OUTCOMES, load_answers
from scripts.phase6_tables import AFTER, BEFORE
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
            f"The floor is {FLOOR:.0%} (D-049). Both runs cost ${cost:.2f} together, "
            f"commits {shas}.",
        ]
    )
