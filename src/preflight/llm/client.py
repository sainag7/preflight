"""Calls Claude: cache first, then the budget, then the network.

The `anthropic` package is an optional extra, imported only when a real client is built.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from typing import Any, Self

from preflight.llm.budget import PRICES, Budget
from preflight.llm.cache import DiskCache
from preflight.paths import DATA_DIR
from preflight.schemas import LLMResponse

# A token covers at least one byte, so the byte count is a safe ceiling for the prompt. This
# allows for what the API adds around it, such as its instructions for structured output.
OVERHEAD_TOKENS = 2_000
RETRY_STATUS = frozenset({429, 500, 502, 503, 504, 529})
# Statuses that say the request was turned away before any work was done. The docs don't say
# whether other errors, such as a server that ran out of time, are billed, so we assume they are.
FREE_STATUS = frozenset({400, 401, 402, 403, 404, 413, 422, 429, 529})
ATTEMPTS = 5
FINAL = frozenset({"end_turn", "refusal"})


class NotSignedIn(RuntimeError):
    pass


class AnthropicClient:
    """Implements `LLMClient`.

    `create` is the SDK's `messages.create`, passed in so tests need neither the SDK nor a key.
    A response's `cost_usd` is what it cost when it was made; `cache_hit` says that this time
    it was free.
    """

    def __init__(
        self,
        create: Callable[..., Any],
        budget: Budget,
        cache: DiskCache,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._create = create
        self._budget = budget
        self._cache = cache
        self._sleep = sleep

    @classmethod
    def from_env(cls) -> Self:
        import anthropic  # pyright: ignore[reportMissingImports]

        # Our own retries, because the SDK would also repeat a request that timed out. That one
        # may have been answered and billed, and we would never see the cost.
        sdk = anthropic.Anthropic(max_retries=0)
        # The SDK notices this only when it sends, after we have reserved money for the call.
        if not (sdk.api_key or sdk.auth_token or sdk.credentials):
            raise NotSignedIn("sign in with `ant auth login`, or set ANTHROPIC_API_KEY")
        return cls(sdk.messages.create, Budget.from_env(), DiskCache(DATA_DIR / "llm" / "cache"))

    def complete(
        self,
        *,
        model: str,
        prompt: str,
        system: str | None = None,
        max_tokens: int,
        schema: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
    ) -> LLMResponse:
        request = build_request(
            model=model,
            prompt=prompt,
            system=system,
            max_tokens=max_tokens,
            schema=schema,
            params=params,
        )
        if saved := self._cache.get(request):
            return saved.model_copy(update={"cache_hit": True})
        message, receipt = self._send(request, most_usd(request))
        response = _read(message, model, has_schema=schema is not None)
        # Saved before settling, so an answer that was paid for is kept even if settling raises.
        # A reply that was cut off or broke the schema can come out right the next time, so keeping
        # it would make "try again" useless.
        broken = schema is not None and response.stop_reason == "end_turn" and not response.parsed
        if response.stop_reason in FINAL and not broken:
            self._cache.put(request, response)
        self._budget.settle(receipt, response.cost_usd)
        return response

    def _send(self, request: dict[str, Any], most_usd: float) -> tuple[Any, str]:
        """The reply and the receipt for it. Every attempt reserves its own money."""
        for attempt in range(1, ATTEMPTS + 1):
            receipt = self._budget.reserve(most_usd)
            try:
                return self._create(**request), receipt
            except Exception as error:
                status = getattr(error, "status_code", None)
                # Otherwise it may have been billed, so its reservation stays.
                if status in FREE_STATUS:
                    self._budget.settle(receipt, 0.0)
                if status not in RETRY_STATUS or attempt == ATTEMPTS:
                    raise
                self._sleep(2.0**attempt)
        raise AssertionError("unreachable")


def build_request(
    *,
    model: str,
    prompt: str,
    system: str | None = None,
    max_tokens: int,
    schema: Mapping[str, Any] | None = None,
    params: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if model not in PRICES:
        raise ValueError(f"no price for '{model}', so its cost can't be capped")
    if max_tokens < 1:
        raise ValueError(f"max_tokens must be at least 1, got {max_tokens}")
    request: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        # A workspace can default to US-only inference, which costs more than `PRICES` says.
        "inference_geo": "global",
        "messages": [{"role": "user", "content": prompt}],
    }
    if system is not None:
        request["system"] = system
    extra = dict(params or {})
    output_config = dict(extra.pop("output_config", {}))
    if schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": dict(schema)}
    if output_config:
        request["output_config"] = output_config
    # Tools and server features have costs that this budget does not know about.
    if unknown := extra.keys() - {"thinking"}:
        raise ValueError(f"unsupported params: {sorted(unknown)}")
    return request | extra


def request_bytes(request: Mapping[str, Any]) -> int:
    return len(json.dumps(request, ensure_ascii=False).encode())


def most_usd(request: Mapping[str, Any]) -> float:
    """The most that one attempt at this request can cost."""
    ceiling = request_bytes(request) + OVERHEAD_TOKENS
    return PRICES[request["model"]].cost(ceiling, request["max_tokens"])


def _read(message: Any, model: str, *, has_schema: bool) -> LLMResponse:
    text = "".join(b.text for b in message.content if b.type == "text")
    usage = message.usage
    # We never ask for prompt caching. If it happens anyway, count reads at full price and
    # writes at double, the most either can cost.
    written = getattr(usage, "cache_creation_input_tokens", None) or 0
    read = getattr(usage, "cache_read_input_tokens", None) or 0
    input_tokens = usage.input_tokens + written + read
    # Only a finished answer is sure to match the schema. A refusal or a cut-off one is not.
    finished = has_schema and message.stop_reason == "end_turn"
    return LLMResponse(
        text=text,
        parsed=_parse(text) if finished else None,
        model_id=message.model,
        stop_reason=message.stop_reason,
        input_tokens=input_tokens,
        output_tokens=usage.output_tokens,
        cost_usd=PRICES[model].cost(input_tokens + written, usage.output_tokens),
    )


def _parse(text: str) -> dict[str, Any] | None:
    """None if the reply isn't the JSON object we asked for. It was paid for, so the run goes on."""
    try:
        found = json.loads(text)
    except json.JSONDecodeError:
        return None
    return found if isinstance(found, dict) else None
