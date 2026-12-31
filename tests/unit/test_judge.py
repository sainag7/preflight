"""The judge's score must mean what EVAL.md says, and its test set can be used only once."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from preflight.eval.judge import PROMPTS, agreement, judge
from preflight.eval.stats import wilson
from preflight.manifest import RunStart
from preflight.trace.record import Trace
from preflight.trace.store import TraceStore
from scripts import phase6_tables, run_judge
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
    for bad in (reply(None, "refusal"), reply({"reason": "x"}), reply({"passes": "yes"})):
        assert judge(ScriptedLLM(**{MODEL: [bad]}), "v1", "q", ["A."]).passes is None


def test_a_failed_call_stops_the_run() -> None:
    """The test runs once. A timeout counted as a wrong verdict would stay in its score."""
    with pytest.raises(TimeoutError):
        judge(ScriptedLLM(**{MODEL: [TimeoutError()]}), "v1", "q", ["A."])


def test_each_version_sends_its_own_prompt() -> None:
    llm = ScriptedLLM(**{MODEL: [verdict(True)]})
    for version in PROMPTS:
        judge(llm, version, "q", ["A."])
    assert [call["system"] for call in llm.calls] == list(PROMPTS.values())


def test_the_judge_is_chosen_by_the_mean_and_the_earliest_wins_a_tie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def scored(*rates: tuple[float, float]) -> str:
        runs = [
            {
                "version": f"v{n}",
                "agreement": {"tpr": {"value": a}, "tnr": {"value": b}, "balanced": (a + b) / 2},
            }
            for n, (a, b) in enumerate(rates, start=1)
        ]
        monkeypatch.setattr(phase6_tables, "load_judge", lambda _: runs)
        return phase6_tables.chosen_judge()["version"]

    # The first catches every fail, by failing everything.
    assert scored((1.0, 0.0), (0.7, 0.8)) == "v2"
    assert scored((0.0, 1.0), (0.7, 0.8)) == "v2"
    assert scored((0.5, 0.75), (0.75, 0.5)) == "v1"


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


def answered(tmp_path: Path, text: str) -> Trace:
    return run(tmp_path, ScriptedLLM(writer=[written((text, [1]))], checker=[judged(True)]))


def save(file: Path, *rows: tuple[Trace, str]) -> Path:
    labels = [{"trace_id": t.trace_id, "question_id": "q", "verdict": v} for t, v in rows]
    file.write_text("".join(json.dumps(label) + "\n" for label in labels))
    return file


@pytest.fixture
def labeled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """One answer that Sai passed, one that Sai failed, and one refusal."""
    refused = run(tmp_path, ScriptedLLM(writer=[written(can_answer=False)]))
    rows = [(answered(tmp_path, "A."), "pass"), (answered(tmp_path, "B."), "fail")]
    file = save(tmp_path / "labels.jsonl", *rows, (refused, "fail"))
    assert len(list(TraceStore(tmp_path / "t.sqlite"))) == 3
    monkeypatch.setattr(run_judge, "LABELS", file)
    monkeypatch.setattr(run_judge, "TRACES", tmp_path / "t.sqlite")
    monkeypatch.setattr(run_judge, "DATA_DIR", tmp_path)
    monkeypatch.setattr(run_judge, "OUT_DIR", tmp_path / "judge")
    monkeypatch.setattr("preflight.llm.budget.DATA_DIR", tmp_path)
    monkeypatch.setattr(run_judge.RunStart, "capture", lambda: START)
    monkeypatch.setattr(run_judge, "chosen_judge", lambda: {"version": "v1"})
    monkeypatch.setenv("PREFLIGHT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", "5")
    return file


def _client(monkeypatch: pytest.MonkeyPatch, *replies: Any) -> ScriptedLLM:
    llm = ScriptedLLM(**{MODEL: replies})
    monkeypatch.setattr(run_judge.AnthropicClient, "from_env", lambda: llm)
    return llm


def test_a_price_comes_first(
    labeled: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_judge.main(["--version", "v1", "--split", "dev"]) == 0
    out = capsys.readouterr().out
    # The refusal isn't judged.
    assert "2 written answers with a label\n2 calls" in out
    assert "Nothing was sent" in out
    assert not (tmp_path / "judge").exists()


def test_a_run_is_saved_with_its_verdicts(
    labeled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _client(monkeypatch, verdict(True))
    args = ["--version", "v1", "--split", "dev", "--confirm-spend"]
    assert run_judge.main(args) == 0
    (file,) = (tmp_path / "judge").iterdir()
    out = json.loads(file.read_text())
    assert [(r["sai"], r["passes"]) for r in out["rows"]] == [("pass", True), ("fail", True)]
    assert (out["agreement"]["tpr"]["value"], out["agreement"]["tnr"]["value"]) == (0.0, 1.0)
    assert out["provenance"]["git_sha"] == START.git_sha


def test_the_saved_run_names_the_prompt_that_was_used(
    labeled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    llm = _client(monkeypatch, verdict(True))
    assert run_judge.main(["--version", "v2", "--split", "dev", "--confirm-spend"]) == 0
    (file,) = (tmp_path / "judge").iterdir()
    assert json.loads(file.read_text())["version"] == "v2"
    assert file.name.endswith("-v2-dev.json")
    assert {call["system"] for call in llm.calls} == {PROMPTS["v2"]}


def test_uncommitted_code_cannot_spend(labeled: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    llm = _client(monkeypatch, verdict(True))
    dirty = dataclasses.replace(START, git_dirty=True)
    monkeypatch.setattr(run_judge.RunStart, "capture", lambda: dirty)
    with pytest.raises(SystemExit):
        run_judge.main(["--version", "v1", "--split", "dev", "--confirm-spend"])
    assert llm.calls == []


def test_the_test_leaves_out_what_the_prompt_was_built_on_and_runs_once(
    labeled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    llm = _client(monkeypatch, verdict(True))
    # A saved reply gives the dev answer "A." a new trace, and Sai may label that one too.
    rows = [(answered(tmp_path, text), v) for text, v in (("A.", "fail"), ("C.", "pass"))]
    fresh = save(tmp_path / "fresh.jsonl", *rows)
    other = save(tmp_path / "other.jsonl", (answered(tmp_path, "D."), "fail"))
    test = ["--version", "v1", "--split", "test", "--confirm-spend", "--labels", str(fresh)]
    assert run_judge.main([*test, str(other)]) == 0
    assert "1 answers left out" in capsys.readouterr().out
    assert [json.loads(call["prompt"])["answer"] for call in llm.calls] == [["C."], ["D."]]
    (file,) = (tmp_path / "judge").iterdir()
    assert json.loads(file.read_text())["labels"] == "fresh.jsonl, other.jsonl"
    with pytest.raises(SystemExit):
        run_judge.main(test)
    assert "used already" in capsys.readouterr().err


def test_labels_that_cannot_be_a_test_are_refused(
    labeled: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    llm = _client(monkeypatch, verdict(True))
    copied = tmp_path / "renamed.jsonl"
    copied.write_text(labeled.read_text())
    new = answered(tmp_path, "C.")
    fresh = save(tmp_path / "fresh.jsonl", (new, "pass"))
    twice = save(tmp_path / "twice.jsonl", (new, "pass"), (answered(tmp_path, "C."), "fail"))
    unknown = save(tmp_path / "x.jsonl", (new.model_copy(update={"trace_id": "x"}), "pass"))
    for args, why in (
        (["v1", "--split", "test", "--labels", str(copied)], "no answers to judge"),
        (["v1", "--split", "test", "--labels", str(twice)], "there twice"),
        (["v1", "--split", "test", "--labels", str(unknown)], "are not in"),
        (["v2", "--split", "test", "--labels", str(fresh)], "only that prompt"),
        (["v1", "--split", "test"], "test needs --labels"),
        (["v1", "--split", "dev", "--labels", str(fresh)], "dev is always"),
    ):
        with pytest.raises(SystemExit):
            run_judge.main(["--version", *args, "--confirm-spend"])
        assert why in capsys.readouterr().err
    assert llm.calls == []
    assert not (tmp_path / "judge").exists()
