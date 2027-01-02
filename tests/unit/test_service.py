"""Grouping, links and labels: what a person sees must match what was found."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pytest

from preflight.api.models import PassageView
from preflight.api.service import SearchService, check_same_corpus, link
from preflight.index.catalog import Catalog, Place, build_catalog
from preflight.index.store import PassageStore, build_store
from preflight.paths import REPO_ROOT
from preflight.schemas import Candidate, DatasetRef, Document, Passage, Query, RetrievalResult
from preflight.trace.store import TraceStore

REPORT = Document(
    doc_id="ntrs-1",
    source="ntrs",
    title="Motor Tests",
    url="https://ntrs.nasa.gov/citations/1",
    date=date(2010, 5, 1),
    metadata={
        "report_type": "Technical Memorandum (TM)",
        "authors": ["A"],
        "pdf_url": "https://x/1.pdf",
    },
)
STANDARD = Document(
    doc_id="std-S",
    source="standard",
    title="Bolts",
    url="https://standards.nasa.gov/s",
    date=date(2020, 1, 1),
    metadata={"number": "NASA-STD-1", "version": "B", "note": "Old", "pdf_url": "https://x/s.pdf"},
)


def passage(document: Document, n: int, text: str, section: str, locator: str | None) -> Passage:
    return Passage(
        passage_id=f"{document.doc_id}-{n}",
        doc_id=document.doc_id,
        text=text,
        source=document.source,
        section=section,
        ordinal=n,
        locator=locator,
    )


PASSAGES = [
    passage(REPORT, 0, "Motor Tests. We fired it.", "Abstract", None),
    *[passage(REPORT, n, f"Body {n}.", "2 Tests", f"PDF p. {n + 10}") for n in range(1, 5)],
    passage(STANDARD, 0, "NASA-STD-1 Bolts. Covers bolts.", "Scope", None),
    passage(STANDARD, 1, "Bolts shall hold.", "4 Loads", "clause 4.1, PDF p. 9"),
]


class Fixed:
    """Returns the given order, with a reader that agrees and a keyword score that doesn't."""

    def __init__(self, ids: Sequence[str]) -> None:
        self.ids = ids

    def run(self, query: Query) -> RetrievalResult:
        n = len(self.ids)
        found = [
            Candidate(
                passage_id=pid,
                score=1 - i / n,
                stage_scores={"bm25": float(i), "rerank": float(n - i)},
            )
            for i, pid in enumerate(self.ids)
        ]
        return RetrievalResult(
            query_id=query.query_id,
            candidates=found,
            timings_ms={"total": 5.0},
            config_id="product",
        )


def make_service(root: Path, ids: Sequence[str], traces: TraceStore | None = None) -> SearchService:
    dataset = DatasetRef(
        name="product", revision="a" * 64, n_passages=len(PASSAGES), is_full_corpus=True
    )
    if not root.joinpath("catalog").exists():
        build_catalog([REPORT, STANDARD], PASSAGES, root / "catalog", dataset)
        build_store(PASSAGES, root / "store", dataset)
    catalog, store = Catalog(root / "catalog"), PassageStore(root / "store")
    return SearchService(Fixed(ids), catalog, store, traces)


def test_one_result_per_document_in_the_order_of_its_best_passage(tmp_path: Path) -> None:
    ids = ["ntrs-1-2", "std-S-1", "ntrs-1-1", "ntrs-1-3", "ntrs-1-4"]
    found = make_service(tmp_path, ids).search("q", 10).results
    assert [r.source.doc_id for r in found] == ["ntrs-1", "std-S"]
    assert [p.passage_id for p in found[0].passages] == ["ntrs-1-2", "ntrs-1-1", "ntrs-1-3"]


def test_k_counts_documents_and_still_collects_their_later_passages(tmp_path: Path) -> None:
    found = make_service(tmp_path, ["ntrs-1-2", "std-S-1", "ntrs-1-1"]).search("q", 1).results
    assert [[p.passage_id for p in r.passages] for r in found] == [["ntrs-1-2", "ntrs-1-1"]]


def test_scores_show_where_each_stage_put_a_passage(tmp_path: Path) -> None:
    found = make_service(tmp_path, ["ntrs-1-2", "std-S-1", "ntrs-1-1"]).search("q", 5).results
    scores = found[0].passages[0].scores
    assert (scores.keyword_rank, scores.reader_rank) == (3, 1)
    assert (scores.keyword, scores.reader, scores.combined) == (0.0, 3.0, 1.0)


def test_links_open_the_cited_page(tmp_path: Path) -> None:
    service = make_service(tmp_path, [])
    assert service.passage("std-S-1").url == "https://x/s.pdf#page=9"
    assert service.passage("ntrs-1-0").url == "https://ntrs.nasa.gov/citations/1"


def test_labels_and_notes(tmp_path: Path) -> None:
    service = make_service(tmp_path, [])
    assert service.passage("std-S-1").source.label == "NASA-STD-1 B"
    assert service.passage("std-S-1").source.note == "Old"
    assert service.passage("ntrs-1-0").source.label == "Technical Memorandum (TM)"


