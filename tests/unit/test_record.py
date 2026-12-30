from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from preflight.llm.estimate import DryRun
from preflight.llm.record import RecordedClient, load_replies
from preflight.schemas import LLMResponse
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
    # 1,000 tokens in and 300 out, plus the little that surrounds the prompt.
    assert dry.likely_usd == pytest.approx((1000 * 0.10 + 300 * 0.50) / 1e6, rel=0.1)
    assert dry.most_usd > dry.likely_usd - 300 * 0.50 / 1e6
