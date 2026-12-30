from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from preflight.llm.estimate import DryRun
from preflight.llm.record import RecordedClient, load_replies
from preflight.schemas import LLMResponse
from scripts import llm_replies
from tests.fakes import ScriptedLLM, reply

HAIKU = "claude-haiku-5-5"


def _ask(client: RecordedClient, prompt: str = "a", **rest: Any) -> LLMResponse:
    return client.complete(model=HAIKU, prompt=prompt, max_tokens=10, **rest)


def _never() -> ScriptedLLM:
    raise AssertionError("a replay must not need a client")


def test_a_run_can_be_repeated_without_a_client(tmp_path: Path):
    # A cut-off reply is part of the run too, though the client's own cache drops it.
    llm = ScriptedLLM(**{HAIKU: [reply({"n": 1}, cost=0.02), reply(None, "max_tokens", 0.03)]})
    first = RecordedClient(lambda: llm, {})
    replies = [_ask(first, "a"), _ask(first, "b"), _ask(first, "a")]
    file = tmp_path / "replies.jsonl"
    file.write_text(first.dump())
    assert first.cost_usd == pytest.approx(0.05)

    second = RecordedClient(_never, load_replies([file]))
    again = [_ask(second, "a"), _ask(second, "b"), _ask(second, "a")]
    assert [r.parsed for r in again] == [r.parsed for r in replies] == [{"n": 1}, None, {"n": 1}]
    assert [r.stop_reason for r in again] == ["end_turn", "max_tokens", "end_turn"]
    assert all(r.cache_hit for r in again)
    assert (second.cost_usd, second.dump()) == (first.cost_usd, first.dump())


@pytest.mark.parametrize(
    "change",
    [{"prompt": "b"}, {"system": "s"}, {"schema": {"type": "object"}}, {"params": {"thinking": 1}}],
)
def test_a_changed_request_never_gets_an_old_reply(change: dict[str, Any]):
    first = RecordedClient(lambda: ScriptedLLM(**{HAIKU: [reply({"n": 1})]}), {})
    _ask(first)
    fresh = ScriptedLLM(**{HAIKU: [reply({"n": 2})]})
    second = RecordedClient(lambda: fresh, first.used)
    assert _ask(second, **change).parsed == {"n": 2}
    assert len(fresh.calls) == 1


def test_saved_replies_do_not_hold_the_prompt():
    client = RecordedClient(lambda: ScriptedLLM(**{HAIKU: [reply({"n": 1})]}), {})
    _ask(client, "text of a passage", system="secret system")
    assert "text of a passage" not in client.dump()
    assert "secret system" not in client.dump()


def test_a_dry_run_counts_only_what_is_missing():
    bought = RecordedClient(lambda: ScriptedLLM(**{HAIKU: [reply({"n": 1})]}), {})
    _ask(bought, "a")
    dry = DryRun()
    client = RecordedClient(lambda: dry, bought.used)
    assert _ask(client, "a").parsed == {"n": 1}
    assert _ask(client, "b" * 3500).parsed is None
    assert dry.calls == 1
    # 1,400 tokens in and 150 out, plus the little that surrounds the prompt.
    assert dry.likely_usd == pytest.approx((1400 * 0.10 + 150 * 0.50) / 1e6, rel=0.1)
    # The most: every byte a token, 2,000 for what the API adds, and the 10 we allow back.
    assert dry.most_usd == pytest.approx((5500 * 0.10 + 10 * 0.50) / 1e6, rel=0.05)


def test_one_run_never_pays_twice_for_the_same_request():
    """A cut-off reply is not in the client's own cache, so asking again would pay again."""
    llm = ScriptedLLM(**{HAIKU: [reply(None, "max_tokens", 0.03), reply({"n": 2}, cost=0.03)]})
    client = RecordedClient(lambda: llm, {})
    assert [_ask(client).parsed for _ in range(11)] == [None] * 11
    assert (len(llm.calls), client.cost_usd, client.unusable) == (1, 0.03, 1)


def test_threads_that_ask_the_same_thing_share_one_reply():
    class Slow(ScriptedLLM):
        def complete(self, **kwargs: Any) -> LLMResponse:
            time.sleep(0.02)
            return super().complete(**kwargs)

    llm = Slow(**{HAIKU: [reply({"n": 1})]})
    client = RecordedClient(lambda: llm, {})
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: _ask(client, "ab"[i % 2]), range(16)))
    assert len(llm.calls) == 2


def test_files_that_disagree_about_a_reply_are_refused(tmp_path: Path):
    files = [tmp_path / "1.jsonl", tmp_path / "2.jsonl"]
    for n, file in enumerate(files):
        client = RecordedClient(lambda n=n: ScriptedLLM(**{HAIKU: [reply({"n": n})]}), {})
        _ask(client)
        file.write_text(client.dump())
    assert len(load_replies([files[0], files[0]])) == 1
    with pytest.raises(ValueError, match="another reply"):
        load_replies(files)


def test_the_scripts_read_the_replies_of_tuning_and_of_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Otherwise a fresh copy of the repo would pay for them again."""
    monkeypatch.setattr(llm_replies, "TUNING_DIR", tmp_path / "tuning")
    monkeypatch.setattr(llm_replies, "RUNS_DIR", tmp_path / "runs")
    for prompt, file in (("a", "tuning/rewrite_dev_replies.jsonl"), ("b", "runs/x/replies.jsonl")):
        client = RecordedClient(lambda: ScriptedLLM(**{HAIKU: [reply({"n": 1})]}), {})
        _ask(client, prompt)
        (tmp_path / file).parent.mkdir(parents=True)
        (tmp_path / file).write_text(client.dump())
    client, dry = llm_replies.open_client(confirm_spend=False)
    assert [_ask(client, p).parsed for p in "abc"] == [{"n": 1}, {"n": 1}, None]
    assert dry.calls == 1
