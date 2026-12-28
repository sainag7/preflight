"""NASA Technical Reports Server records: which ones we may use, and how much of each.

NTRS holds work owned by contractors and publishers next to government work, so every record is
checked by itself. Anything missing or unclear counts against using the full text.

Source: NASA STI Compliance and Distribution Services.
"""

from __future__ import annotations

import re
import urllib.parse
from collections.abc import Iterable
from datetime import date
from typing import Any, Literal

from preflight.schemas import Document

SITE = "https://ntrs.nasa.gov"
# Chosen by Sai for CAT-45 (D-026).
CATEGORIES = ("Launch Vehicles And Launch Operations", "Spacecraft Propulsion And Power")
PUBLISHED_FROM = "2000-01-01"
PAGE_SIZE = 100

Use = Literal["full_text", "abstract", "none"]

# The API sends a position in the list of values that its own specification gives:
# UNSET, OTHER, NONE, LIMITED_RIGHTS, SBIR, TRADE_SECRET, ...
SENSITIVE_UNSET, SENSITIVE_NONE = 0, 2
REUSABLE = {"GOV_PUBLIC_USE_PERMITTED", "PUBLIC_USE_PERMITTED"}
THIRD_PARTY_OK = {"NOT_SET", "ISSUE_RESOLVED"}
OTHER_KINDS = ("Patent", "NASA Tech Brief", "NESC Technical Bulletin", "NASA Fact Sheet")
# Slides are fragments of sentences and videos have no text, so their abstracts say more.
ABSTRACT_ONLY_TYPES = {"PRESENTATION", "VIDEO", "POSTER"}


def search_url(category: str, offset: int) -> str:
    query = {
        "subjectCategory": category,
        "distribution": "PUBLIC",
        "published.gte": PUBLISHED_FROM,
        "page.size": PAGE_SIZE,
        "page.from": offset,
        # A fixed order, or a record could move between pages and be missed.
        "sort.field": "id",
        "sort.order": "asc",
    }
    return f"{SITE}/api/citations/search?{urllib.parse.urlencode(query)}"


def allowed_use(record: dict[str, Any]) -> Use:
    """How much of a record we may index (the rule approved in docs/RECON.md, section 5)."""
    export = record.get("exportControl") or {}
    flags = [export.get(k) for k in ("isExportControl", "ear", "itar")]
    sensitive = record.get("sensitiveInformation")
    if (
        record.get("distribution") != "PUBLIC"
        or "YES" in flags
        or (record.get("cui") or {}).get("isCui")
        or sensitive not in (SENSITIVE_UNSET, SENSITIVE_NONE, None)
    ):
        return "none"
    rights = record.get("copyright") or {}
    if (
        record.get("disseminated") == "DOCUMENT_AND_METADATA"
        and flags == ["NO"] * 3
        and sensitive == SENSITIVE_NONE
        and rights.get("determinationType") in REUSABLE
        and rights.get("containsThirdPartyMaterial") is False
        and rights.get("thirdPartyContentCondition") in THIRD_PARTY_OK
        and record.get("stiType") not in ABSTRACT_ONLY_TYPES
        and pdf_url(record)
    ):
        return "full_text"
    return "abstract"


def pdf_url(record: dict[str, Any]) -> str | None:
    """The record's PDF, or None unless there is exactly one: with several, which is it?"""
    links = [
        d["links"]["pdf"]
        for d in record.get("downloads") or []
        if not d.get("draft") and (d.get("links") or {}).get("pdf")
    ]
    return SITE + urllib.parse.quote(links[0], safe="/%") if len(links) == 1 else None


def report_type(record: dict[str, Any]) -> str | None:
    """A short name for the kind of document, or None.

    "Other" comes with free text, which has held staff's notes to each other, so only known kinds
    from it are passed on. "Preprint (Draft being sent to journal)" becomes "Preprint".
    """
    kind = record.get("stiTypeDetails") or ""
    if kind.startswith("Other"):
        return next((known for known in OTHER_KINDS if kind == f"Other - {known}"), None)
    return re.sub(r"\s*\([^)]*\)", "", kind) or None


def doc_id(record_id: int) -> str:
    # No slash, because this goes into the address of a page.
    return f"ntrs-{record_id}"


def to_document(record: dict[str, Any]) -> Document:
    record_id = record["id"]
    authors = [
        (a.get("meta") or {}).get("author", {}).get("name")
        for a in sorted(record.get("authorAffiliations") or [], key=lambda a: a["sequence"])
    ]
    return Document(
        doc_id=doc_id(record_id),
        source="ntrs",
        title=clean(record["title"]),
        url=f"{SITE}/citations/{record_id}",
        date=published(record),
        metadata={
            "authors": [a for a in authors if a],
            "center": (record.get("center") or {}).get("name"),
            "report_type": report_type(record),
            "subjects": record.get("subjectCategories") or [],
            "pdf_url": pdf_url(record),
        },
    )


def published(record: dict[str, Any]) -> date | None:
    dates = [p.get("publicationDate") for p in record.get("publications") or []]
    found = sorted(date.fromisoformat(d[:10]) for d in dates if d)
    return found[0] if found else None


def abstract(record: dict[str, Any]) -> str:
    # A few abstracts carry HTML tags.
    text = clean(re.sub(r"</?[a-z]+[^<>]*>", " ", record.get("abstract") or ""))
    return "" if text.casefold() in ("no abstract available", "no abstract available.") else text


def clean(text: str) -> str:
    return " ".join(text.split())


def drop_repeats(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """One record per title. The same paper is often filed as a preprint, slides and an abstract.

    Keeps the version we can use most of, then the newest.
    """
    rank = {"full_text": 2, "abstract": 1, "none": 0}
    best: dict[str, dict[str, Any]] = {}
    for record in records:
        key = re.sub(r"\W+", " ", record["title"].casefold()).strip()
        held = best.get(key)
        if held is None or (rank[allowed_use(record)], record["id"]) > (
            rank[allowed_use(held)],
            held["id"],
        ):
            best[key] = record
    return sorted(best.values(), key=lambda r: r["id"])
