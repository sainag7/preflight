from __future__ import annotations

import sys
import time
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from preflight.config import PipelineConfig, RerankConfig
from preflight.interfaces import Reranker
from preflight.retrieve import factory
from preflight.retrieve.checks import check_ranking
from preflight.retrieve.pipeline import Pipeline
from preflight.retrieve.rerank import RERANKERS, CrossEncoderReranker, CrossEncoderScorer, blend
from preflight.schemas import Candidate, Query
from scripts.measure_latency import WARM_UP, time_queries
from tests.fakes import RawRetriever
from tests.unit.test_factory import FakeBM25, _meta

QUERY = Query(query_id="q", text="fin flutter", qtype="user")
POOL = [
    Candidate(passage_id=p, score=s, stage_scores={"bm25": s})
    for p, s in [("a", 30.0), ("b", 20.0), ("c", 15.0), ("d", 10.0)]
]
# What the fake cross-encoder thinks of each text.
OPINION = {"text a": -3.0, "text b": 1.0, "text c": 5.0, "text d": 1.0}


class FakeStore:
    def texts(self, passage_ids: Sequence[str]) -> list[str]:
        return [f"text {p}" for p in passage_ids]


class FakeScorer:
    def __init__(self) -> None:
        self.queries: list[str] = []

    def scores(self, query: str, passages: Sequence[str]) -> list[float]:
        self.queries.append(query)
        return [OPINION[p] for p in passages]


def _rerank(weight: float, k: int = 4) -> list[Candidate]:
    reranker = CrossEncoderReranker(FakeScorer(), FakeStore(), weight=weight)
    assert isinstance(reranker, Reranker)
    return reranker.rerank(QUERY, POOL, k)


def test_the_blend_by_hand():
    found = _rerank(0.25)
    assert {c.passage_id: c.score for c in found} == pytest.approx(
        {
            "a": 0.25 * 0 + 0.75 * 1,
            "b": 0.25 * 0.5 + 0.75 * 0.5,
            "c": 0.25 * 1 + 0.75 * 0.25,
            "d": 0.25 * 0.5 + 0.75 * 0,
        }
    )
    assert [c.passage_id for c in found] == ["a", "b", "c", "d"]
    # Raw scores of every stage stay available for the "why this result" panel.
    assert found[2].stage_scores == {"bm25": 15.0, "rerank": 5.0}


def test_the_weight_goes_from_the_old_order_to_the_new_one():
    assert [c.passage_id for c in _rerank(0)] == ["a", "b", "c", "d"]
    # b and d tie, so the ID decides. The last passage scores 0 and must still be returned.
    assert [c.passage_id for c in _rerank(1)] == ["c", "b", "d", "a"]
    for weight in (0, 0.5, 1):
        check_ranking("rerank", _rerank(weight, k=2), 2, allowed=["a", "b", "c", "d"])


def test_equal_scores_are_ordered_by_id_whatever_came_first():
    pool = [Candidate(passage_id=p, score=1.0) for p in ("z", "y", "x")]
    assert [c.passage_id for c in blend(pool, [2.0, 2.0, 2.0], 0.5)] == ["x", "y", "z"]


def test_the_model_is_loaded_with_the_pinned_settings(monkeypatch: pytest.MonkeyPatch):
    """Each of these changes scores without raising an error."""
    seen: dict[str, Any] = {}
    raw = object()
    torch = SimpleNamespace(
        float16="half", float32="single", nn=SimpleNamespace(Identity=lambda: raw)
    )
    package = SimpleNamespace(CrossEncoder=lambda name, **kwargs: seen.update(kwargs, name=name))
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "sentence_transformers", package)
    for device, dtype in (("mps", "half"), ("cpu", "single")):
        CrossEncoderScorer("bge-v2-m3", device=device, batch_size=25, max_length=512)
        assert seen == {
            "name": "BAAI/bge-reranker-v2-m3",
            "revision": "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
            "device": device,
            "max_length": 512,
            "local_files_only": True,
            "model_kwargs": {"dtype": dtype},
            "activation_fn": raw,
        }


def test_bad_input_is_refused():
    for weight in (-0.1, 1.1, float("nan")):
        with pytest.raises(ValueError, match="weight"):
            _rerank(weight)
    with pytest.raises(ValueError, match="finite"):
        blend(POOL, [1.0, float("nan"), 0.0, 0.0], 0.5)
    with pytest.raises(ValueError, match="zip"):
        blend(POOL, [1.0], 0.5)
    assert CrossEncoderReranker(FakeScorer(), FakeStore(), weight=1).rerank(QUERY, [], 5) == []


class FakeModel:
    def __init__(self) -> None:
        self.batches: list[list[tuple[str, str]]] = []

    def predict(self, pairs: list[tuple[str, str]], **_: Any) -> list[float]:
        self.batches.append(pairs)
        return [float(len(p)) for _, p in pairs]


def test_the_scorer_batches_in_the_given_order():
    """So a passage's score is the same whether 50 or 100 are read."""
    model = FakeModel()
    scorer = CrossEncoderScorer.__new__(CrossEncoderScorer)
    scorer._model, scorer._batch_size, scorer._device = model, 2, "cpu"
    texts = ["ccc", "a", "bb", "dddd", "e"]
    assert scorer.scores("q", texts) == [3, 1, 2, 4, 1]
    assert model.batches == [
        [("q", "ccc"), ("q", "a")],
        [("q", "bb"), ("q", "dddd")],
        [("q", "e")],
    ]


