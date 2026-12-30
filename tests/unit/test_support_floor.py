"""The check that Sai agreed to: saved answers stay at or above the floor (D-049)."""

from __future__ import annotations

from typing import Any

import pytest

from preflight.config import AnswerConfig
from preflight.generate import answer
from preflight.generate.answerer import version
from scripts.failure_tables import SETS
from scripts.support_floor import FLOOR, load_batches, load_configs, problem

CONFIG = load_configs()[0]


def batch(name: str, *verdicts: str, made_with: str | None = None) -> dict[str, Any]:
    # One answer and one refusal, which has no sentences and so doesn't count.
    rows = [{"support": list(verdicts)}, {"support": []}]
    return {
        "questions_from": name,
        "answer_version": made_with or version(CONFIG),
        "rows": rows,
    }


def batches(supported: int, other: int, verdict: str = "unsupported") -> list[dict[str, Any]]:
    return [batch(SETS[0], *["supported"] * supported), batch(SETS[1], *[verdict] * other)]


def test_the_floor_is_the_one_sai_agreed_to() -> None:
    assert FLOOR == 0.85


@pytest.mark.parametrize("config", load_configs(), ids=lambda c: c.id)
def test_the_committed_answers_are_at_or_above_the_floor(config: AnswerConfig) -> None:
    """If this fails, find out why the answers got worse. Only Sai can lower the floor."""
    assert problem(config, load_batches()) is None


def test_exactly_the_floor_passes_and_just_under_it_fails() -> None:
    assert problem(CONFIG, batches(170, 30)) is None
    # 84.9% would round to 85%.
    assert "849 of 1000" in (problem(CONFIG, batches(849, 151)) or "")


def test_a_sentence_whose_check_failed_counts_against_us() -> None:
    assert "80 of 100" in (problem(CONFIG, batches(80, 20, "unverified")) or "")


def test_only_the_latest_batch_for_a_file_counts() -> None:
    good, bad = batches(100, 0), batches(0, 100)
    assert problem(CONFIG, [*bad, *good]) is None
    assert problem(CONFIG, [*good, *bad]) is not None


def test_answers_from_older_settings_do_not_count(monkeypatch: pytest.MonkeyPatch) -> None:
    saved = batches(100, 0)
    assert problem(CONFIG, saved) is None
    monkeypatch.setattr(answer, "SYSTEM", answer.SYSTEM + " Be brief.")
    assert "no saved answers from the current settings" in (problem(CONFIG, saved) or "")


def test_leaving_out_questions_or_answering_none_fails() -> None:
    assert SETS[1] in (problem(CONFIG, batches(100, 0)[:1]) or "")
    assert "0 of 0" in (problem(CONFIG, batches(0, 0)) or "")
