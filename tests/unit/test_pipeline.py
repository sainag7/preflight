from __future__ import annotations

from typing import Any

import pytest

from preflight.config import PipelineConfig
from preflight.interfaces import Fuser, QueryRewriter, Reranker, Retriever, base_name
from preflight.retrieve.pipeline import Pipeline
from preflight.schemas import Candidate, Passage, Query
from tests.fakes import (
    FixedRewriter,
    OverlapRetriever,
    RawRetriever,
    ReverseReranker,
    SumFuser,
)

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
    expected = [c.passage_id for c in plain.candidates[:3]][::-1][:2]
    assert [c.passage_id for c in result.candidates] == expected


def test_blank_and_repeated_rewrites_are_dropped(passages: list[Passage], queries: list[Query]):
    fuser = SumFuser()
    same = f"  {queries[0].text.upper()} "
    Pipeline(
        cfg(rewrite={"method": "fixed"}, fusion=FUSION),
        {"overlap": OverlapRetriever(passages)},
        fuser=fuser,
        rewriter=FixedRewriter(["", "  ", same, "fin flutter", "Fin  Flutter"]),
    ).run(queries[0])
    assert fuser.list_names == ["overlap", "overlap@rw1"]


def test_batch_and_single_runs_rank_identically(passages: list[Passage], queries: list[Query]):
    pipe = Pipeline(
        cfg(
            rewrite={"method": "fixed"},
            fusion=FUSION,
            rerank={"method": "rev", "top_k": 3, "out_k": 3},
        ),
        {"overlap": OverlapRetriever(passages)},
        fuser=SumFuser(),
        rewriter=FixedRewriter(["fin flutter"]),
        reranker=ReverseReranker(),
    )
    batch, single = pipe.run_batch(queries), [pipe.run(q) for q in queries]
    assert [b.query_id for b in batch] == [q.query_id for q in queries]
    assert [b.candidates for b in batch] == [s.candidates for s in single]
    # A share of a batch's time must never be mistaken for a latency.
    assert all(b.timings_ms == {} for b in batch)
    assert all(s.timings_ms["total"] > 0 for s in single)
    assert pipe.run_batch([]) == []


def hits(*pairs: tuple[str, float]) -> list[Candidate]:
    return [Candidate(passage_id=p, score=s) for p, s in pairs]


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        (hits(*((f"p{i}", 9.0 - i) for i in range(6))), "limit is 5"),
        (hits(("a", 2.0), ("a", 1.0)), "duplicate"),
        (hits(("a", 1.0), ("b", 2.0)), "not sorted"),
        (hits(("b", 1.0), ("a", 1.0)), "not sorted"),
    ],
    ids=["too-many", "duplicate", "unsorted", "tie-order"],
)
def test_bad_stage_output_is_rejected(bad: list[Candidate], message: str, queries: list[Query]):
    pipe = Pipeline(cfg(), {"overlap": RawRetriever(bad)})
    with pytest.raises(ValueError, match=message):
        pipe.run(queries[0])
    with pytest.raises(ValueError, match=message):
        pipe.run_batch(queries)


def test_a_reranker_cannot_invent_passages(passages: list[Passage], queries: list[Query]):
    class Inventor:
        def rerank(self, query: Query, candidates: object, k: int) -> list[Candidate]:
            return hits(("made-up", 1.0))

    pipe = Pipeline(
        cfg(rerank={"method": "x", "top_k": 3, "out_k": 1}),
        {"overlap": OverlapRetriever(passages)},
        reranker=Inventor(),
    )
    with pytest.raises(ValueError, match="not given"):
        pipe.run(queries[0])
