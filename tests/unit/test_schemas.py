from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from preflight.schemas import Answer, AnswerSentence, Candidate, RunManifest

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def manifest(**changes: Any) -> RunManifest:
    base: dict[str, Any] = {
        "run_id": "r1",
        "git_sha": "abc",
        "git_dirty": False,
        "command": "run",
        "config": {},
        "config_hash": "h",
        "dataset": {
            "name": "stella",
            "revision": "e6d07c0",
            "n_passages": 1,
            "is_full_corpus": True,
        },
        "split": "full",
        "tuned_on": "none",
        "hardware": "test",
        "started_at": NOW,
        "finished_at": NOW,
    }
    return RunManifest.model_validate(base | changes)


def test_tuning_on_test_cannot_be_recorded():
    with pytest.raises(ValidationError):
        manifest(tuned_on="test")


def test_split_runs_need_the_split_hash():
    with pytest.raises(ValidationError, match="split file's hash"):
        manifest(split="test")
    assert manifest(split="test", split_hash="s").is_reportable


@pytest.mark.parametrize(
    "changes",
    [
        {"git_dirty": True},
        {"split": "dev", "split_hash": "s"},
        {
            "dataset": {
                "name": "stella_dev_corpus",
                "revision": "e6d07c0",
                "n_passages": 1,
                "is_full_corpus": False,
            }
        },
    ],
    ids=["dirty-git", "dev-split", "small-corpus"],
)
def test_runs_that_cannot_back_a_headline(changes: dict[str, Any]):
    assert manifest().is_reportable
    assert not manifest(**changes).is_reportable


def test_manifest_rejects_bad_times():
    with pytest.raises(ValidationError, match="before started_at"):
        manifest(finished_at=NOW - timedelta(seconds=1))
    with pytest.raises(ValidationError):
        manifest(started_at=datetime(2026, 1, 1))


def test_supported_sentence_needs_a_citation():
    with pytest.raises(ValidationError, match="no citations"):
        AnswerSentence(text="x", citations=[], support="supported")


def test_answers_and_abstentions_are_exclusive():
    cited = AnswerSentence(text="x", citations=["p1"])
    Answer(sentences=[cited], abstained=False, trace_id="t")
    Answer(sentences=[], abstained=True, abstain_reason="no source", trace_id="t")
    with pytest.raises(ValidationError):
        Answer(sentences=[cited], abstained=True, abstain_reason="no source", trace_id="t")
    with pytest.raises(ValidationError):
        Answer(sentences=[], abstained=True, trace_id="t")
    with pytest.raises(ValidationError):
        Answer(sentences=[], abstained=False, trace_id="t")


def test_contracts_are_frozen_and_strict():
    c = Candidate(passage_id="p", score=1.0)
    with pytest.raises(ValidationError):
        c.score = 2.0  # pyright: ignore[reportAttributeAccessIssue]
    with pytest.raises(ValidationError):
        Candidate.model_validate({"passage_id": "p", "score": 1.0, "scoer": 2.0})
