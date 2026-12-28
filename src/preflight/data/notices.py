"""What the pages of a report say about who may use them, and pages that are only paperwork.

NASA's record can say "public use permitted" while the paper itself carries a publisher's notice.
Then we believe the paper. Every rule here errs towards using less.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

Notice = Literal["copyright_notice", "release_limit"]

# Scans misread the sign and the year: "Cop?right @ 2001", "02002, ATK Thiokol" for "(c)2002, ATK".
COPYRIGHT = re.compile(
    r"(copyright|\u00a9)\W{0,8}(\w{1,2}\W+)?[0O]?(19|20)\d\d"
    r"|copyright\W{0,8}((is|are|held|owned|claimed|retained)\s+)*by\b"
    r"|cop[^\w\s]right"
    r"|\b0(19|20)\d\d,?\s+(by\s+)?[A-Z]{2}"
    r"|copyright\s+(owner|holder|clearance|claimed)"
    r"|copyrighted\s+by"
    # The rest of AIAA's notice, for scans where the word "copyright" itself is damaged.
    r"|contact\s+the\s+copyright|held\s+copyright|permissions\s+department"
    r"|published\s+by\b.{0,100}\bwith\s+permission"
    r"|rights\s+(are\s+)?reserved",
    re.IGNORECASE,
)
# "No copyright is asserted" is not here: those papers go on to reserve all other rights (D-028).
GOVERNMENT_WORK = re.compile(
    r"not\s+subject\s+to\s+(U\.?\s?S\.?\s+)?copyright"
    r"|work\s+of\s+the\s+(U\.?\s?S\.?|United\s+States)\s+Government",
    re.IGNORECASE,
)
# In a volume of papers, one paper's statement says nothing about the next one's.
NEARBY = 300
RELEASE_LIMIT = re.compile(
    r"export[\s-]+controlled\s+(information|data|document)"
    r"|(subject\s+to|controlled\s+(by|under)|restricted\s+by)\s+(the\s+)?"
    r"(ITAR|EAR\b|International\s+Traffic\s+in\s+Arms|Export\s+Administration\s+Reg)"
    r"|not\s+(been\s+)?(cleared|approved|intended)?\s*for\s+public\s+release"
    r"|distribution\s+(is\s+)?authorized\s+to\s+(the\s+)?(U\.?\s?S\.?|DoD|department|government)"
    r"|distribution\s+statement\s+[B-FX]\b"
    r"|(cited|reproduced|quoted|distributed)\s*without\s*(the\s*)?(prior\s*|written\s*|express\s*)*"
    r"permission"
    r"|limited\s+rights\s+(notice|legend|data)|SBIR\s+rights\s+(notice|legend|data)",
    re.IGNORECASE,
)
# Release forms and catalog pages bound in with a report. They hold staff's contact details.
PAPERWORK = re.compile(
    r"standard\s+form\s+298|report\s+documentation\s+page|NF[\s-]?1676"
    r"|document\s+availability\s+authorization|routing\s+(and\s+transmittal\s+)?slip"
    r"|NASA\s+STI\s+(program|help\s+desk)|NASA\s+(access|STI)\s+help\s+desk"
    r"|scientific\s+and\s+technical\s+information\s+\(STI\)\s+program\s+office",
    re.IGNORECASE,
)
EMAIL = re.compile(r"[\w.+-]+\s?@\s?[\w-]+(\.[\w-]+)+")
PHONE = re.compile(r"\(\d{3}\)\s*\d{3}[-.\s]\d{4}\b|\b\d{3}[-.]\d{3}[-.]\d{4}\b")


def find_notice(pages: Sequence[str]) -> Notice | None:
    """Looks at every page: volumes print notices on the first page of each paper."""
    text = " ".join(" ".join(page.split()) for page in pages)
    if RELEASE_LIMIT.search(text):
        return "release_limit"
    for found in COPYRIGHT.finditer(text):
        around = text[max(0, found.start() - NEARBY) : found.end() + NEARBY]
        if not GOVERNMENT_WORK.search(around):
            return "copyright_notice"
    return None


def without_paperwork(pages: Sequence[str]) -> list[str]:
    """Blank instead of removed, so the pages after them keep their numbers."""
    return ["" if PAPERWORK.search(" ".join(page.split())) else page for page in pages]


def without_contacts(text: str) -> str:
    """NASA published these addresses, but nobody needs them in a search result."""
    return PHONE.sub("[phone]", EMAIL.sub("[email]", text))
