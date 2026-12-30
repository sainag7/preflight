"""The LLM client against a fake API. These tests are what stands between a bug and a bill."""

from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from preflight.interfaces import LLMClient
from preflight.llm import budget as budget_module
from preflight.llm.budget import PRICES, Budget, BudgetExceeded, Price
from preflight.llm.cache import DiskCache
from preflight.llm.client import OVERHEAD_TOKENS, AnthropicClient, NotSignedIn

HAIKU = "claude-haiku-5-5"
SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}


class StatusError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(status_code)
        self.status_code = status_code


class FakeAPI:
    """Fails with each of `errors` in turn, then answers."""

    def __init__(self, text: str = "hello", stop: str = "end_turn", errors: Any = ()) -> None:
        self.text, self.stop, self.errors = text, stop, list(errors)
        self.requests: list[dict[str, Any]] = []
        self.usage = SimpleNamespace(input_tokens=1000, output_tokens=100)

    def __call__(self, **request: Any) -> Any:
        self.requests.append(request)
        if self.errors:
            raise self.errors.pop(0)
        return SimpleNamespace(
            content=[
                SimpleNamespace(type="thinking", thinking=""),
                SimpleNamespace(type="text", text=self.text),
            ],
            usage=self.usage,
            stop_reason=self.stop,
            model=HAIKU,
        )


COST = (1000 * 0.10 + 100 * 0.50) / 1e6


def _client(tmp_path: Path, api: FakeAPI, cap: float = 1.0) -> tuple[AnthropicClient, Budget]:
    budget = Budget(cap, tmp_path / "ledger.jsonl")
    client = AnthropicClient(api, budget, DiskCache(tmp_path / "cache"), sleep=lambda _: None)
    return client, budget


def test_a_call_is_paid_once_and_then_comes_from_the_cache(tmp_path: Path):
    api = FakeAPI()
    client, budget = _client(tmp_path, api)
    assert isinstance(client, LLMClient)
    first = client.complete(model=HAIKU, prompt="hi", max_tokens=200)
    again = client.complete(model=HAIKU, prompt="hi", max_tokens=200)
    assert (first.text, first.cost_usd, first.cache_hit) == ("hello", pytest.approx(COST), False)
    assert again == first.model_copy(update={"cache_hit": True})
    assert len(api.requests) == 1
    assert budget.spent() == pytest.approx(COST)


@pytest.mark.parametrize(
    "change",
    [
        {"model": "claude-sonnet-5-6"},
        {"prompt": "other"},
        {"system": "s"},
        {"max_tokens": 201},
        {"schema": SCHEMA},
        {"params": {"output_config": {"effort": "low"}}},
    ],
)
def test_anything_that_changes_the_request_misses_the_cache(tmp_path: Path, change: dict):
    api = FakeAPI(text='{"n": 1}')
    client, _ = _client(tmp_path, api)
    base: dict[str, Any] = {"model": HAIKU, "prompt": "hi", "max_tokens": 200}
    client.complete(**base)
    client.complete(**base | change)
    assert len(api.requests) == 2


def test_nothing_is_sent_when_the_call_could_pass_the_cap(tmp_path: Path):
    api = FakeAPI()
    client, budget = _client(tmp_path, api, cap=0.0)
    with pytest.raises(BudgetExceeded, match=r"\$0.00 cap"):
        client.complete(model=HAIKU, prompt="hi", max_tokens=1)
    assert api.requests == []
    assert budget.spent() == 0


def test_the_reservation_is_at_least_what_the_prompt_can_cost(tmp_path: Path):
    """One byte per token is the worst case, so non-English text must count by bytes."""
    prompt = "é" * 50_000
    price = PRICES[HAIKU]
    just_short = price.cost(100_000, 10)
    client, _ = _client(tmp_path, FakeAPI(), cap=just_short)
    with pytest.raises(BudgetExceeded):
        client.complete(model=HAIKU, prompt=prompt, max_tokens=10)


