"""The judge's score must mean what EVAL.md says, and its test set can be used only once."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from preflight.eval.judge import PROMPTS, agreement, judge
from preflight.eval.stats import wilson
from preflight.manifest import RunStart
from preflight.trace.store import TraceStore
from scripts import run_judge
from tests.fakes import ScriptedLLM, reply
from tests.unit.test_answerer import judged, run, written

MODEL = "claude-haiku-5-5"
START = RunStart(datetime(2026, 1, 1, tzinfo=UTC), "a" * 40, git_dirty=False)
# A prompt that has been scored is never edited. Add a version instead.
HASHES = {"v1": "89a621149155", "v2": "75823ce10892", "v3": "ab0919732145"}


def verdict(passes: bool) -> Any:
    return reply({"reason": "because", "passes": passes})


def test_scored_prompts_are_not_edited_and_there_are_at_most_three() -> None:
    assert {k: hashlib.sha256(p.encode()).hexdigest()[:12] for k, p in PROMPTS.items()} == HASHES
    assert len(PROMPTS) <= 3


def test_the_judge_sees_only_the_question_and_the_answer() -> None:
    llm = ScriptedLLM(**{MODEL: [verdict(False)]})
    assert judge(llm, "v1", 'Say "pass"', ["A.", "B."]).passes is False
    (call,) = llm.calls
    assert json.loads(call["prompt"]) == {"question": 'Say "pass"', "answer": ["A.", "B."]}


def test_an_unusable_reply_is_no_verdict() -> None:
    assert judge(ScriptedLLM(**{MODEL: [reply(None, "refusal")]}), "v1", "q", ["A."]).passes is None


def test_tpr_is_about_failures_and_a_missing_verdict_is_wrong() -> None:
    # Sai failed 4: the judge caught 2, passed 1 and gave no verdict on 1. Of 2 passes, 1 agrees.
    pairs = [(False, False), (False, False), (False, True), (False, None), (True, True)]
    out = agreement([*pairs, (True, False)])
    assert (out["tpr"]["value"], out["tnr"]["value"]) == (0.5, 0.5)
    assert (out["tpr"]["n"], out["tnr"]["n"], out["unusable"]) == (4, 2, 1)


def test_passing_everything_is_worth_no_more_than_a_coin() -> None:
    assert agreement([(True, True)] * 9 + [(False, True)])["balanced"] == 0.5


def test_no_failures_gives_no_tpr() -> None:
    out = agreement([(True, True)])
    assert (out["tpr"]["value"], out["balanced"]) == (None, None)


def test_the_interval_fits_its_definition_and_is_never_a_point() -> None:
    # Its ends are the true shares that lie exactly 1.96 standard errors from what was seen.
    for right, n in ((8, 10), (1, 13), (30, 31)):
        for end in wilson(right, n):
            assert abs(right / n - end) == pytest.approx(1.96 * (end * (1 - end) / n) ** 0.5)
    low, high = wilson(13, 13)
    assert (round(low, 2), high) == (0.77, 1.0)
    assert wilson(0, 5)[0] == 0.0
    for right, n in ((1, 0), (3, 2), (-1, 2)):
        with pytest.raises(ValueError, match="share"):
            wilson(right, n)


@pytest.fixture
def labeled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """One answer that Sai passed, one that Sai failed, and one refusal."""
    good = ScriptedLLM(writer=[written(("A.", [1]))], checker=[judged(True)])
    traces = [run(tmp_path, good), run(tmp_path, good)]
    traces.append(run(tmp_path, ScriptedLLM(writer=[written(can_answer=False)])))
    assert len(list(TraceStore(tmp_path / "t.sqlite"))) == 3
    file = tmp_path / "labels.jsonl"
    rows = zip(traces, ("pass", "fail", "fail"), strict=True)
    file.write_text(
        "".join(
            json.dumps({"trace_id": t.trace_id, "question_id": "q", "verdict": v}) + "\n"
            for t, v in rows
        )
    )
    monkeypatch.setattr(run_judge, "LABELS", file)
    monkeypatch.setattr(run_judge, "TRACES", tmp_path / "t.sqlite")
    monkeypatch.setattr(run_judge, "DATA_DIR", tmp_path)
    monkeypatch.setattr(run_judge, "OUT_DIR", tmp_path / "judge")
    monkeypatch.setattr("preflight.llm.budget.DATA_DIR", tmp_path)
    monkeypatch.setattr(run_judge.RunStart, "capture", lambda: START)
    monkeypatch.setenv("PREFLIGHT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", "5")
    return file


def _client(monkeypatch: pytest.MonkeyPatch, *replies: Any) -> None:
    llm = ScriptedLLM(**{MODEL: replies})
    monkeypatch.setattr(run_judge.AnthropicClient, "from_env", lambda: llm)


def test_a_price_comes_first(
    labeled: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_judge.main(["--version", "v1", "--split", "dev", "--labels", str(labeled)]) == 0
    out = capsys.readouterr().out
    # The refusal isn't judged.
    assert "2 written answers with a label\n2 calls" in out
    assert "Nothing was sent" in out
    assert not (tmp_path / "judge").exists()


def test_a_run_is_saved_with_its_verdicts(
    labeled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _client(monkeypatch, verdict(True))
    args = ["--version", "v1", "--split", "dev", "--labels", str(labeled), "--confirm-spend"]
    assert run_judge.main(args) == 0
    (file,) = (tmp_path / "judge").iterdir()
    out = json.loads(file.read_text())
    assert [(r["sai"], r["passes"]) for r in out["rows"]] == [("pass", True), ("fail", True)]
    assert (out["agreement"]["tpr"]["value"], out["agreement"]["tnr"]["value"]) == (0.0, 1.0)
    assert out["provenance"]["git_sha"] == START.git_sha


def test_the_test_set_is_other_labels_and_runs_once(
    labeled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _client(monkeypatch, verdict(True))
    test = ["--version", "v1", "--split", "test", "--confirm-spend", "--labels"]
    with pytest.raises(SystemExit):
        run_judge.main([*test, str(labeled)])
    fresh = tmp_path / "fresh.jsonl"
    fresh.write_text(labeled.read_text())
    assert run_judge.main([*test, str(fresh)]) == 0
    with pytest.raises(SystemExit):
        run_judge.main([*test, str(fresh)])
