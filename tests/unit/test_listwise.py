from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from preflight.config import ModelConfig, PipelineConfig, RerankConfig, RetrieverConfig
from preflight.interfaces import BatchReranker, Reranker
from preflight.paths import REPO_ROOT
from preflight.retrieve import factory
from preflight.retrieve.listwise import (
    SCHEMA,
    SYSTEM,
    ListwiseReranker,
    TwoStepReranker,
    complete_order,
    prompt,
)
from preflight.retrieve.pipeline import Pipeline
from preflight.schemas import Candidate, LLMResponse, Passage, Query
from tests.fakes import OverlapRetriever, ReverseReranker, ScriptedLLM, reply
from tests.unit.test_factory import FakeBM25, _meta

MODEL = ModelConfig(name="m", max_tokens=50, effort="low")
QUERY = Query(query_id="q", text="What cools the nozzle?", qtype="user")


class Store:
    """The text of passage "p7" is "7", which is also how good it is."""

    def __init__(self, *_: object) -> None:
        self.meta = _meta(6)

    def texts(self, passage_ids: Sequence[str]) -> list[str]:
        return [pid[1:] for pid in passage_ids]


class Sorter(ScriptedLLM):
    """Orders each window perfectly, highest text first."""

    def complete(self, *, model: str, prompt: str, **rest: Any) -> LLMResponse:
        self.calls.append({"model": model, "prompt": prompt} | rest)
        shown = [(int(n), int(t)) for n, t in re.findall(r"\[(\d+)\] (\d+)", prompt)]
        return reply({"order": [n for n, _ in sorted(shown, key=lambda s: -s[1])]})


def _pool(n: int) -> list[Candidate]:
    """Worst first, so the best passage has the furthest to climb."""
    return [
        Candidate(passage_id=f"p{i}", score=float(n - i), stage_scores={"bm25": float(n - i)})
        for i in range(n)
    ]


def _reranker(llm: ScriptedLLM, depth: int = 100, window: int = 20, step: int = 10):
    return ListwiseReranker(llm, Store(), MODEL, depth=depth, window=window, step=step)


def test_windows_carry_the_best_passages_to_the_top():
    llm = Sorter()
    found = _reranker(llm).rerank(QUERY, _pool(100), 100)
    assert len(llm.calls) == 9  # The number the plan and the price rest on.
    assert [c.passage_id for c in found[:10]] == [f"p{i}" for i in range(99, 89, -1)]
    assert {c.passage_id for c in found} == {f"p{i}" for i in range(100)}
    assert [c.score for c in found] == sorted((c.score for c in found), reverse=True)
    assert found[0].stage_scores == {"bm25": 1.0, "listwise": 100.0}


def test_only_the_top_is_read_and_the_rest_keeps_its_order():
    llm = Sorter()
    found = _reranker(llm, depth=20).rerank(QUERY, _pool(50), 50)
    assert len(llm.calls) == 1
    assert [c.passage_id for c in found] == [f"p{i}" for i in [*range(19, -1, -1), *range(20, 50)]]
    assert ["listwise" in c.stage_scores for c in found] == [True] * 20 + [False] * 30


def test_what_the_model_is_asked():
    llm = Sorter()
    _reranker(llm).rerank(QUERY, _pool(2), 2)
    (call,) = llm.calls
    assert call["prompt"] == prompt(QUERY.text, ["0", "1"])
    assert call["prompt"] == "Question: What cools the nozzle?\n\nPassages:\n\n[1] 0\n\n[2] 1"
    assert (call["system"], call["max_tokens"], call["schema"]) == (SYSTEM, 50, SCHEMA)
    assert call["params"] == {"output_config": {"effort": "low"}}


@pytest.mark.parametrize(
    "bad", [reply(None, "refusal"), reply(None, "max_tokens"), reply({"order": []})]
)
def test_an_unusable_reply_leaves_the_order_as_it_was(bad: LLMResponse):
    found = _reranker(ScriptedLLM(m=[bad])).rerank(QUERY, _pool(30), 30)
    assert [c.passage_id for c in found] == [f"p{i}" for i in range(30)]


def test_repeated_invented_and_missing_numbers_are_repaired():
    assert complete_order([3, 3, 9, 0, -1, 1], 4) == [2, 0, 1, 3]
    assert complete_order([], 3) == [0, 1, 2]
    assert complete_order([4, 5], 4) == [3, 0, 1, 2]


@pytest.mark.parametrize("n", [0, 1])
def test_nothing_to_order_costs_nothing(n: int):
    llm = Sorter()
    assert len(_reranker(llm).rerank(QUERY, _pool(n), 10)) == n
    assert llm.calls == []


