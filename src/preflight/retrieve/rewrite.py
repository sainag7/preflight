"""Rewrites a question with an LLM, so keyword search can match words the reader didn't use.

The rewrite is only ever a search query. Nobody reads it as an answer, so a wrong detail in it
costs some accuracy and nothing else.
"""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from preflight.config import ModelConfig
from preflight.interfaces import LLMClient
from preflight.schemas import LLMResponse, Query

# Fixed before any reply was seen (EVAL.md). A change here is a new system with new scores.
PROMPTS = {
    "terms": """\
You help people search NASA technical reports with a keyword search engine. You get a question. \
Rewrite it in the words that a NASA report on the subject would use: replace descriptions with the \
technical terms, component names and standard abbreviations they stand for, and write each \
abbreviation out as well. Keep every number, name and condition from the question. Don't answer \
it, and don't add facts. Return one query of at most 60 words.""",
    "hyde": """\
You help people search NASA technical reports with a keyword search engine. You get a question. \
Write a passage of 60 to 100 words that could appear in a NASA report and would answer it, in the \
technical language such a report uses. It is used only as a search query and nobody will read it \
as fact, so write what is plausible when you aren't sure. Return only the passage.""",
}
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"query": {"type": "string"}},
    "required": ["query"],
    "additionalProperties": False,
}
# For a second search after no answer (generate/second_try.py), fixed before any reply was seen.
# "hyde" would write a passage that scores well against itself, and that score is what decides
# whether we answer at all.
SECOND_TRY = "terms"
AT_ONCE = 8


class LLMRewriter:
    """Implements `QueryRewriter`. Returns nothing if the reply can't be used, and the pipeline
    then searches with the original question alone.
    """

    def __init__(self, client: LLMClient, model: ModelConfig, method: str) -> None:
        if method not in PROMPTS:
            raise ValueError(f"unknown rewrite method '{method}'")
        self._client = client
        self._model = model
        self._method = method

    def rewrite(self, query: Query) -> list[str]:
        return read(self.ask(query))

    def ask(self, query: Query) -> LLMResponse:
        return self._client.complete(**request(self._model, self._method, query.text))

    def rewrite_batch(self, queries: Sequence[Query]) -> list[list[str]]:
        with ThreadPoolExecutor(AT_ONCE) as pool:
            return list(pool.map(self.rewrite, queries))


def request(model: ModelConfig, method: str, question: str) -> dict[str, Any]:
    return {
        "model": model.name,
        "system": PROMPTS[method],
        "prompt": question,
        "max_tokens": model.max_tokens,
        "schema": SCHEMA,
        "params": {"output_config": {"effort": model.effort}},
    }


def read(response: LLMResponse) -> list[str]:
    # A refusal or a cut-off reply has no `parsed`.
    text = (response.parsed or {}).get("query", "").strip()
    return [text] if text else []