PARAMS: dict[str, Any] = {
    "model": "minilm-l6",
    "weight": 0.5,
    "device": "cpu",
    "batch_size": 25,
    "max_length": 512,
}


def _config(params: dict[str, Any], method: str = "cross_encoder") -> RerankConfig:
    return RerankConfig(method=method, top_k=50, out_k=50, params=params)


def test_the_factory_passes_every_setting_on(monkeypatch: pytest.MonkeyPatch):
    seen: dict[str, Any] = {}

    def scorer(model: str, *, device: str, batch_size: int, max_length: int) -> FakeScorer:
        seen.update(model=model, device=device, batch_size=batch_size, max_length=max_length)
        return FakeScorer()

    monkeypatch.setattr(factory, "CrossEncoderScorer", scorer)
    reranker = factory.make_reranker(_config(PARAMS), FakeStore())  # pyright: ignore[reportArgumentType]
    assert isinstance(reranker, CrossEncoderReranker)
    assert seen | {"weight": reranker._weight} == PARAMS
    # Every setting is required, so none can change without changing the config hash (D-020).
    for missing in PARAMS:
        rest = {k: v for k, v in PARAMS.items() if k != missing}
        with pytest.raises((TypeError, KeyError), match=missing):
            factory.make_reranker(_config(rest), FakeStore())  # pyright: ignore[reportArgumentType]
    with pytest.raises(ValueError, match="listwise"):
        factory.make_reranker(_config(PARAMS, "listwise"), FakeStore())  # pyright: ignore[reportArgumentType]


def test_the_manifest_names_the_pinned_reranker():
    base = {
        "id": "x",
        "corpus": "stella",
        "retrievers": {"r": {"impl": "dense_exact", "top_k": 50}},
    }
    assert factory.model_ids(PipelineConfig.model_validate(base)) == {}
    config = PipelineConfig.model_validate(base | {"rerank": _config(PARAMS).model_dump()})
    revision = "233902d25c440f23af6f7d6e94d2946bac0bee0a"
    assert factory.model_ids(config) == {
        "rerank": f"cross-encoder/ms-marco-MiniLM-L6-v2@{revision}"
    }
    # Copied from the Hub. A changed revision would silently change scores.
    assert [s.revision[:8] for s in RERANKERS.values()] == ["233902d2", "f7481e60", "953dc6f6"]


def test_the_whole_pool_is_read_before_the_list_is_cut():
    """The best passage is third in the pool. Cutting first would lose it."""
    assert [c.passage_id for c in _rerank(1.0, k=1)] == ["c"]


def test_the_total_time_includes_reranking():
    config = PipelineConfig.model_validate(
        {
            "id": "x",
            "corpus": "fixture",
            "retrievers": {"bm25": {"impl": "fake", "top_k": 4}},
            "rerank": {"method": "cross_encoder", "top_k": 4, "out_k": 4},
        }
    )

    class SlowScorer(FakeScorer):
        def scores(self, query: str, passages: Sequence[str]) -> list[float]:
            time.sleep(0.02)
            return super().scores(query, passages)

    reranker = CrossEncoderReranker(SlowScorer(), FakeStore(), weight=1)
    pipeline = Pipeline(config, {"bm25": RawRetriever(POOL)}, reranker=reranker)
    found = time_queries(pipeline, [QUERY] * (WARM_UP + 2))
    assert len(found) == 2
    assert all(t["total"] >= t["rerank"] >= 20 for t in found)


def test_a_reranked_pipeline_reads_only_the_top_of_the_list():
    config = PipelineConfig.model_validate(
        {
            "id": "x",
            "corpus": "fixture",
            "retrievers": {"bm25": {"impl": "fake", "top_k": 4}},
            "rerank": {"method": "cross_encoder", "top_k": 3, "out_k": 3},
        }
    )
    scorer = FakeScorer()
    reranker = CrossEncoderReranker(scorer, FakeStore(), weight=1)
    pipeline = Pipeline(config, {"bm25": RawRetriever(POOL)}, reranker=reranker)
    found = pipeline.run(QUERY)
    assert [c.passage_id for c in found.candidates] == ["c", "b", "a"]
    assert scorer.queries == ["fin flutter"]
    assert "rerank" in found.timings_ms


def test_a_built_pipeline_records_which_texts_the_reranker_read(monkeypatch: pytest.MonkeyPatch):
    opened: list[Path] = []

    class Store(FakeStore):
        meta = _meta(7)

        def __init__(self, path: Path) -> None:
            opened.append(path)

    monkeypatch.setattr(factory, "BM25Retriever", FakeBM25)
    monkeypatch.setattr(factory, "PassageStore", Store)
    monkeypatch.setattr(factory, "CrossEncoderScorer", lambda *_, **__: FakeScorer())
    config = PipelineConfig.model_validate(
        {
            "id": "x",
            "corpus": "stella",
            "retrievers": {"bm25": {"impl": "pyserini_bm25", "top_k": 50}},
            "rerank": _config(PARAMS).model_dump(),
        }
    )
    _, metas = factory.build_pipeline(config, Path("/ix"))
    assert opened == [Path("/ix/passages-stella")]
    assert metas["passages"] == Store.meta
    assert set(metas) == {"bm25", "passages"}