def test_a_batch_gives_what_single_calls_give():
    pools = [_pool(5), _pool(30), _pool(12)]
    queries = [QUERY.model_copy(update={"query_id": str(i)}) for i in range(3)]
    reranker = _reranker(Sorter())
    assert isinstance(reranker, Reranker)
    assert isinstance(reranker, BatchReranker)
    assert reranker.rerank_batch(queries, pools, 7) == [
        reranker.rerank(q, p, 7) for q, p in zip(queries, pools, strict=True)
    ]


def test_two_steps_read_the_top_of_the_first_ones_order():
    llm = Sorter()
    both = TwoStepReranker(ReverseReranker(), _reranker(llm, depth=3))
    found = both.rerank(QUERY, _pool(6), 6)
    # Reversed: 5 4 3 2 1 0. The model then sees only 5, 4 and 3.
    assert llm.calls[0]["prompt"].endswith("[1] 5\n\n[2] 4\n\n[3] 3")
    assert [c.passage_id for c in found] == ["p5", "p4", "p3", "p2", "p1", "p0"]
    assert both.rerank_batch([QUERY], [_pool(6)], 6) == [found]
    # The first step must order everything, even if only the top is asked for.
    assert both.rerank(QUERY, _pool(6), 2) == found[:2]
    assert both.rerank_batch([QUERY], [_pool(6)], 2) == [found[:2]]


@pytest.mark.parametrize(("depth", "window", "step"), [(5, 4, 0), (5, 4, 5), (0, 4, 2)])
def test_settings_that_would_skip_passages_are_refused(depth: int, window: int, step: int):
    with pytest.raises(ValueError, match=r"at least 1|step"):
        _reranker(Sorter(), depth, window, step)


@pytest.mark.parametrize("name", ["listwise_bm25", "listwise_rerank"])
def test_the_factory_builds_the_planned_systems(name: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(factory, "BM25Retriever", FakeBM25)
    monkeypatch.setattr(factory, "PassageStore", Store)
    monkeypatch.setattr(factory, "CrossEncoderScorer", lambda **_: None)
    config = PipelineConfig.from_yaml(REPO_ROOT / "configs" / f"{name}.yaml")
    assert factory.needs_llm(config)
    with pytest.raises(ValueError, match="calls an LLM"):
        factory.build_pipeline(config, Path("/ix"))
    pipeline, _ = factory.build_pipeline(config, Path("/ix"), Sorter())
    reranker = pipeline._reranker
    ids = factory.model_ids(config)
    assert ids["rerank_llm"] == "claude-haiku-5-5"
    if name == "listwise_bm25":
        assert isinstance(reranker, ListwiseReranker)
        assert (reranker._depth, reranker._window, reranker._step) == (100, 20, 10)
        assert "rerank" not in ids
    else:
        assert isinstance(reranker, TwoStepReranker)
        assert (reranker._second._depth, reranker._second._window) == (20, 20)
        assert ids["rerank"].startswith("Alibaba-NLP/gte-reranker-modernbert-base@")
        # The local half must be the system it is compared with.
        assert config.rerank
        base = PipelineConfig.from_yaml(REPO_ROOT / "configs" / "rerank_bm25.yaml").rerank
        assert base
        assert config.rerank.params["cross_encoder"] == base.params
    assert not factory.needs_llm(
        PipelineConfig.from_yaml(REPO_ROOT / "configs" / "rerank_bm25.yaml")
    )


def test_a_batch_pairs_each_question_with_its_own_passages():
    """Through the pipeline, because that is where the pairs are made."""
    passages = [
        Passage(passage_id=f"p{i}", doc_id="d", text=w, source="stella")
        for i, w in enumerate(["nozzle", "valve"])
    ]
    config = PipelineConfig(
        id="x",
        corpus="fixture",
        retrievers={"r": RetrieverConfig(impl="fake", top_k=5)},
        rerank=RerankConfig(method="llm", top_k=5, out_k=5),
    )
    llm = Sorter()
    # One passage would not need a call, so every question matches two.
    twins = [
        *passages,
        *(p.model_copy(update={"passage_id": f"p{i + 2}"}) for i, p in enumerate(passages)),
    ]
    pipeline = Pipeline(config, {"r": OverlapRetriever(twins)}, reranker=_reranker(llm))
    queries = [QUERY.model_copy(update={"query_id": w, "text": w}) for w in ("nozzle", "valve")]
    results = pipeline.run_batch(queries)
    assert [{c.passage_id for c in r.candidates} for r in results] == [{"p0", "p2"}, {"p1", "p3"}]
    asked = {c["prompt"].split("\n")[0]: c["prompt"].split("Passages:")[1] for c in llm.calls}
    assert asked == {
        "Question: nozzle": "\n\n[1] 0\n\n[2] 2",
        "Question: valve": "\n\n[1] 1\n\n[2] 3",
    }
