"""PDF pages to clean lines: repeated headers gone, words split across lines rejoined.

Only text that the PDF already holds. Nothing here reads images, so a scanned report with no text
layer comes out empty and the build uses its abstract instead.
"""

from __future__ import annotations

import collections
import re
from dataclasses import dataclass
from pathlib import Path

# PDFium marks a hyphen at the end of a line with this character.
LINE_HYPHEN = "\ufffe"
# Headers and footers are looked for only in the first and last few lines of a page.
EDGE_LINES = 4
CONTENTS_ROW = re.compile(r"(\.\s?){5,}\s*\w*$")
WORD = re.compile(r"[A-Za-z]{2,}")
PLAIN_WORDS = "the of and to in is for that was with as are on by be this at from were an or which"
COMMON = frozenset(PLAIN_WORDS.split())
# English prose is above 0.3. Broken font tables and pages of numbers are near zero.
MIN_COMMON_SHARE = 0.15
MIN_WORDS = 200


@dataclass(frozen=True)
class Line:
    page: int  # counted from 1, as a PDF viewer does
    text: str


def read_pdf(path: Path) -> list[str]:
    """The text of each page. Raises if the file can't be read at all."""
    import pypdfium2  # pyright: ignore[reportMissingImports]

    pdf = pypdfium2.PdfDocument(path)
    try:
        return [page.get_textpage().get_text_range() for page in pdf]
    finally:
        pdf.close()


def clean_lines(pages: list[str]) -> list[Line]:
    split = [[" ".join(line.split()) for line in page.splitlines()] for page in pages]
    split = [[line for line in page if line] for page in split]
    repeated, footers = _running_lines(split), _displaced_footers(split)
    words = collections.Counter(
        w.casefold() for page in split for line in page for w in WORD.findall(line)
    )
    out: list[Line] = []
    for number, page in enumerate(split, start=1):
        last = len(page) - 1
        for i, line in enumerate(page):
            at_edge = i < EDGE_LINES or i > last - EDGE_LINES
            shape = _shape(line)
            if (at_edge and shape in repeated) or shape in footers or CONTENTS_ROW.search(line):
                continue
            out.append(Line(number, _join_hyphens(line, words)))
    return out


def is_readable(lines: list[Line]) -> bool:
    """Whether the text layer is English prose, and enough of it to be worth indexing."""
    words = [w.casefold() for line in lines for w in WORD.findall(line.text)]
    share = sum(w in COMMON for w in words) / max(1, len(words))
    return len(words) >= MIN_WORDS and share >= MIN_COMMON_SHARE


def _running_lines(pages: list[list[str]]) -> set[str]:
    """Lines that sit at the edge of many pages: titles, page numbers, release statements."""
    counts = collections.Counter(
        shape
        for page in pages
        for shape in {_shape(line) for line in page[:EDGE_LINES] + page[-EDGE_LINES:]}
    )
    needed = max(3, 0.3 * len(pages))
    return {shape for shape, n in counts.items() if n >= needed}


def _displaced_footers(pages: list[list[str]]) -> set[str]:
    """Footers that the PDF stores in the middle of a page's text.

    Only page counts ("16 of 157") and lines in capitals, on at least a fifth of the pages. Ordinary
    sentences can repeat too, and those stay.
    """
    counts = collections.Counter(shape for page in pages for shape in set(map(_shape, page)))
    return {
        shape
        for shape, n in counts.items()
        if n >= max(5, len(pages) / 5)
        and (re.fullmatch(r"(page )?# of #", shape, re.IGNORECASE) or _in_capitals(shape))
    }


def _in_capitals(shape: str) -> bool:
    return shape.isupper() and len(shape) >= 12


def _shape(line: str) -> str:
    # "Page 3 of 45" and "Page 4 of 45" are the same footer.
    return re.sub(r"\d+", "#", line)


def _join_hyphens(line: str, words: collections.Counter[str]) -> str:
    """Decide between "engi-neering" (one word) and "high-strength" (two, keep the hyphen).

    The document is its own dictionary: a word that it also uses unbroken is one word.
    """

    def fix(match: re.Match[str]) -> str:
        left, right = match[1], match[2]
        whole = (left + right).casefold()
        both_are_words = words[left.casefold()] > 1 and words[right.casefold()] > 1
        keep = "-" if not words[whole] and both_are_words else ""
        return f"{left}{keep}{right}"

    line = re.sub(rf"([A-Za-z]+){LINE_HYPHEN}([A-Za-z]+)", fix, line)
    return line.replace(LINE_HYPHEN, "-")
