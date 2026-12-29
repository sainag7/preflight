"""The rule for how much of an NTRS record may be used. Anything unclear must lose rights."""

from __future__ import annotations

import copy
from datetime import date
from typing import Any

import pytest

from preflight.data import ntrs


def record(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": 20190002742,
        "title": "Avionics  Reliability",
        "abstract": "How avionics\nfail.",
        "stiType": "TECHNICAL_MEMORANDUM",
        "stiTypeDetails": "Technical Memorandum (TM)",
        "distribution": "PUBLIC",
        "disseminated": "DOCUMENT_AND_METADATA",
        "sensitiveInformation": 2,
        "exportControl": {"isExportControl": "NO", "ear": "NO", "itar": "NO"},
        "copyright": {
            "determinationType": "GOV_PUBLIC_USE_PERMITTED",
            "containsThirdPartyMaterial": False,
            "thirdPartyContentCondition": "NOT_SET",
        },
        "center": {"name": "Langley Research Center"},
        "publications": [{"publicationDate": "2019-04-01T00:00:00.0000000+00:00"}],
        "authorAffiliations": [
            {"sequence": 1, "meta": {"author": {"name": "Second, B."}}},
            {"sequence": 0, "meta": {"author": {"name": "First, A."}}},
        ],
        "subjectCategories": ["Avionics"],
        "downloads": [{"draft": False, "links": {"pdf": "/api/citations/1/downloads/a b.pdf"}}],
    }
    base = copy.deepcopy(base)
    for path, value in changes.items():
        *parents, last = path.split("__")
        target = base
        for key in parents:
            target = target[key]
        if value is KeyError:
            del target[last]
        else:
            target[last] = value
    return base


def test_a_fully_cleared_record_gives_full_text() -> None:
    assert ntrs.allowed_use(record()) == "full_text"


@pytest.mark.parametrize(
    "change",
    [
        {"disseminated": "METADATA_ONLY"},
        {"sensitiveInformation": 0},
        {"sensitiveInformation": KeyError},
        {"exportControl__isExportControl": "UNSET"},
        {"exportControl__ear": "UNSET"},
        {"exportControl__itar": KeyError},
        {"exportControl": KeyError},
        {"copyright": KeyError},
        {"copyright__determinationType": "OTHER"},
        {"copyright__determinationType": "GOV_PERMITTED"},
        {"copyright__determinationType": "MAY_INCLUDE_COPYRIGHT_MATERIAL"},
        {"copyright__determinationType": KeyError},
        {"copyright__containsThirdPartyMaterial": True},
        {"copyright__containsThirdPartyMaterial": KeyError},
        {"copyright__thirdPartyContentCondition": "COUNSEL_ADVISED"},
        {"copyright__thirdPartyContentCondition": KeyError},
        {"stiType": "PRESENTATION"},
        {"stiType": "VIDEO"},
        {"downloads": []},
    ],
)
def test_anything_unclear_leaves_only_the_abstract(change: dict[str, Any]) -> None:
    assert ntrs.allowed_use(record(**change)) == "abstract"


@pytest.mark.parametrize(
    "change",
    [
        {"distribution": "LIMITED"},
        {"distribution": KeyError},
        {"exportControl__isExportControl": "YES"},
        {"exportControl__ear": "YES"},
        {"exportControl__itar": "YES"},
        {"cui": {"isCui": True}},
        {"sensitiveInformation": 1},
        {"sensitiveInformation": 3},
    ],
)
def test_restricted_records_are_not_used_at_all(change: dict[str, Any]) -> None:
    assert ntrs.allowed_use(record(**change)) == "none"


def test_a_record_with_two_pdfs_is_ambiguous() -> None:
    links = record()["downloads"] * 2
    assert ntrs.pdf_url(record(downloads=links)) is None
    assert ntrs.pdf_url(record(downloads=[{**links[0], "draft": True}])) is None


def test_document_fields() -> None:
    document = ntrs.to_document(record())
    assert document.doc_id == "ntrs-20190002742"
    assert document.title == "Avionics Reliability"
    assert document.url == "https://ntrs.nasa.gov/citations/20190002742"
    assert document.date == date(2019, 4, 1)
    assert document.metadata["authors"] == ["First, A.", "Second, B."]
    assert document.metadata["pdf_url"].endswith("/downloads/a%20b.pdf")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("How avionics\nfail.", "How avionics fail."),
        ("No abstract available", ""),
        (None, ""),
        ("Loads <i>rise</i> when x < 3 and y > 4", "Loads rise when x < 3 and y > 4"),
    ],
)
def test_abstracts_are_cleaned(raw: str | None, expected: str) -> None:
    assert ntrs.abstract(record(abstract=raw)) == expected


def test_repeats_keep_the_version_we_can_use_most_of() -> None:
    slides = record(id=30, title="Avionics: Reliability", stiType="PRESENTATION")
    paper = record(id=10)
    older = record(id=5)
    other = record(id=20, title="Something else")
    kept = ntrs.drop_repeats([slides, paper, older, other])
    assert [r["id"] for r in kept] == [10, 20]


def test_search_pages_ask_for_public_records_in_a_fixed_order() -> None:
    url = ntrs.search_url("Spacecraft Propulsion And Power", 200)
    for part in ("distribution=PUBLIC", "page.from=200", "sort.field=id", "published.gte=2000"):
        assert part in url


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("Technical Memorandum (TM)", "Technical Memorandum"),
        ("Preprint (Draft being sent to journal)", "Preprint"),
        ("Other - Patent", "Patent"),
        ("Other - Please release this today", None),
        ("Other", None),
        (None, None),
    ],
)
def test_staff_notes_in_the_type_are_never_shown(given: str | None, shown: str | None) -> None:
    assert ntrs.report_type(record(stiTypeDetails=given)) == shown


def by(name: str) -> list[dict[str, Any]]:
    return [{"sequence": 0, "meta": {"author": {"name": name}}}]


def test_the_same_title_by_other_people_is_another_paper() -> None:
    mine = record(id=1, authorAffiliations=by("Doe, Jo"))
    theirs = record(id=2, authorAffiliations=by("Roe, Al"))
    again = record(id=3, authorAffiliations=by("DOE, J."))
    assert [r["id"] for r in ntrs.drop_repeats([mine, theirs, again])] == [2, 3]


def test_the_kept_version_takes_an_abstract_from_a_dropped_one() -> None:
    dropped = record(id=1, abstract="Useful.", stiType="PRESENTATION")
    closed = record(id=2, abstract="Closed, and longer.", exportControl__itar="YES")
    (kept,) = ntrs.drop_repeats([dropped, closed, record(id=3, abstract="")])
    assert (kept["id"], ntrs.abstract(kept)) == (3, "Useful.")


@pytest.mark.parametrize("kind", ["PRESENTATION", "VIDEO", "POSTER"])
def test_slides_posters_and_videos_give_only_their_abstract(kind: str) -> None:
    assert ntrs.allowed_use(record(stiType=kind)) == "abstract"
