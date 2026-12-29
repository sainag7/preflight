"""The table for the rule that decides when to say "no source found"."""

from __future__ import annotations

import json
from typing import Any

from scripts.tune_abstain import OUT

ROWS = (
    ("STELLA dev, used to set the threshold", "answerable_dev"),
    ("STELLA test, measured once", "answerable_test"),
)
STANDINS = (
    ("Stand-ins on our subjects", "covered"),
    ("Stand-ins on other subjects", "outside"),
)


def abstain_block() -> str:
    found: dict[str, Any] = json.loads(OUT.read_text())
    lines = ["| Questions | n | Refused | Share |", "|---|---|---|---|"]
    lines += [_row(label, found[key]) for label, key in ROWS]
    lines += [_row(label, found["standins"][key]) for label, key in STANDINS]
    sha = found["provenance"]["git_sha"][:7]
    return "\n".join([*lines, "", f"Threshold {found['threshold']}, commit `{sha}`."])


def _row(label: str, counts: dict[str, Any]) -> str:
    return f"| {label} | {counts['questions']} | {counts['refused']} | {counts['share']:.1%} |"
