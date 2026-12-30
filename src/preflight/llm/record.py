"""Keeps the replies a benchmark run used, so anyone can repeat it without paying (D-040)."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from preflight.interfaces import LLMClient
from preflight.llm.cache import request_key
from preflight.llm.client import build_request
from preflight.schemas import LLMResponse

FILE = "replies.jsonl"
# Not "key", which makes the secret scanner take every one of them for an API key.
ID = "request_sha256"


class RecordedClient:
    """Implements `LLMClient`. Answers from saved replies and asks the real client for the rest.

    `make` builds that client only when something is missing, so a full replay needs no sign-in.
    """

    def __init__(self, make: Callable[[], LLMClient], saved: Mapping[str, LLMResponse]) -> None:
        self._make = make
        self._saved = saved
        self._inner: LLMClient | None = None
        self._lock = threading.Lock()
        self._asking: dict[str, threading.Lock] = {}
        self.used: dict[str, LLMResponse] = {}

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
        request: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "system": system,
            "max_tokens": max_tokens,
            "schema": schema,
            "params": params,
        }
        key = request_key(build_request(**request))
        with self._lock:
            asking = self._asking.setdefault(key, threading.Lock())
        # One run uses one reply for one request, also a cut-off one, which the client's own cache
        # doesn't keep. Asking again would cost money that `cost_usd` can't show.
        with asking:
            if key not in self.used:
                if found := self._saved.get(key):
                    self.used[key] = found.model_copy(update={"cache_hit": True})
                else:
                    self.used[key] = self._client().complete(**request)
            return self.used[key]

    def _client(self) -> LLMClient:
        with self._lock:
            if self._inner is None:
                self._inner = self._make()
            return self._inner

    @property
    def unusable(self) -> int:
        return sum(r.parsed is None for r in self.used.values())

    @property
    def cost_usd(self) -> float:
        """What the replies cost when they were made, also when this time they were free."""
        return sum(r.cost_usd for r in self.used.values())

    def dump(self) -> str:
        """One line per reply. The prompts hold passages of the corpus, so they are left out."""
        return "".join(
            json.dumps({ID: key} | response.model_dump(exclude={"cache_hit"})) + "\n"
            for key, response in sorted(self.used.items())
        )


def load_replies(files: Iterable[Path]) -> dict[str, LLMResponse]:
    """By request. Raises if two files disagree: a replay could then use another run's reply."""
    found: dict[str, LLMResponse] = {}
    for file in files:
        for line in file.read_text().splitlines():
            row = json.loads(line)
            key, response = row.pop(ID), LLMResponse.model_validate(row)
            if found.setdefault(key, response) != response:
                raise ValueError(f"{file} has another reply to a request that was already saved")
    return found
