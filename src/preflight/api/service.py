"""Turns ranked passages into sources a person can open.

Kept apart from the web framework, so it can be tested and reused without a server.
"""

from __future__ import annotations

import re
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from preflight.api.models import (
    Health,
    PassageHit,
    PassageView,
    Scores,
    SearchResponse,
    SourceInfo,
    SourceResult,
)
from preflight.config import PipelineConfig
from preflight.data.product import ABSTRACT, SCOPE
from preflight.generate.abstain import confidence
from preflight.generate.answer import Evidence
from preflight.generate.answerer import Found, record, save
from preflight.index.catalog import Catalog, Place
from preflight.index.store import PassageStore
from preflight.paths import INDEX_DIR
from preflight.retrieve.factory import build_pipeline, shared_dataset, store_path
from preflight.schemas import Candidate, Document, IndexMeta, Query, RetrievalResult
from preflight.trace.store import TraceStore

MAX_PASSAGES = 3
PAGE = re.compile(r"\bPDF pp?\. (\d+)")


# Searches kept, so asking for an answer after a search doesn't run the search again.
RECENT = 32


@dataclass(frozen=True)
class Prepared:
    """What an answer needs from the search engine. Safe to hand to another thread."""

    found: Found
    views: dict[str, PassageView]


class Ranker(Protocol):
    def run(self, query: Query) -> RetrievalResult: ...


class Texts(Protocol):
    def texts(self, passage_ids: Sequence[str]) -> list[str]: ...


class SearchService:
    def __init__(
        self,
        ranker: Ranker,
        catalog: Catalog,
        texts: Texts,
        traces: TraceStore | None = None,
        config_id: str = "product",
    ) -> None:
        self._config_id = config_id
        self._ranker = ranker
        self._catalog = catalog
        self._texts = texts
        self._traces = traces
        self._recent: OrderedDict[str, RetrievalResult] = OrderedDict()

    @classmethod
    def load(
        cls,
        config_path: Path,
        index_root: Path = INDEX_DIR,
        traces: TraceStore | None = None,
    ) -> SearchService:
        config = PipelineConfig.from_yaml(config_path)
        pipeline, metas = build_pipeline(config, index_root)
        catalog = Catalog(index_root / f"catalog-{config.corpus}")
        texts = PassageStore(store_path(config.corpus, index_root))
        check_same_corpus({**metas, "catalog": catalog.meta, "texts": texts.meta})
        return cls(pipeline, catalog, texts, traces, config.id)

    def search(self, text: str, k: int) -> SearchResponse:
        result = self._rank(text)
        found = self._group(result.candidates, k)
        trace_id = None
        if self._traces:
            trace = record(self._found(text, result, ()))
            # Without a saved search there is nothing for feedback to be about.
            trace_id = trace.trace_id if save(self._traces, trace) else None
        return SearchResponse(
            query=text,
            results=found,
            timings_ms=result.timings_ms,
            config_id=result.config_id,
            trace_id=trace_id,
        )

    def warm_up(self) -> None:
        """The first search compiles GPU kernels, which no user should have to wait for."""
        self._ranker.run(Query(query_id="warm-up", text="vibration test", qtype="user"))

    def prepare(self, text: str, n: int) -> Prepared:
        """The n best passages for an answer, whichever documents they come from."""
        result = self._rank(text)
        both = [(c, self.passage(c.passage_id)) for c in result.candidates[:n]]
        # A record without a summary has only a title, which can't support anything. It must not
        # count towards the confidence either, or a good title could stand in for a good source.
        both = [(c, v) for c, v in both if v.text]
        top, views = [c for c, _ in both], [v for _, v in both]
        evidence = tuple(
            Evidence(passage_id=v.passage_id, source=cite(v), text=v.text, url=v.url) for v in views
        )
        return Prepared(self._found(text, result, evidence, top), {v.passage_id: v for v in views})

    def _rank(self, text: str) -> RetrievalResult:
        result = self._recent.pop(text, None)
        if result is None:
            result = self._ranker.run(Query(query_id="web", text=text, qtype="user"))
        self._recent[text] = result
        if len(self._recent) > RECENT:
            self._recent.popitem(last=False)
        return result

    def _found(
        self,
        text: str,
        result: RetrievalResult,
        passages: tuple[Evidence, ...],
        top: Sequence[Candidate] = (),
    ) -> Found:
        return Found(
            query=text,
            result=result,
            corpus_revision=self._catalog.meta.dataset.revision,
            passages=passages,
            confidence=confidence(top),
        )

    def passage(self, passage_id: str) -> PassageView:
        """Raises KeyError if there is no such passage."""
        place = self._catalog.place(passage_id)
        document = self._catalog.document(place.doc_id)
        (text,) = self._texts.texts([passage_id])
        return PassageView(
            source=describe(document),
            passage_id=passage_id,
            text=shown_text(document, place, text),
            section=place.section,
            locator=place.locator,
            url=link(document, place),
        )

    def health(self, *, answers: bool) -> Health:
        meta = self._catalog.meta
        return Health(
            status="ok",
            answers=answers,
            config_id=self._config_id,
            documents=meta.params["documents"],
            passages=meta.dataset.n_passages,
            corpus_revision=meta.dataset.revision,
        )

    def _group(self, candidates: Sequence[Candidate], k: int) -> list[SourceResult]:
        """The best k documents, each with its best passages.

        A document ranks where its best passage does. Without grouping, one long report could fill
        the whole page.
        """
        groups: dict[str, list[tuple[Candidate, Place]]] = {}
        for candidate in candidates:
            place = self._catalog.place(candidate.passage_id)
            if place.doc_id not in groups and len(groups) == k:
                continue
            group = groups.setdefault(place.doc_id, [])
            if len(group) < MAX_PASSAGES:
                group.append((candidate, place))
        keyword, reader = (ranks(candidates, stage) for stage in ("bm25", "rerank"))
        out = []
        for doc_id, group in groups.items():
            document = self._catalog.document(doc_id)
            texts = self._texts.texts([c.passage_id for c, _ in group])
            hits = [
                PassageHit(
                    passage_id=c.passage_id,
                    text=shown_text(document, place, text),
                    section=place.section,
                    locator=place.locator,
                    url=link(document, place),
                    scores=Scores(
                        keyword=c.stage_scores["bm25"],
                        keyword_rank=keyword[c.passage_id],
                        reader=c.stage_scores.get("rerank"),
                        reader_rank=reader.get(c.passage_id),
                        combined=c.score,
                    ),
                )
                for (c, place), text in zip(group, texts, strict=True)
            ]
            out.append(SourceResult(source=describe(document), passages=hits))
        return out