def test_the_reservation_covers_the_longest_possible_answer(tmp_path: Path):
    client, _ = _client(tmp_path, FakeAPI(), cap=PRICES[HAIKU].cost(0, 1_000_000))
    with pytest.raises(BudgetExceeded):
        client.complete(model=HAIKU, prompt="hi", max_tokens=1_000_000)


def test_tokens_from_prompt_caching_are_paid_for_too(tmp_path: Path):
    api = FakeAPI()
    api.usage.cache_creation_input_tokens = 300
    api.usage.cache_read_input_tokens = 700
    client, budget = _client(tmp_path, api)
    assert client.complete(model=HAIKU, prompt="hi", max_tokens=200).input_tokens == 2000
    # Writing to the prompt cache can cost double.
    assert budget.spent() == pytest.approx(PRICES[HAIKU].cost(2300, 100))


def test_the_real_client_never_repeats_a_request_on_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """The SDK retries after a timeout, and that call may already have been billed."""
    settings: dict[str, Any] = {}
    sdk = SimpleNamespace(
        messages=SimpleNamespace(create=FakeAPI()), api_key="k", auth_token=None, credentials=None
    )
    fake = SimpleNamespace(Anthropic=lambda **kwargs: settings.update(kwargs) or sdk)
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    monkeypatch.setenv("PREFLIGHT_DATA_DIR", str(tmp_path))
    AnthropicClient.from_env()
    assert settings == {"max_retries": 0}
    # Without a sign-in, the SDK fails only after we have reserved money for the call.
    sdk.api_key = None
    with pytest.raises(NotSignedIn):
        AnthropicClient.from_env()


def test_the_cap_covers_earlier_runs_and_parallel_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    Budget(1.0, tmp_path / "l").reserve(0.95)
    with pytest.raises(BudgetExceeded):
        Budget(1.0, tmp_path / "l").reserve(0.06)

    # A pause between reading the total and adding to it, where a missing lock would show.
    total = budget_module._total

    def slow_total(f: Any) -> float:
        found = total(f)
        time.sleep(0.005)
        return found

    monkeypatch.setattr(budget_module, "_total", slow_total)

    def attempt(_: int) -> bool:
        try:
            Budget(1.0, tmp_path / "parallel").reserve(0.3)
        except BudgetExceeded:
            return False
        return True

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(attempt, range(20))) == 3


def test_busy_servers_are_retried_and_a_refused_request_costs_nothing(tmp_path: Path):
    api = FakeAPI(errors=[StatusError(529), StatusError(429)])
    client, budget = _client(tmp_path, api)
    client.complete(model=HAIKU, prompt="hi", max_tokens=200)
    assert len(api.requests) == 3
    assert budget.spent() == pytest.approx(COST)

    api = FakeAPI(errors=[StatusError(400)])
    client, budget = _client(tmp_path / "b", api)
    with pytest.raises(StatusError):
        client.complete(model=HAIKU, prompt="hi", max_tokens=200)
    assert (len(api.requests), budget.spent()) == (1, 0)


def test_a_timeout_keeps_its_reservation_and_is_not_repeated(tmp_path: Path):
    """The server may have answered and billed it."""
    api = FakeAPI(errors=[TimeoutError()])
    client, budget = _client(tmp_path, api)
    with pytest.raises(TimeoutError):
        client.complete(model=HAIKU, prompt="hi", max_tokens=200)
    assert len(api.requests) == 1
    assert budget.spent() > 0