def test_summaries_do_not_repeat_the_title(tmp_path: Path) -> None:
    service = make_service(tmp_path, [])
    assert service.passage("ntrs-1-0").text == "We fired it."
    assert service.passage("std-S-0").text == "Covers bolts."
    assert service.passage("ntrs-1-1").text == "Body 1."


def test_nothing_found_is_an_empty_list(tmp_path: Path) -> None:
    assert make_service(tmp_path, []).search("zzz", 5).results == []


def test_an_unknown_passage_raises(tmp_path: Path) -> None:
    with pytest.raises(KeyError):
        make_service(tmp_path, []).passage("ntrs-9-9")


def test_indexes_from_two_builds_are_refused(tmp_path: Path) -> None:
    service = make_service(tmp_path, [])
    meta = service._catalog.meta
    check_same_corpus({"a": meta, "b": meta})
    with pytest.raises(ValueError, match="different texts"):
        check_same_corpus({"a": meta, "b": meta.model_copy(update={"text_sha256": "b" * 64})})
    other = meta.dataset.model_copy(update={"revision": "b" * 64})
    with pytest.raises(ValueError, match="different corpora"):
        check_same_corpus({"a": meta, "b": meta.model_copy(update={"dataset": other})})


def test_a_catalog_needs_a_document_for_every_passage(tmp_path: Path) -> None:
    dataset = DatasetRef(name="product", revision="a" * 64, n_passages=7, is_full_corpus=True)
    with pytest.raises(ValueError, match="without a document"):
        build_catalog([REPORT], PASSAGES, tmp_path / "c", dataset)
    with pytest.raises(ValueError, match="share an ID"):
        build_catalog([REPORT, REPORT], PASSAGES, tmp_path / "c", dataset)
    with pytest.raises(ValueError, match="expected 7"):
        build_catalog([REPORT, STANDARD], PASSAGES[:3], tmp_path / "c", dataset)
    assert not (tmp_path / "c").exists()


def test_a_range_of_pages_opens_at_the_first() -> None:
    place = Place(
        passage_id="std-S-1",
        doc_id="std-S",
        section=None,
        ordinal=1,
        locator="PDF pp. 9 to 10",
    )
    assert link(STANDARD, place) == "https://x/s.pdf#page=9"


def test_loading_refuses_a_catalog_from_another_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from preflight.api import service as module

    make_service(tmp_path, [])
    (tmp_path / "catalog").rename(tmp_path / "catalog-product")
    (tmp_path / "store").rename(tmp_path / "passages-product")
    meta = Catalog(tmp_path / "catalog-product").meta
    other = meta.model_copy(update={"text_sha256": "b" * 64})
    monkeypatch.setattr(module, "build_pipeline", lambda *_: (Fixed([]), {"bm25": other}))
    with pytest.raises(ValueError, match="different texts"):
        SearchService.load(REPO_ROOT / "configs" / "product.yaml", tmp_path)


def test_an_answer_reads_the_best_passages_of_any_document(tmp_path: Path) -> None:
    ids = ["ntrs-1-1", "ntrs-1-2", "ntrs-1-3", "ntrs-1-4", "std-S-1", "std-S-0"]
    ready = make_service(tmp_path, ids).prepare("q", 5)
    # Four from one report, where the results page shows three at most.
    assert [p.passage_id for p in ready.found.passages] == ids[:5]
    assert ready.found.passages[4].source == "NASA-STD-1 B, Bolts, 4 Loads, clause 4.1, PDF p. 9"
    assert ready.found.confidence == 6.0
    assert ready.views["std-S-1"].url == "https://x/s.pdf#page=9"


def test_asking_for_an_answer_does_not_search_again(tmp_path: Path) -> None:
    service = make_service(tmp_path, ["ntrs-1-1"])
    runs: list[str] = []
    ranker = service._ranker

    class Counting:
        def run(self, query: Query) -> RetrievalResult:
            runs.append(query.text)
            return ranker.run(query)

    service._ranker = Counting()
    service.search("q", 10)
    service.prepare("q", 8)
    service.search("other", 10)
    assert runs == ["q", "other"]


def test_searches_are_traced_without_an_outcome(tmp_path: Path) -> None:
    service = make_service(tmp_path, ["ntrs-1-1", "std-S-1"])
    store = TraceStore(tmp_path / "traces.sqlite")
    service._traces = store
    service.warm_up()
    service.search("bolt loads", 10)
    (trace,) = store
    assert (trace.query, trace.outcome, len(trace.candidates)) == ("bolt loads", None, 2)


def test_a_title_alone_is_neither_a_source_nor_a_reason_for_confidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = make_service(tmp_path, ["ntrs-1-0", "ntrs-1-1", "ntrs-1-2"])
    whole = service.passage

    def bare(passage_id: str) -> PassageView:
        found = whole(passage_id)
        return found.model_copy(update={"text": ""}) if passage_id == "ntrs-1-0" else found

    monkeypatch.setattr(service, "passage", bare)
    ready = service.prepare("q", 2)
    assert [p.passage_id for p in ready.found.passages] == ["ntrs-1-1"]
    # The title scored 3.0, but nobody can answer from it.
    assert ready.found.confidence == 2.0
