from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from preflight.index.dense import DenseRetriever, shortlist
from preflight.index.vectors import build_vectors
from preflight.interfaces import Retriever
from preflight.retrieve.checks import check_ranking
from preflight.schemas import DatasetRef, Passage, Query
from tests.fakes import HashEmbedder

WORDS = ["fin", "nose", "bay", "motor", "igniter", "chute", "rail", "wiring", "soak", "flutter"]


def _corpus(n: int) -> list[Passage]:
    rng = np.random.default_rng(0)
    # Few distinct words and short texts, so many passages are identical and tie exactly.
    texts = [" ".join(rng.choice(WORDS, size=2)) for _ in range(n)]
    ids = rng.permutation(n)
    return [
        Passage(passage_id=f"d/{i:04d}_0.txt", doc_id=f"d/{i:04d}", text=t, source="stella")
        for i, t in zip(ids, texts, strict=True)
    ]


CORPUS = _corpus(500)
QUERIES = [Query(query_id=f"q{i}", text=f"{w} motor", qtype="user") for i, w in enumerate(WORDS)]


@pytest.fixture(scope="module")
def index_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("dense") / "ix"
    dataset = DatasetRef(
        name="fixture", revision="fixture-v1", n_passages=500, is_full_corpus=False
    )
    build_vectors(CORPUS, path, dataset, HashEmbedder(), params={}, versions="1", shard_size=64)
    return path


@pytest.fixture(scope="module")
def dense(index_dir: Path) -> DenseRetriever:
    return DenseRetriever(index_dir, "fake", HashEmbedder())


@pytest.mark.parametrize("k", [1, 3, 10, 100, 500, 900])
def test_matches_sorting_every_passage(dense: DenseRetriever, k: int):
    assert isinstance(dense, Retriever)
    stored = HashEmbedder().embed_passages([p.text for p in CORPUS]).astype(np.float16)
    for query, found in zip(QUERIES, dense.search_batch(QUERIES, k), strict=True):
        vector = HashEmbedder().embed_queries([query.text])[0].astype(np.float64)
        scores = np.round(stored.astype(np.float64) @ vector, 9)
        everything = sorted(
            zip(scores, CORPUS, strict=True), key=lambda x: (-x[0], x[1].passage_id)
        )
        assert [c.passage_id for c in found] == [p.passage_id for _, p in everything[:k]]
        check_ranking("dense", found, k)


def test_one_query_gives_the_same_list_as_a_batch(dense: DenseRetriever):
    assert [dense.search(q, 20) for q in QUERIES] == dense.search_batch(QUERIES, 20)
    assert dense.search_batch([], 20) == []


def test_the_shortlist_keeps_every_tie_at_the_cut():
    blocks = [np.array([[1.0, 0.0]] * 5, dtype=np.float16) for _ in range(3)]
    (rows,) = shortlist(blocks, np.array([[1.0, 0.0]], dtype=np.float32), k=2)
    assert sorted(rows) == list(range(15))


def test_an_index_from_another_model_is_refused(index_dir: Path):
    other = HashEmbedder()
    other.model_id = "fake@2"
    with pytest.raises(ValueError, match="built with fake@1, not fake@2"):
        DenseRetriever(index_dir, "fake", other)