@pytest.mark.parametrize(
    ("stop", "parsed", "calls"),
    [
        ("end_turn", {"n": 1}, 1),
        ("refusal", None, 1),
        # Sending these again can succeed, so they are not saved.
        ("max_tokens", None, 2),
        ("schema_enforcement_failed", None, 2),
    ],
)
def test_only_a_finished_answer_is_parsed(tmp_path: Path, stop: str, parsed: Any, calls: int):
    api = FakeAPI(text='{"n": 1}', stop=stop)
    client, _ = _client(tmp_path, api)
    for _ in range(2):
        found = client.complete(model=HAIKU, prompt="hi", max_tokens=200, schema=SCHEMA)
        assert (found.parsed, found.stop_reason) == (parsed, stop)
    assert len(api.requests) == calls
    assert api.requests[0]["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}


@pytest.mark.parametrize("status", [200, 408, 500, 502, 503, 504, None])
def test_a_failure_that_may_have_been_billed_keeps_its_reservation(tmp_path: Path, status: Any):
    """200 is a reply that the SDK could not read: the work was done and billed."""
    error = TimeoutError() if status is None else StatusError(status)
    api = FakeAPI(errors=[error] * 9)
    client, budget = _client(tmp_path, api)
    with pytest.raises(type(error)):
        client.complete(model=HAIKU, prompt="hi", max_tokens=200)
    one = budget.spent() / len(api.requests)
    assert one >= PRICES[HAIKU].cost(OVERHEAD_TOKENS, 200)
    # Every attempt may have been billed, so every attempt is counted.
    assert len(api.requests) == (5 if status in {500, 502, 503, 504} else 1)


def test_a_retry_after_a_server_error_must_fit_under_the_cap_too(tmp_path: Path):
    api = FakeAPI(errors=[StatusError(504)] * 9)
    most = PRICES[HAIKU].cost(OVERHEAD_TOKENS + 300, 200)
    client, budget = _client(tmp_path, api, cap=1.5 * most)
    with pytest.raises(BudgetExceeded):
        client.complete(model=HAIKU, prompt="hi", max_tokens=200)
    assert len(api.requests) == 1
    assert budget.spent() <= budget.cap_usd


def test_retries_wait_longer_each_time_and_then_give_up(tmp_path: Path):
    waits: list[float] = []
    api = FakeAPI(errors=[StatusError(429)] * 9)
    budget = Budget(1.0, tmp_path / "ledger.jsonl")
    client = AnthropicClient(api, budget, DiskCache(tmp_path / "cache"), sleep=waits.append)
    with pytest.raises(StatusError):
        client.complete(model=HAIKU, prompt="hi", max_tokens=200)
    assert (len(api.requests), waits, budget.spent()) == (5, [2, 4, 8, 16], 0)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1.0])
def test_a_bad_amount_never_reaches_the_ledger(tmp_path: Path, bad: float):
    budget = Budget(1.0, tmp_path / "ledger.jsonl")
    with pytest.raises(ValueError, match="amount"):
        budget.reserve(bad)
    receipt = budget.reserve(0.5)
    with pytest.raises(ValueError, match="amount"):
        budget.settle(receipt, bad)
    assert budget.spent() == 0.5


@pytest.mark.parametrize("max_tokens", [0, -(10**9)])
def test_a_nonsense_answer_length_is_not_sent(tmp_path: Path, max_tokens: int):
    api = FakeAPI()
    client, _ = _client(tmp_path, api)
    with pytest.raises(ValueError, match="max_tokens"):
        client.complete(model=HAIKU, prompt="hi", max_tokens=max_tokens)
    assert api.requests == []


def test_a_call_that_costs_more_than_reserved_is_recorded_and_stops_the_run(tmp_path: Path):
    api = FakeAPI()
    api.usage.output_tokens = 1_000_000
    client, budget = _client(tmp_path, api)
    with pytest.raises(BudgetExceeded, match="only"):
        client.complete(model=HAIKU, prompt="hi", max_tokens=200)
    assert budget.spent() == pytest.approx(PRICES[HAIKU].cost(1000, 1_000_000))
    # It was paid for, so the answer is kept.
    assert client.complete(model=HAIKU, prompt="hi", max_tokens=200).cache_hit


