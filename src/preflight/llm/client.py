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
ATTEMPTS = 5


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
        if model not in PRICES:
            raise ValueError(f"no price for '{model}', so its cost can't be capped")
        request: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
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
        request |= extra

        if saved := self._cache.get(request):
            return saved.model_copy(update={"cache_hit": True})
        ceiling = len(json.dumps(request, ensure_ascii=False).encode()) + OVERHEAD_TOKENS
        receipt = self._budget.reserve(PRICES[model].cost(ceiling, max_tokens))
        message = self._send(request, receipt)
        response = _read(message, model, has_schema=schema is not None)
        self._budget.settle(receipt, response.cost_usd)
        # The API says that sending such a request again can succeed, so don't keep the failure.
        if response.stop_reason != "schema_enforcement_failed":
            self._cache.put(request, response)
        return response

    def _send(self, request: dict[str, Any], receipt: str) -> Any:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return self._create(**request)
            except Exception as error:
                status = getattr(error, "status_code", None)
                if status in RETRY_STATUS and attempt < ATTEMPTS:
                    self._sleep(2.0**attempt)
                    continue
                # An error status means the request was refused and not billed. Anything else,
                # such as a timeout, may have been billed, so its reservation stays.
                if status is not None:
                    self._budget.settle(receipt, 0.0)
                raise
        raise AssertionError("unreachable")


def _read(message: Any, model: str, *, has_schema: bool) -> LLMResponse:
    text = "".join(b.text for b in message.content if b.type == "text")
    usage = message.usage
    # We never ask for prompt caching. If it happens anyway, count those tokens at full price.
    cached = (getattr(usage, "cache_creation_input_tokens", None) or 0) + (
        getattr(usage, "cache_read_input_tokens", None) or 0
    )
    input_tokens = usage.input_tokens + cached
    # Only a finished answer is sure to match the schema. A refusal or a cut-off one is not.
    finished = has_schema and message.stop_reason == "end_turn"
    return LLMResponse(
        text=text,
        parsed=json.loads(text) if finished else None,
        model_id=message.model,
        stop_reason=message.stop_reason,
        input_tokens=input_tokens,
        output_tokens=usage.output_tokens,
        cost_usd=PRICES[model].cost(input_tokens, usage.output_tokens),
    )
