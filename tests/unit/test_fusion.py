from __future__ import annotations

from collections.abc import Callable

import pytest

from preflight.config import FusionConfig
from preflight.interfaces import Fuser
from preflight.retrieve.checks import check_ranking
from preflight.retrieve.fusion import NormalizedAverageFuser, RRFFuser, make_fuser
from preflight.schemas import Candidate


def _list(**scores: float) -> list[Candidate]:
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [Candidate(passage_id=p, score=s) for p, s in ordered]


BM25 = _list(a=30.0, b=20.0, c=10.0)
DENSE = _list(c=0.9, a=0.8, d=0.5)
EVEN = {"bm25": 1.0, "dense": 1.0}


def _rrf(weights: dict[str, float]) -> RRFFuser:
    return RRFFuser(weights, k=60)


Make = Callable[[dict[str, float]], Fuser]


def _scores(found: list[Candidate]) -> dict[str, float]:
    return {c.passage_id: c.score for c in found}


def test_rrf_by_hand():
    found = RRFFuser(EVEN, k=60).fuse({"bm25": BM25, "dense": DENSE}, 10)
    assert _scores(found) == pytest.approx(
        {
            "a": (1 / 61 + 1 / 62) / 2,
            "c": (1 / 63 + 1 / 61) / 2,
            "b": 1 / 62 / 2,
            "d": 1 / 63 / 2,
        }
    )
    assert [c.passage_id for c in found] == ["a", "c", "b", "d"]


def test_normalized_average_by_hand():
    found = NormalizedAverageFuser({"bm25": 3, "dense": 1}).fuse({"bm25": BM25, "dense": DENSE}, 10)
    # "d" is last in its only list, so it scores 0 and is dropped.
    assert _scores(found) == pytest.approx({"a": 0.75 + 0.25 * 0.75, "b": 0.375, "c": 0.25})


@pytest.mark.parametrize("make", [_rrf, NormalizedAverageFuser])
def test_rules_every_fuser_follows(make: Make):
    fuser = make(EVEN)
    assert isinstance(fuser, Fuser)
    lists = {"bm25": BM25, "dense": DENSE}
    found = fuser.fuse(lists, 10)
    check_ranking("fusion", found, 10, allowed=["a", "b", "c", "d"])
    assert fuser.fuse(lists, 2) == found[:2]
    # The order the lists arrive in, and the size of the weights, change nothing.
    assert fuser.fuse(dict(reversed(lists.items())), 10) == found
    assert make({"bm25": 7, "dense": 7}).fuse(lists, 10) == found
    # Each passage remembers its original scores, for "why this result".
    assert found[0].stage_scores["bm25"] == 30.0


@pytest.mark.parametrize("make", [_rrf, NormalizedAverageFuser])
def test_a_weight_of_zero_leaves_the_other_list_as_it_was(
    make: Make,
):
    found = make({"bm25": 1, "dense": 0}).fuse({"bm25": BM25, "dense": DENSE}, 10)
    expected = ["a", "b", "c"]
    assert [c.passage_id for c in found] == expected[: len(found)]
    assert found[0].passage_id == "a"


def test_empty_and_flat_lists():
    fuser = NormalizedAverageFuser(EVEN)
    assert fuser.fuse({"bm25": [], "dense": []}, 5) == []
    flat = fuser.fuse({"bm25": _list(x=2.0, y=2.0), "dense": []}, 5)
    assert _scores(flat) == {"x": 0.5, "y": 0.5}


def test_rewritten_queries_share_their_retrievers_weight():
    lists = {"bm25": BM25, "bm25@rw1": BM25, "dense": DENSE}
    found = NormalizedAverageFuser(EVEN).fuse(lists, 10)
    assert _scores(found)["b"] == pytest.approx(0.5 * 0.5 * 2)


def test_a_missing_or_misspelled_list_is_an_error():
    with pytest.raises(ValueError, match="dense"):
        _rrf(EVEN).fuse({"bm25": BM25}, 5)
    with pytest.raises(ValueError, match="dnese"):
        _rrf({"bm25": 1, "dnese": 1}).fuse({"bm25": BM25, "dense": DENSE}, 5)


@pytest.mark.parametrize("weights", [{}, {"bm25": 0}, {"bm25": -1, "dense": 2}])
def test_meaningless_weights_are_refused(weights: dict[str, float]):
    with pytest.raises(ValueError, match="weights"):
        _rrf(weights)


def test_fusers_are_built_from_config_with_every_setting():
    lists = {"bm25": BM25, "dense": DENSE}
    uneven = {"bm25": 3.0, "dense": 1.0}
    for method, params, expected in (
        ("rrf", {"weights": uneven, "k": 5}, RRFFuser(uneven, k=5)),
        ("normalized_avg", {"weights": uneven}, NormalizedAverageFuser(uneven)),
    ):
        made = make_fuser(FusionConfig(method=method, top_k=5, params=params))
        assert type(made) is type(expected)
        assert made.fuse(lists, 5) == expected.fuse(lists, 5)
    with pytest.raises(ValueError, match="unknown"):
        make_fuser(FusionConfig(method="borda", top_k=5, params={"weights": EVEN}))


@pytest.mark.parametrize("extra", [{}, {"k": 60, "K": 1}])
def test_the_rrf_constant_must_be_in_the_config(extra: dict[str, int]):
    """A silent default could change without changing the config's hash."""
    with pytest.raises(TypeError):
        make_fuser(FusionConfig(method="rrf", top_k=5, params={"weights": EVEN} | extra))


def test_the_rrf_constant_is_used():
    lists = {"bm25": BM25, "dense": DENSE}
    assert RRFFuser(EVEN, k=1).fuse(lists, 5) != RRFFuser(EVEN, k=60).fuse(lists, 5)
