"""From records and PDFs to passages: rights are respected and every fallback is counted."""

from __future__ import annotations

from pathlib import Path

import pytest

from preflight.data.product import (
    build_ntrs,
    build_standards,
    ntrs_passages,
    parse_report,
)
from preflight.data.standards import STANDARDS, check_file, check_page, is_released, scope
from tests.pdf import write_pdf
from tests.unit.test_ntrs import record

pytest.importorskip("pypdfium2")

PROSE = ["The load on the bolt is carried by the joint and the plate.", "It was tested in the lab."]
BODY = PROSE * 12
RELEASE = "APPROVED FOR PUBLIC RELEASE - DISTRIBUTION IS UNLIMITED"
PAGE = (
    "<b>Internet Public</b> -- Standard is cleared for public accessibility on the internet."
    '<div class="field--name-field-document-scope x"><div class="field__item">Covers &amp; '
    "limits <i>bolts</i>.</div></div>"
)


def test_every_pdf_outcome(tmp_path: Path) -> None:
    good = write_pdf(tmp_path / "good.pdf", [BODY])
    noticed = write_pdf(tmp_path / "noticed.pdf", [BODY, BODY, BODY, BODY, ["Copyright 2004 by X"]])
    scan = write_pdf(tmp_path / "scan.pdf", [["12 34"]])
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"nope")
    paths = [good, noticed, scan, broken, tmp_path / "none.pdf"]
    parsed = [parse_report(p) for p in paths]
    assert [p.status for p in parsed] == [
        "ok",
        "copyright_notice",
        "unreadable",
        "unreadable",
        "missing",
    ]
    assert [bool(p.chunks) for p in parsed] == [True, False, False, False, False]


def test_the_ntrs_build_uses_only_what_each_record_allows(tmp_path: Path) -> None:
    for n in (1, 2, 3, 4):
        write_pdf(tmp_path / f"{n}.pdf", [BODY])
    records = [
        record(id=1, title="Allowed"),
        record(id=2, title="Abstract only", disseminated="METADATA_ONLY"),
        record(id=3, title="Restricted", exportControl__itar="YES"),
        record(id=5, title="No file"),
    ]
    corpus = build_ntrs(records, tmp_path, workers=1)
    assert [d.doc_id for d in corpus.documents] == ["ntrs-1", "ntrs-2", "ntrs-5"]
    sections = {p.doc_id: 0 for p in corpus.passages}
    for p in corpus.passages:
        sections[p.doc_id] += 1
    assert sections["ntrs-1"] > 1
    assert (sections["ntrs-2"], sections["ntrs-5"]) == (1, 1)
    assert corpus.report["allowed_use"] == {"abstract": 1, "full_text": 2, "none": 1}
    assert corpus.report["pdfs"] == {"missing": 1, "ok": 1}
    assert corpus.report["documents_with_full_text"] == 1


def test_a_report_is_found_by_title_and_cited_by_page() -> None:
    from preflight.data.chunk import Chunk

    chunk = Chunk("Text by a.b@nasa.gov.", 12, 13, "4 Tests", ("4", "4"))
    first, second = ntrs_passages(record(id=7), [chunk])
    assert (first.passage_id, first.section) == ("ntrs-7-0", "Abstract")
    assert first.text == "Avionics Reliability. How avionics fail."
    assert (second.passage_id, second.section) == ("ntrs-7-1", None)
    assert (second.locator, second.text) == ("PDF pp. 12 to 13", "Text by [email].")


def test_long_abstracts_are_split_and_keep_the_title() -> None:
    long = " ".join(f"w{n}" for n in range(260))
    parts = [p.text for p in ntrs_passages(record(id=7, abstract=long), [])]
    assert len(parts) == 2
    assert all(p.startswith("Avionics Reliability. ") for p in parts)
    assert " ".join(p.removeprefix("Avionics Reliability. ") for p in parts) == long


def test_standards_are_cited_by_clause_only_if_released(tmp_path: Path) -> None:
    body = ["1. SCOPE", *BODY[:6], "2. TESTS", *BODY[:6], "2.1 Loads", *BODY[:6]]
    released = write_pdf(tmp_path / "a.pdf", [[RELEASE, *body]])
    silent = write_pdf(tmp_path / "b.pdf", [body])
    corpus = build_standards([(STANDARDS[0], PAGE, released), (STANDARDS[1], PAGE, silent)])
    first, second = ([p for p in corpus.passages if p.doc_id == s.doc_id] for s in STANDARDS[:2])
    assert first[0].text.endswith("Covers & limits bolts .")
    assert [p.locator for p in first[1:]] == [
        "clause 1, PDF p. 1",
        "clause 2, PDF p. 1",
        "clause 2.1, PDF p. 1",
    ]
    assert [p.section for p in second] == ["Scope"]
    assert corpus.report["documents_with_full_text"] == 1


def test_a_changed_standard_stops_the_build() -> None:
    with pytest.raises(ValueError, match="not the version"):
        check_file(STANDARDS[0], b"new")
    with pytest.raises(ValueError, match="no longer"):
        check_page(STANDARDS[0], "Restricted")
    check_page(STANDARDS[0], PAGE)
    with pytest.raises(ValueError, match="no scope"):
        scope("<p>nothing</p>")


def test_the_release_statement_may_wrap() -> None:
    assert is_released(["x", "Approved for public release \u2014\r\n distribution is unlimited"])
    assert not is_released(["Approved: 2016", "public release"])


def test_the_list_of_standards_is_consistent() -> None:
    assert len({s.doc_id for s in STANDARDS}) == len(STANDARDS) == 8
    assert all(s.pdf_url.startswith("https://standards.nasa.gov/") for s in STANDARDS)
    # The site's robots.txt closes these.
    assert not any("/search/" in s.pdf_url + s.page_url for s in STANDARDS)


def test_a_passage_without_a_clause_still_has_its_page() -> None:
    from preflight.data.chunk import Chunk
    from preflight.data.product import _clauses

    assert _clauses(Chunk("T", 3, 3, None, None)) == "PDF p. 3"
    assert _clauses(Chunk("T", 3, 4, None, ("4.1", "4.3"))) == "clauses 4.1 to 4.3, PDF pp. 3 to 4"


def test_a_notice_counts_on_the_first_page_and_forms_are_skipped(tmp_path: Path) -> None:
    first = write_pdf(tmp_path / "a.pdf", [["Copyright 2004 by X"], BODY, BODY, BODY, BODY])
    assert parse_report(first).status == "copyright_notice"
    form = ["REPORT DOCUMENTATION PAGE", *BODY]
    chunks = parse_report(write_pdf(tmp_path / "b.pdf", [BODY, form, BODY])).chunks
    assert {c.page for c in chunks} | {c.last_page for c in chunks} == {1, 3}
