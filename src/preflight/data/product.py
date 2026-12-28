"""Turns downloaded records and PDFs into the documents and passages the app searches.

Runs only on files already on disk. The same files always give the same passages, whose hash becomes
the corpus revision in every index.
"""

from __future__ import annotations

import collections
import re
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from preflight.data import ntrs, standards
from preflight.data.chunk import MAX_WORDS, Chunk, chunk_document
from preflight.data.parse import clean_lines, is_readable, read_pdf
from preflight.schemas import Document, Passage

ABSTRACT, SCOPE = "Abstract", "Scope"

# What happened to a PDF. Everything except "ok" falls back to the abstract.
PdfStatus = Literal["ok", "missing", "unreadable", "copyright_notice"]

# NASA's record can say "public use permitted" while the paper itself carries a publisher's notice.
# Then we believe the paper.
NOTICE = re.compile(
    r"(copyright|\u00a9)\W{0,8}(\w{1,2}\W+)?(19|20)\d\d|all rights reserved", re.IGNORECASE
)
# Printed on papers by government employees, whose work has no copyright in the United States.
GOVERNMENT_WORK = re.compile(
    r"no copyright is asserted|not subject to copyright|"
    r"work of the (U\.?\s?S\.?|United States) Government",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Parsed:
    status: PdfStatus
    chunks: list[Chunk]


def parse_report(path: Path) -> Parsed:
    if not path.exists():
        return Parsed("missing", [])
    try:
        pages = read_pdf(path)
    except Exception:  # pypdfium2 raises its own errors for damaged or locked files
        return Parsed("unreadable", [])
    if has_notice(pages):
        return Parsed("copyright_notice", [])
    lines = clean_lines(pages)
    if not is_readable(lines):
        return Parsed("unreadable", [])
    return Parsed("ok", chunk_document(lines))


def has_notice(pages: Iterable[str]) -> bool:
    text = " ".join(" ".join(page.split()) for page in pages)
    return bool(NOTICE.search(text)) and not GOVERNMENT_WORK.search(text)


def parse_reports(paths: Sequence[Path], workers: int = 4) -> list[Parsed]:
    """In the order given. Separate processes, because reading PDFs is slow and not thread-safe."""
    with ProcessPoolExecutor(workers) as pool:
        return list(pool.map(parse_report, paths, chunksize=8))


def ntrs_passages(record: dict[str, Any], chunks: Sequence[Chunk]) -> list[Passage]:
    doc_id = ntrs.doc_id(record["id"])
    title = ntrs.clean(record["title"])
    passages = _titled(doc_id, title, ntrs.abstract(record), ABSTRACT, "ntrs")
    # Only the page is cited. Headings in reports follow no common style, so we miss many, and a
    # page 20 passage would be labeled "Introduction".
    return passages + [
        Passage(
            passage_id=f"{doc_id}-{n}",
            doc_id=doc_id,
            text=chunk.text,
            source="ntrs",
            ordinal=n,
            locator=f"p. {chunk.page}",
        )
        for n, chunk in enumerate(chunks, start=len(passages))
    ]


def standard_passages(
    standard: standards.Standard, page: str, pages: Sequence[str]
) -> list[Passage]:
    doc_id = standard.doc_id
    title = f"{standard.number} {standard.title}"
    passages = _titled(doc_id, title, standards.scope(page), SCOPE, "standard")
    if not standards.is_released(list(pages)):
        return passages
    for chunk in chunk_document(clean_lines(list(pages)), is_standard=True):
        passages.append(
            Passage(
                passage_id=f"{doc_id}-{len(passages)}",
                doc_id=doc_id,
                text=chunk.text,
                source="standard",
                section=chunk.section,
                ordinal=len(passages),
                locator=_clauses(chunk),
            )
        )
    return passages


def _clauses(chunk: Chunk) -> str:
    if chunk.clauses is None:
        return f"p. {chunk.page}"
    first, last = chunk.clauses
    label = f"clause {first}" if first == last else f"clauses {first} to {last}"
    return f"{label}, p. {chunk.page}"


def _titled(
    doc_id: str, title: str, summary: str, section: str, source: Literal["ntrs", "standard"]
) -> list[Passage]:
    """The title and summary, so a document can be found by either. Long summaries are split, and
    each part repeats the title: "this paper describes..." means little without it.
    """
    words = summary.split()
    parts = [" ".join(words[i : i + MAX_WORDS]) for i in range(0, len(words), MAX_WORDS)] or [""]
    # A few leftover words belong with the part before them.
    if len(parts) > 1 and len(parts[-1].split()) < MAX_WORDS // 4:
        tail = parts.pop()
        parts[-1] = f"{parts[-1]} {tail}"
    return [
        Passage(
            passage_id=f"{doc_id}-{n}",
            doc_id=doc_id,
            text=titled_text(title, part),
            source=source,
            section=section,
            ordinal=n,
        )
        for n, part in enumerate(parts)
    ]


def titled_text(title: str, part: str) -> str:
    return f"{title}. {part}".strip() if part else title


@dataclass(frozen=True)
class Corpus:
    documents: list[Document]
    passages: list[Passage]
    # Counts for docs/DATA.md, so nobody types them by hand.
    report: dict[str, Any]


def build_ntrs(records: Sequence[dict[str, Any]], pdf_dir: Path, workers: int = 4) -> Corpus:
    kept = ntrs.drop_repeats(records)
    uses = collections.Counter(ntrs.allowed_use(r) for r in kept)
    full = [r for r in kept if ntrs.allowed_use(r) == "full_text"]
    parsed = parse_reports([pdf_dir / f"{r['id']}.pdf" for r in full], workers)
    chunks = {r["id"]: p.chunks for r, p in zip(full, parsed, strict=True)}
    documents: list[Document] = []
    passages: list[Passage] = []
    for record in kept:
        if ntrs.allowed_use(record) == "none":
            continue
        documents.append(ntrs.to_document(record))
        passages += ntrs_passages(record, chunks.get(record["id"], []))
    report = {
        "records": len(records),
        "after_dropping_repeats": len(kept),
        "allowed_use": dict(sorted(uses.items())),
        "pdfs": dict(sorted(collections.Counter(p.status for p in parsed).items())),
        "documents": len(documents),
        "documents_with_full_text": sum(p.status == "ok" for p in parsed),
        "passages": len(passages),
    }
    return Corpus(documents, passages, report)


def build_standards(files: Sequence[tuple[standards.Standard, str, Path]]) -> Corpus:
    documents: list[Document] = []
    passages: list[Passage] = []
    full = 0
    for standard, page, path in files:
        found = standard_passages(standard, page, read_pdf(path))
        documents.append(standards.to_document(standard))
        passages += found
        full += any(p.section != SCOPE for p in found)
    report = {
        "documents": len(documents),
        "documents_with_full_text": full,
        "passages": len(passages),
    }
    return Corpus(documents, passages, report)
