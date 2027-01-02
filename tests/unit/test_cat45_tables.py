"""The tables count the right things. RESULTS.md matching them wouldn't show that they're wrong."""

from __future__ import annotations

import re
from typing import Any

import pytest

from scripts import cat45_tables as tables
from scripts.render_results import BLOCKS, DOC


def row(n: int, outcome: str, *support: str) -> dict[str, Any]:
    return {"question_id": f"q{n}", "outcome": outcome, "support": list(support)}


YES, NO = "supported", "unsupported"
ONE = [row(1, "answered", YES, NO), *[row(n, "no_match") for n in (2, 3, 4, 5)]]
TWO = [
    row(1, "answered", YES, NO),
    row(2, "answered", YES),
    row(3, "answered", NO, NO),
    row(4, "no_match"),
    row(5, "not_covered"),
]
SAI = {"q1": True, "q2": True, "q3": False, "q4": True, "q5": False}


@pytest.fixture(autouse=True)
def _batches(monkeypatch: pytest.MonkeyPatch) -> None:
    def load(_: str, config_id: str) -> dict[str, Any]:
        rows, cost = (ONE, 0.10) if config_id == tables.BEFORE else (TWO, 0.25)
        return {"rows": rows, "charged_usd": cost, "provenance": {"git_sha": config_id * 7}}

    monkeypatch.setattr(tables, "load_answers", load)
    monkeypatch.setattr(tables, "verdicts", lambda: SAI)


def cells(block: str, label: str) -> list[str]:
    (line,) = [x for x in block.splitlines() if x.startswith(f"| {label} |")]
    return [c.strip() for c in line.strip("|").split("|")][1:]


def test_outcomes_and_support_are_counted_per_run() -> None:
    block = tables.cat45_block()
    assert cells(block, "Answered") == ["1", "3"]
    assert cells(block, "No source found, so no model was asked") == ["4", "1"]
    support = cells(block, "Sentences the checking model called supported")
    assert [s.split(" [")[0] for s in support] == ["1 of 2, 50.0%", "2 of 5, 40.0%"]
    assert "cost $0.35 together" in block


def test_sais_verdicts_are_counted_by_kind_of_result() -> None:
    block = tables.cat45_passes_block()
    of_all = cells(block, "Questions with an answer that Sai passed")
    assert [s.split(",")[0] for s in of_all] == ["1 of 5", "2 of 5"]
    of_written = cells(block, "Of the written answers alone")
    assert [s.split(",")[0] for s in of_written] == ["1 of 1", "2 of 3"]
    assert "Sai passed 1 of the 2 results without an answer." in block
    assert "1 of the 2 answers that Sai passed have" in block
    assert "1 of the 1 that Sai failed" in block


def test_every_table_in_the_results_is_kept_up_to_date() -> None:
    """A table without a builder would go stale, and no other test would notice."""
    assert set(re.findall(r"<!-- generated:([\w-]+) -->", DOC.read_text())) == set(BLOCKS)
