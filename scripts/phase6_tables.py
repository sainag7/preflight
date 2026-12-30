"""The tables for Phase 6: why questions were refused, and later what the fix changed."""

from __future__ import annotations

import json
from typing import Any

from preflight.paths import REPO_ROOT

REFUSALS = REPO_ROOT / "results" / "diagnostics" / "refusals.json"


def refusals_block() -> str:
    """The best score for each refused question, as asked and in NASA's words."""
    found: dict[str, Any] = json.loads(REFUSALS.read_text(encoding="utf-8"))
    rows, cut = found["rows"], found["threshold"]
    low = [r for r in rows if r["confidence"] < cut]
    lines = ["| Refused questions on our subjects | Questions |", "|---|---|"]
    lines += [
        f"| All | {len(rows)} |",
        f"| Best source scores higher in NASA's words | {sum(map(_higher, rows))} |",
        f"| Scored below the cut-off as asked | {len(low)} |",
        "| Of those, at or above it in NASA's words "
        f"| {sum(r['reworded_confidence'] >= cut for r in low)} |",
    ]
    sha = found["provenance"]["git_sha"][:7]
    return "\n".join([*lines, "", f"Cut-off {cut}, commit `{sha}`."])


def _higher(row: dict[str, Any]) -> bool:
    return row["reworded_confidence"] > row["confidence"]
