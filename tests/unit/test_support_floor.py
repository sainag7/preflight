"""The check that Sai agreed to: stand-in answers stay at or above the floor (D-049, D-054)."""

from __future__ import annotations

from typing import Any

import pytest

from preflight.config import AnswerConfig, PipelineConfig
from preflight.eval.questions import EVALSETS, load_questions
from preflight.generate import answer
from preflight.generate.answerer import version
from scripts.failure_tables import SETS
from scripts.support_floor import (
    FLOOR,
    SEARCH,
    SEARCHED_WITH,
    load_batches,
    load_configs,
    problem,
)

CONFIG = load_configs()[0]
IDS = {name: [q.question_id for q in load_questions(EVALSETS / name)] for name in SETS}


def batch(name: str, *verdicts: str) -> dict[str, Any]:
    """Every sentence in the first question's answer. The rest are refusals, which have none."""
    rows = [{"question_id": q, "outcome": "no_match", "support": []} for q in IDS.get(name, ["q"])]
    rows[0] |= {"outcome": "answered", "support": list(verdicts)}
    return {
        "questions_from": name,
        "answer_version": version(CONFIG),
        "provenance": {"git_dirty": False},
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


def test_both_ways_of_answering_are_checked() -> None:
    assert [c.id for c in load_configs()] == ["answer_v1", "second_try_v1"]


def test_the_search_is_the_one_that_the_answers_used() -> None:
    """If this fails, answer the questions again with the new search, then change the constant."""
    assert PipelineConfig.from_yaml(SEARCH).config_hash == SEARCHED_WITH


@pytest.mark.parametrize("outcome", ["failed", "over_budget"])
def test_a_run_that_broke_off_does_not_count_as_good(outcome: str) -> None:
    saved = batches(100, 0)
    saved[1]["rows"][-1]["outcome"] = outcome
    assert "1 questions" in (problem(CONFIG, saved) or "")


def test_a_question_left_out_of_a_batch_fails() -> None:
    saved = batches(100, 0)
    saved[1]["rows"].pop()
    assert "answered in full" in (problem(CONFIG, saved) or "")


def test_uncommitted_code_does_not_count() -> None:
    saved = batches(100, 0)
    saved[0]["provenance"]["git_dirty"] = True
    assert "uncommitted" in (problem(CONFIG, saved) or "")


def test_other_questions_neither_hide_a_bad_result_nor_block() -> None:
    """Sai's choice: real questions are reported, and only the stand-ins are held to the floor."""
    many = batch("more.jsonl", *["supported"] * 600)
    assert "60 of 100" in (problem(CONFIG, [*batches(60, 40), many]) or "")
    bad = batch("more.jsonl", "unsupported")
    assert problem(CONFIG, [*batches(100, 0), bad]) is None


def test_other_questions_still_need_a_clean_and_finished_run() -> None:
    other = batch("more.jsonl", "supported")
    other["rows"][0]["outcome"] = "failed"
    assert "more.jsonl" in (problem(CONFIG, [*batches(100, 0), other]) or "")
    other = batch("more.jsonl", "supported")
    other["provenance"]["git_dirty"] = True
    assert "more.jsonl" in (problem(CONFIG, [*batches(100, 0), other]) or "")