@pytest.mark.parametrize(
    "extra",
    [
        {"system": "x" * 100_000},
        {"schema": SCHEMA | {"description": "x" * 100_000}},
        {},
    ],
    ids=["system", "schema", "what the API adds"],
)
def test_the_reservation_counts_everything_that_is_sent(tmp_path: Path, extra: dict[str, Any]):
    tokens = 100_000 if extra else OVERHEAD_TOKENS
    client, _ = _client(tmp_path, FakeAPI(), cap=PRICES[HAIKU].cost(tokens, 10))
    with pytest.raises(BudgetExceeded):
        client.complete(model=HAIKU, prompt="hi", max_tokens=10, **extra)


def test_us_only_routing_is_never_used_because_it_costs_more(tmp_path: Path):
    api = FakeAPI()
    client, _ = _client(tmp_path, api)
    client.complete(model=HAIKU, prompt="hi", max_tokens=200)
    assert api.requests[0]["inference_geo"] == "global"


def test_prices_are_the_published_ones():
    """Copied from the pricing page on 2026-12-27. Check it again before changing either copy."""
    million = {m: (p.input, p.output, p.long_input, p.long_output) for m, p in PRICES.items()}
    assert million == {
        "claude-haiku-5-5": (0.10, 0.50, 0.50, 2.50),
        "claude-sonnet-5-6": (2, 10, None, None),
        "claude-opus-5-6": (4, 20, None, None),
    }


def test_threads_can_save_the_same_answer_at_once(tmp_path: Path):
    client, _ = _client(tmp_path, FakeAPI())
    saved = client.complete(model=HAIKU, prompt="hi", max_tokens=200)
    cache = DiskCache(tmp_path / "shared")
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: cache.put({"a": 1}, saved), range(200)))
    assert cache.get({"a": 1}) == saved
    assert [p.suffix for p in (tmp_path / "shared").rglob("*") if p.is_file()] == [".json"]


def test_costs_that_cannot_be_capped_are_refused(tmp_path: Path):
    client, _ = _client(tmp_path, FakeAPI())
    with pytest.raises(ValueError, match="no price"):
        client.complete(model="claude-unknown", prompt="hi", max_tokens=1)
    with pytest.raises(ValueError, match="tools"):
        client.complete(model=HAIKU, prompt="hi", max_tokens=1, params={"tools": []})


def test_long_prompts_cost_more_on_haiku():
    price = Price(1, 10, long_input=2, long_output=20)
    assert price.cost(100_000, 1000) == pytest.approx(0.11)
    assert price.cost(100_001, 1000) == pytest.approx(0.220002)


def test_the_cap_comes_from_the_environment_and_defaults_to_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(budget_module, "DATA_DIR", tmp_path)
    monkeypatch.setattr(budget_module, "REPO_ROOT", tmp_path)
    monkeypatch.delenv("PREFLIGHT_DATA_DIR", raising=False)
    monkeypatch.delenv("PREFLIGHT_LLM_BUDGET_USD", raising=False)
    assert Budget.from_env().cap_usd == 0
    monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", "2.5")
    assert Budget.from_env().cap_usd == 2.5
    for bad in ("nan", "inf", "-1"):
        monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", bad)
        with pytest.raises(ValueError, match="cap"):
            Budget.from_env()
    # In a worktree a fresh ledger would forget what was already spent.
    (tmp_path / ".git").write_text("gitdir: elsewhere")
    monkeypatch.setenv("PREFLIGHT_LLM_BUDGET_USD", "1")
    with pytest.raises(RuntimeError, match="PREFLIGHT_DATA_DIR"):
        Budget.from_env()


@pytest.mark.parametrize("text", ['{"n": ', "[1]", ""])
def test_a_malformed_reply_is_paid_for_but_does_not_stop_the_run(tmp_path: Path, text: str):
    api = FakeAPI(text=text)
    client, budget = _client(tmp_path, api)
    found = client.complete(model=HAIKU, prompt="hi", max_tokens=200, schema=SCHEMA)
    assert (found.parsed, found.stop_reason) == (None, "end_turn")
    assert budget.spent() == pytest.approx(COST)
    # Not kept, because the next try may come out right.
    client.complete(model=HAIKU, prompt="hi", max_tokens=200, schema=SCHEMA)
    assert len(api.requests) == 2
