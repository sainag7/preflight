from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from preflight.schemas import (
    STELLA_PASSAGES,
    STELLA_REVISION,
    STELLA_TEXT_SHA256,
    Answer,
    AnswerSentence,
    Candidate,
    IndexMeta,
    RunManifest,
    config_digest,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)


CONFIG = {"id": "x", "corpus": "stella"}
DATASET = {
    "name": "stella",
    "revision": STELLA_REVISION,
    "n_passages": STELLA_PASSAGES,
    "is_full_corpus": True,
}
INDEX: dict[str, Any] = {
    "dataset": DATASET,
    "impl": "x",
    "impl_version": "1",
    "hardware": "test",
    "built_at": NOW,
    "build_seconds": 1,
    "size_bytes": 1,
    "git_sha": "a" * 40,
    "git_dirty": False,
    "text_sha256": STELLA_TEXT_SHA256,
}


def manifest(**changes: Any) -> RunManifest:
    base: dict[str, Any] = {
        "run_id": "r1",
        "git_sha": "a" * 40,
        "git_dirty": False,
        "command": "run",
        "config": CONFIG,
        "dataset": DATASET,
        "indexes": {"bm25": INDEX},
        "split": "full",
        "tuned_on": "none",
        "hardware": "test",
        "started_at": NOW,
        "finished_at": NOW,
    }
    data = base | changes
    data.setdefault("config_hash", config_digest(data["config"]))
    return RunManifest.model_validate(data)


def test_tuning_on_test_cannot_be_recorded():
    with pytest.raises(ValidationError):
        manifest(tuned_on="test")


def test_split_and_tuned_runs_need_the_split_hash():
    for changes in ({"split": "test"}, {"split": "dev"}, {"tuned_on": "dev"}):
        with pytest.raises(ValidationError, match="split file's hash"):
            manifest(**changes)
    assert manifest(split="test", split_hash="s").is_reportable


def test_tuned_full_runs_carry_a_caveat():
    assert manifest().caveat is None
    assert manifest(split="test", tuned_on="dev", split_hash="s").caveat is None
    assert "tuned" in (manifest(tuned_on="dev", split_hash="s").caveat or "")


SMALL = DATASET | {"name": "stella_dev_corpus", "n_passages": 200_500, "is_full_corpus": False}
FIXTURE = {"name": "fixture", "revision": "fixture-v1", "n_passages": 6, "is_full_corpus": False}


@pytest.mark.parametrize(
    "changes",
    [
        {"git_dirty": True},
        {"split": "dev", "split_hash": "s"},
        {"config": CONFIG | {"corpus": "stella_dev_corpus"}, "dataset": SMALL, "indexes": {}},
    ],
    ids=["dirty-git", "dev-split", "small-corpus"],
)
def test_runs_that_cannot_back_a_headline(changes: dict[str, Any]):
    assert manifest().is_reportable
    assert not manifest(**changes).is_reportable


@pytest.mark.parametrize(
    "changes",
    [
        {"config": CONFIG | {"corpus": "stella_dev_corpus"}},
        {"config": CONFIG | {"corpus": "fixture"}},
        {"config": CONFIG | {"corpus": "fixture"}, "split": "fixture"},
        {"dataset": SMALL},
        {"dataset": SMALL | {"is_full_corpus": True}},
        {"dataset": DATASET | {"n_passages": 200_500}},
        {"dataset": DATASET | {"revision": "e6d07c0"}},
        {"dataset": DATASET | {"revision": "fixture-v1", "is_full_corpus": False}},
        {"config": CONFIG | {"corpus": "fixture"}, "dataset": FIXTURE},
        {"dataset": DATASET | {"n_passages": 0}},
        {"dataset": DATASET | {"revision": "unknown"}},
        {"config_hash": "zzz"},
        {"git_sha": ""},
        {"run_id": "a/b"},
        {"started_at": datetime(2026, 1, 1)},
        {"finished_at": NOW - timedelta(seconds=1)},
    ],
    ids=[
        "dev-corpus-as-full",
        "fixture-on-full-split",
        "fixture-as-full-corpus",
        "config-and-dataset-disagree",
        "dev-dataset-as-full",
        "partial-stella-as-full",
        "other-revision-as-full",
        "fixture-revision-on-stella",
        "fixture-dataset-on-full-split",
        "empty-corpus",
        "unknown-revision",
        "wrong-hash",
        "no-commit",
        "path-in-run-id",
        "naive-time",
        "ends-before-start",
    ],
)
def test_mislabeled_manifests_are_rejected(changes: dict[str, Any]):
    with pytest.raises(ValidationError):
        manifest(**changes)


@pytest.mark.parametrize("score", [float("nan"), float("inf")])
def test_scores_must_be_finite(score: float):
    with pytest.raises(ValidationError):
        Candidate(passage_id="p", score=score)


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


def test_an_index_of_altered_text_cannot_claim_to_be_stella():
    """The review built one with the queries inside the passages; it scored 1.0."""
    with pytest.raises(ValidationError, match="not the pinned STELLA corpus"):
        IndexMeta.model_validate(INDEX | {"text_sha256": "0" * 64})


def test_an_index_from_uncommitted_code_cannot_back_a_headline():
    assert not manifest(indexes={"bm25": INDEX | {"git_dirty": True}}).is_reportable
    assert not manifest(indexes={}).is_reportable


def test_an_index_of_another_corpus_is_rejected():
    other = INDEX | {"dataset": SMALL}
    with pytest.raises(ValidationError, match="another dataset"):
        manifest(indexes={"bm25": other})