def check_same_corpus(metas: dict[str, IndexMeta]) -> None:
    """A catalog from another build would put the wrong title on a passage."""
    shared_dataset(metas)
    if len({m.text_sha256 for m in metas.values()}) != 1:
        raise ValueError("the indexes hold different texts; run scripts.build_product again")


def ranks(candidates: Sequence[Candidate], stage: str) -> dict[str, int]:
    """Each passage's position if this stage alone had decided."""
    scored = [c for c in candidates if stage in c.stage_scores]
    scored.sort(key=lambda c: (-c.stage_scores[stage], c.passage_id))
    return {c.passage_id: n for n, c in enumerate(scored, start=1)}


def describe(document: Document) -> SourceInfo:
    meta = document.metadata
    if document.source == "stella":
        raise ValueError("benchmark passages have no public page to link to")
    if document.source == "standard":
        label = f"{meta['number']} {meta['version']}"
    else:
        label = meta.get("report_type") or "Report"
    return SourceInfo(
        doc_id=document.doc_id,
        source=document.source,
        title=document.title,
        url=document.url or "",
        date=document.date,
        label=label,
        authors=meta.get("authors") or [],
        note=meta.get("note"),
    )


def cite(view: PassageView) -> str:
    """How the models are told where a passage comes from. A standard's number matters to them."""
    parts = [view.source.label, view.source.title, view.section, view.locator]
    return ", ".join(p for p in parts if p)


def link(document: Document, place: Place) -> str:
    pdf = document.metadata.get("pdf_url")
    page = PAGE.search(place.locator or "")
    # Browsers open a PDF at the page named after "#page=".
    return f"{pdf}#page={page[1]}" if pdf and page else document.url or ""


def shown_text(document: Document, place: Place, text: str) -> str:
    """The passage without the title that indexing put in front of a summary."""
    if place.section not in (ABSTRACT, SCOPE):
        return text
    number = document.metadata.get("number")
    title = f"{number} {document.title}" if number else document.title
    return "" if text == title else text.removeprefix(f"{title}.").strip()
