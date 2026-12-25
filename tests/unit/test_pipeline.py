from __future__ import annotations

from typing import Any

import pytest

from preflight.config import PipelineConfig
from preflight.interfaces import Fuser, QueryRewriter, Reranker, Retriever, base_name
from preflight.retrieve.pipeline import Pipeline
from preflight.schemas import Passage, Query
from tests.fakes import FixedRewriter, OverlapRetriever, ReverseReranker, SumFuser

FUSION = {"method": "sum", "top_k": 5}


def cfg(**kw: Any) -> PipelineConfig:
    base = {
        "id": "t",
        "corpus": "fixture",
        "retrievers": {"overlap": {"impl": "token_overlap", "top_k": 5}},
    }
    return PipelineConfig.model_validate(base | kw)


def test_fakes_satisfy_the_protocols(passages: list[Passage]):
    assert isinstance(OverlapRetriever(passages), Retriever)
    assert isinstance(SumFuser(), Fuser)
    assert isinstance(FixedRewriter([]), QueryRewriter)
    assert isinstance(ReverseReranker(), Reranker)


def test_configured_and_provided_stages_must_match(passages: list[Passage]):
    r = OverlapRetriever(passages)
    with pytest.raises(ValueError, match="config retrievers"):
        Pipeline(cfg(), {"bm25": r})
    with pytest.raises(ValueError, match="rerank"):
        Pipeline(cfg(), {"overlap": r}, reranker=ReverseReranker())
    with pytest.raises(ValueError, match="fusion"):
        Pipeline(cfg(fusion=FUSION), {"overlap": r})


def test_rewrites_are_searched_fused_and_traceable(passages: list[Passage], queries: list[Query]):
    r, fuser = OverlapRetriever(passages), SumFuser()
    pipe = Pipeline(
        cfg(rewrite={"method": "fixed"}, fusion=FUSION),
        {"overlap": r},
        fuser=fuser,
        rewriter=FixedRewriter(["fin flutter", "igniter wiring"]),
    )
    result = pipe.run(queries[0])
    assert fuser.list_names == ["overlap", "overlap@rw1", "overlap@rw2"]
    assert {base_name(n) for n in fuser.list_names} == {"overlap"}
    assert [q.parent_query_id for q in r.seen] == [None, queries[0].query_id, queries[0].query_id]
    assert result.query_id == queries[0].query_id
    assert set(result.timings_ms) == {"rewrite", "overlap", "fusion", "total"}


@pytest.mark.parametrize(
    ("texts", "expected"),
    [(["fin flutter"], ["overlap@rw1"]), ([], ["overlap"])],
    ids=["replaces-original", "empty-rewrite-falls-back"],
)
def test_dropping_the_original_query(
    passages: list[Passage], queries: list[Query], texts: list[str], expected: list[str]
):
    fuser = SumFuser()
    Pipeline(
        cfg(rewrite={"method": "fixed", "keep_original": False}, fusion=FUSION),
        {"overlap": OverlapRetriever(passages)},
        fuser=fuser,
        rewriter=FixedRewriter(texts),
    ).run(queries[0])
    assert fuser.list_names == expected


def test_reranker_sees_top_k_and_the_original_query(passages: list[Passage], queries: list[Query]):
    rr = ReverseReranker()
    plain = Pipeline(cfg(), {"overlap": OverlapRetriever(passages)}).run(queries[0])
    result = Pipeline(
        cfg(rerank={"method": "rev", "top_k": 3, "out_k": 2}),
        {"overlap": OverlapRetriever(passages)},
        reranker=rr,
    ).run(queries[0])
    assert rr.n_seen == 3
    assert rr.query == queries[0]
    assert result.candidates == plain.candidates[:3][::-1][:2]
