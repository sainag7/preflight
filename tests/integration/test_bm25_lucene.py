"""BM25 against real Lucene. Skipped where the `bench` extra or Java 21 is missing, as in CI."""

from __future__ import annotations

import importlib
import shutil
from pathlib import Path

import pytest

from preflight.index import bm25
from preflight.index.bm25 import BM25Retriever, build_index
from preflight.index.java import ensure_java21
from preflight.interfaces import Retriever
from preflight.retrieve.checks import check_ranking
from preflight.schemas import Candidate, DatasetRef, Passage, Query

pytest.importorskip("pyserini")
try:
    ensure_java21()
except RuntimeError as missing:
    pytest.skip(str(missing), allow_module_level=True)


def _dataset(n: int) -> DatasetRef:
    return DatasetRef(name="fixture", revision="fixture-v1", n_passages=n, is_full_corpus=False)


def _passage(pid: str, text: str) -> Passage:
    return Passage(passage_id=pid, doc_id=pid, text=text, source="stella")


def _query(text: str, qid: str = "q") -> Query:
    return Query(query_id=qid, text=text, qtype="user")


def _ids(candidates: list[Candidate]) -> list[str]:
    return [c.passage_id for c in candidates]


@pytest.fixture(scope="module", autouse=True)
def _no_network_in_the_indexer():
    """The indexer is a separate process, which pytest-socket can't block. A dead proxy does."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("https_proxy", "http://127.0.0.1:9")
        patch.setenv("http_proxy", "http://127.0.0.1:9")
        yield


@pytest.fixture(scope="module")
def mini_index(passages: list[Passage], tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("mini") / "ix"
    build_index(passages, path, _dataset(len(passages)), threads=2)
    return path


@pytest.fixture(scope="module")
def mini(mini_index: Path) -> BM25Retriever:
    return BM25Retriever(mini_index, threads=4)


def _duplicates() -> list[Passage]:
    """600 identical passages, more than k + TIE_MARGIN, among others that score differently."""
    out = [_passage(f"dup/{i:04d}_0.txt", "igniter wiring fault") for i in range(600)]
    out += [_passage(f"best/{i}_0.txt", "igniter igniter igniter") for i in range(3)]
    fillers = ("igniter in a long report about recovery wiring", "motor thermal soak data")
    out += [_passage(f"other/{i:04d}_0.txt", fillers[i % 2]) for i in range(400)]
    return out


@pytest.fixture(scope="module")
def duplicate_retrievers(tmp_path_factory: pytest.TempPathFactory) -> list[BM25Retriever]:
    """The same corpus indexed in opposite orders, on one thread and on several."""
    root = tmp_path_factory.mktemp("dups")
    corpus = _duplicates()
    with pytest.MonkeyPatch.context() as patch:
        # Many small files, so that several threads really do interleave.
        patch.setattr(bm25, "SHARD_LINES", 50)
        build_index(corpus, root / "a", _dataset(len(corpus)), threads=1)
        build_index(corpus[::-1], root / "b", _dataset(len(corpus)), threads=6)
    return [BM25Retriever(root / name) for name in ("a", "b")]


def test_fixture_queries_find_their_passage(
    mini: BM25Retriever, queries: list[Query], qrels: dict[str, str]
):
    assert isinstance(mini, Retriever)
    for query in queries:
        if query.qtype == "TCQ":
            assert mini.search(query, 5)[0].passage_id == qrels[query.query_id]


@pytest.mark.parametrize("k", [1, 5, 100, 450, 603, 1000])
def test_ties_do_not_depend_on_how_the_index_was_built(
    duplicate_retrievers: list[BM25Retriever], k: int
):
    first, second = (r.search(_query("igniter wiring"), k) for r in duplicate_retrievers)
    assert first == second
    check_ranking("bm25", first, k)
    # The cut is the head of the full ranking, so the right members of the tie were kept.
    assert first == duplicate_retrievers[0].search(_query("igniter wiring"), 2000)[:k]


def test_the_two_builds_really_store_ties_differently(duplicate_retrievers: list[BM25Retriever]):
    """Without this, the test above could pass on two identical indexes."""

    def stored_order(retriever: BM25Retriever) -> list[str]:
        lucene_query = retriever._query_builder.buildQuery(
            "contents", retriever._analyzer, "igniter wiring"
        )
        top = retriever._searcher.search(lucene_query, 50)
        return list(retriever._scored_docs.fromTopDocs(top, retriever._searcher).docids)

    first, second = (stored_order(r) for r in duplicate_retrievers)
    assert first != second


def test_identical_passages_get_identical_scores(duplicate_retrievers: list[BM25Retriever]):
    found = duplicate_retrievers[1].search(_query("igniter wiring"), 1000)
    assert len({c.score for c in found if c.passage_id.startswith("dup/")}) == 1


def test_agrees_with_anserini_apart_from_its_score_adjustment(
    duplicate_retrievers: list[BM25Retriever], tmp_path: Path
):
    """We bypass Pyserini's searcher, so show that this is still its BM25.

    `SimpleSearcher` is the Java class behind `LuceneSearcher`, whose import needs the network.
    """
    build_index(_duplicates(), tmp_path / "ix", _dataset(1003), threads=2)
    simple_searcher = importlib.import_module("jnius").autoclass(
        "io.anserini.search.SimpleSearcher"
    )
    theirs = simple_searcher(str(tmp_path / "ix" / bm25.LUCENE_DIR)).search("igniter wiring", 1000)
    ours = duplicate_retrievers[0].search(_query("igniter wiring"), 1000)
    assert _ids(ours) == [hit.docid for hit in theirs]
    assert [c.score for c in ours] == pytest.approx([hit.score for hit in theirs], abs=1e-3)
    # If this starts failing, Anserini no longer alters tied scores: simplify bm25.py.
    assert len({hit.score for hit in theirs}) > len({c.score for c in ours})


def test_batch_equals_single_search_in_input_order(mini: BM25Retriever, queries: list[Query]):
    # Repeated IDs with different texts: results must follow position, not ID.
    batch = [q.model_copy(update={"query_id": "same"}) for q in queries * 5]
    assert mini.search_batch(batch, 4) == [mini.search(q, 4) for q in batch]
    assert mini.search_batch([], 4) == []


def test_batches_do_not_leak_java_threads(mini: BM25Retriever):
    java_thread = importlib.import_module("jnius").autoclass("java.lang.Thread")
    mini.search_batch([_query("motor")] * 8, 3)
    before = java_thread.activeCount()
    for _ in range(5):
        mini.search_batch([_query("motor")] * 8, 3)
    assert java_thread.activeCount() <= before


@pytest.fixture(scope="module")
def syntax(tmp_path_factory: pytest.TempPathFactory) -> BM25Retriever:
    path = tmp_path_factory.mktemp("syntax") / "ix"
    corpus = [
        _passage("a", "fin flutter"),
        _passage("b", "motor soak"),
        _passage("c", "title page"),
        _passage("d", "foo:bar"),
    ]
    build_index(corpus, path, _dataset(len(corpus)), threads=1)
    return BM25Retriever(path)


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("fin AND motor", {"a", "b"}),  # as an operator, it would match nothing
        ("fin NOT flutter", {"a"}),
        ("-fin +motor", {"a", "b"}),
        ('"flutter fin"', {"a"}),  # as a phrase, it would match nothing
        ("fin/motor", {"a", "b"}),
        ("title: fin", {"a", "c"}),  # as a field, it would search "title"
        ("mot* fi?", set()),  # as wildcards, they would match a and b
        ('foo:bar (fin [motor TO "', {"a", "b", "d"}),  # unbalanced, a syntax error
        ("foo", set()),  # the analyzer keeps "foo:bar" as one word
        ("\\ ^2 ~ && || {", set()),
    ],
)
def test_query_syntax_is_treated_as_words(syntax: BM25Retriever, text: str, found: set[str]):
    assert set(_ids(syntax.search(_query(text), 10))) == found


@pytest.mark.parametrize("text", ["the and of", "zebra", "?!", " "])
def test_queries_that_match_nothing_return_an_empty_list(mini: BM25Retriever, text: str):
    assert mini.search(_query(text), 10) == []
    assert mini.search_batch([_query(text)], 10) == [[]]


def test_k1_and_b_are_applied_at_query_time(mini_index: Path, mini: BM25Retriever):
    query = _query("avionics bay temperature")
    other = BM25Retriever(mini_index, k1=1.2, b=0.75)
    assert [c.score for c in other.search(query, 5)] != [c.score for c in mini.search(query, 5)]
    explicit = BM25Retriever(mini_index, k1=0.9, b=0.4)
    assert explicit.search(query, 5) == mini.search(query, 5)


def test_an_empty_passage_is_caught_by_the_count_check(passages: list[Passage], tmp_path: Path):
    corpus = [*passages, _passage("blank", "  ")]
    with pytest.raises(ValueError, match="the Lucene index has 6 passages, expected 7"):
        build_index(corpus, tmp_path / "ix", _dataset(7), threads=1)
    assert list(tmp_path.iterdir()) == []


def test_an_indexer_failure_shows_the_java_error(tmp_path: Path):
    with pytest.raises(RuntimeError, match="Invalid collection path"):
        bm25._run_indexer(tmp_path / "missing", tmp_path / "lucene", 1)


def test_opening_checks_the_count_again(mini_index: Path, tmp_path: Path):
    copy = tmp_path / "ix"
    shutil.copytree(mini_index, copy)
    meta = copy / bm25.META_FILE
    meta.write_text(meta.read_text().replace('"n_passages": 6', '"n_passages": 7'))
    with pytest.raises(ValueError, match="has 6 passages, expected 7"):
        BM25Retriever(copy)
