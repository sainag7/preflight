"""The NASA technical standards we index, picked by hand and pinned.

`robots.txt` on standards.nasa.gov closes its search, so there is a list here instead of a crawler.
Each PDF is pinned by its SHA-256: when NASA replaces one, the build stops until someone has read
the new version's release statement and updated this list.
"""

from __future__ import annotations

import hashlib
import html
import re
import urllib.parse
from dataclasses import dataclass
from datetime import date

from preflight.schemas import Document

SITE = "https://standards.nasa.gov"
# What a standard's own page says when anyone may read it.
PAGE_RELEASE = "Standard is cleared for public accessibility on the internet"
# The rule approved in docs/RECON.md, section 6: the PDF itself must say this too.
PDF_RELEASE = re.compile(r"approved for public release\W+distribution is unlimited", re.IGNORECASE)
SCOPE = re.compile(r'field--name-field-document-scope.*?field__item">(.*?)</div>', re.DOTALL)


@dataclass(frozen=True)
class Standard:
    number: str
    title: str
    # As printed on the PDF, which can be older than the version its page names.
    version: str
    approved: date
    slug: str
    pdf: str
    sha256: str
    note: str | None = None

    @property
    def doc_id(self) -> str:
        return f"std-{self.number}"

    @property
    def page_url(self) -> str:
        return f"{SITE}/standard/NASA/{self.slug}"

    @property
    def pdf_url(self) -> str:
        return SITE + urllib.parse.quote(self.pdf)


FILES = "/sites/default/files/standards/NASA"
STANDARDS = (
    Standard(
        "NASA-STD-4003",
        "Electrical Bonding for NASA Launch Vehicles, Spacecraft, Payloads, and Flight Equipment",
        "A w/Change 1",
        date(2013, 2, 5),
        "NASA-STD-4003",
        "/system/files/tmp/NASA-STD-4003A_w-Change 1 - Revalidated 03-13-2026.pdf",
        "5c5271413bd05f611828e1d5c0eb78c986e32c8df13e864955694e363dc4b14b",
    ),
    Standard(
        "NASA-STD-5001",
        "Structural Design and Test Factors of Safety for Spaceflight Hardware",
        "B w/Change 3",
        date(2014, 8, 6),
        "NASA-STD-5001",
        f"{FILES}/B-w/CHANGE-3/3/2022-10-24-NASA-STD-5001B-w-Change-3-Approved.pdf",
        "f4d15692f1181ee1b9d47f3394bb2a7f79b707e98cdba6d5bf523e8e4cfb6bb5",
    ),
    Standard(
        "NASA-STD-5019",
        "Fracture Control Requirements for Spaceflight Hardware",
        "A w/Change 4",
        date(2024, 7, 29),
        "NASA-STD-5019",
        f"{FILES}/w/CHANGE-4/4/NASA-STD-5019A-w-Change-4-Revalidated-2025-09-05.pdf",
        "f4c6a66868d02f2575b8b815a92825d2a4d29907feaf408bb93ba880a5f20fab",
    ),
    Standard(
        "NASA-STD-5020",
        "Requirements for Threaded Fastening Systems in Spaceflight Hardware",
        "B",
        date(2021, 8, 6),
        "NASA-STD-5020",
        "/system/files/tmp/NASA-STD-5020B Revalidated 1-5-2026.pdf",
        "7718f257391e796a24e93d737a59dd5e4897f679e55477877f1ba8635411fa55",
    ),
    Standard(
        "NASA-STD-6016",
        "Standard Materials and Processes Requirements for Spacecraft",
        "C w/Change 1",
        date(2023, 11, 15),
        "NASA-STD-6016",
        f"{FILES}/C-w/Change-1/1/2023-11-15-NASA-STD-6016C-w-Chg-1-Final_0.pdf",
        "f3e393e5ff10013949fc2c16933b985e5224a483ef6b8a456005c78d9b7e7668",
        note="NASA's page lists Change 2, but the PDF it links to is Change 1.",
    ),
    Standard(
        "NASA-STD-7001",
        "Payload Vibroacoustic Test Criteria",
        "C",
        date(2026, 7, 14),
        "NASA-STD-7001",
        "/system/files/tmp/NASA-STD-7001C  - Final 7-14-2026.pdf",
        "22856e76c5366d59f36d79b7bd0e9916d582d9a988b3b83fe623bcbf0a66759f",
    ),
    Standard(
        "NASA-STD-8739.1",
        "Workmanship Standard for Polymeric Application on Electronic Assemblies",
        "B w/Change 2",
        date(2016, 6, 30),
        "NASA-STD-87391",
        f"{FILES}/B/2/nasa-std-87391B-Change-2.pdf",
        "b2fad7832271f2a36ff316e40f0c4d5fb66719624bbdd58cf07dd6a329a02f20",
    ),
    Standard(
        "NASA-STD-8739.4",
        "Workmanship Standard for Crimping, Interconnecting Cables, Harnesses, and Wiring",
        "A w/Change 4",
        date(2016, 6, 30),
        "NASA-STD-87394",
        f"{FILES}/A/4/nasa-std-87394a_w_change_4_0.pdf",
        "83d2038895dfb4e1ac18fd314ae444ff5fea56e7cc2723649ee3aa8388ecc27d",
    ),
)


def check_file(standard: Standard, body: bytes) -> None:
    if hashlib.sha256(body).hexdigest() != standard.sha256:
        raise ValueError(f"{standard.number}: the PDF is not the version that was reviewed")


def check_page(standard: Standard, page: str) -> None:
    if PAGE_RELEASE not in page:
        raise ValueError(f"{standard.number}: its page no longer says that it is public")


def is_released(pages: list[str]) -> bool:
    """Whether the PDF itself carries the release statement. Without it we use only the scope."""
    return any(PDF_RELEASE.search(" ".join(page.split())) for page in pages)


def scope(page: str) -> str:
    """The summary that NASA publishes on a standard's page."""
    match = SCOPE.search(page)
    if not match:
        raise ValueError("no scope found on the standard's page")
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", match[1])).split())


def to_document(standard: Standard) -> Document:
    return Document(
        doc_id=standard.doc_id,
        source="standard",
        title=standard.title,
        url=standard.page_url,
        date=standard.approved,
        metadata={
            "number": standard.number,
            "version": standard.version,
            "note": standard.note,
            "pdf_url": standard.pdf_url,
        },
    )
