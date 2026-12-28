"""Cuts a document into passages that end at sentence boundaries and know where they came from.

Passages are kept near the length of STELLA's, because that is the length our ranking was measured
on. A page or clause goes with each one, so a reader can check it in the original.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from preflight.data.parse import Line
from preflight.data.sections import SKIPPED, Heading, find_headings, matrix_appendices

MAX_WORDS = 120
# A section shorter than this shares a passage with the next one.
MIN_WORDS = 40
# The last sentence is repeated in the next passage if it is at most this long.
OVERLAP_WORDS = 30
# Below this share of letters, a passage is a table of numbers or an equation.
MIN_LETTERS = 0.6
# Old scans can lose their spaces ("thecrushloadcanbe") or keep one letter of each word. Neither can
# be searched or read, and one bad figure page should not cost us the rest of the report.
LONG_WORD = 20
MAX_IN_LONG_WORDS = 0.2
MAX_SINGLE_LETTERS = 0.3

# Not after "Fig.", "e.g." or an initial, which end in a full stop without ending a sentence.
SENTENCE_END = re.compile(
    r"(?<!\bFig\.)(?<!\bFigs\.)(?<!\bEq\.)(?<!\bEqs\.)(?<!\bRef\.)(?<!\bRefs\.)(?<!\bNo\.)"
    r"(?<!\bvs\.)(?<!\bal\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bDr\.)(?<!\b[A-Z]\.)"
    r"(?<=[.!?])\s+(?=[A-Z0-9\[(\u201c\"])"
)
# "a. Load variations", "(1) The service...", "• Stress" each start a new item.
LIST_ITEM = re.compile(r"(?:[\u2022\u25aa\u25cf\uf0b7]|\(?[a-z0-9]{1,2}[.)])\s+\S")


@dataclass(frozen=True)
class Chunk:
    text: str
    page: int
    last_page: int
    section: str | None
    # First and last clause covered; the same when there is only one.
    clauses: tuple[str, str] | None


@dataclass(frozen=True)
class _Unit:
    """A sentence or list item: never cut unless it is longer than a passage."""

    text: str
    page: int
    last_page: int
    section: str | None
    clause: str | None
    starts_section: bool = False

    @property
    def words(self) -> int:
        return len(self.text.split())


def chunk_document(lines: Sequence[Line], *, is_standard: bool = False) -> list[Chunk]:
    """A standard starts at its first clause, which leaves out the change log and preface."""
    headings = find_headings(lines)
    start = 0
    if is_standard:
        start = next((h.index for h in headings if h.clause), 0)
        skipped = matrix_appendices(lines, headings)
        headings = [h for h in headings if h.index not in skipped]
        # Blank instead of removed, so every other line keeps its position.
        lines = [Line(x.page, "") if i in skipped else x for i, x in enumerate(lines)]
    return [c for c in _pack(_units(lines, headings, start)) if _is_prose(c.text)]


def _units(lines: Sequence[Line], headings: Sequence[Heading], start: int) -> Iterator[_Unit]:
    marks = {h.index: h for h in headings if h.index >= start}
    edges = sorted({start, *marks, len(lines)})
    section = clause = None
    for begin, end in itertools.pairwise(edges):
        if heading := marks.get(begin):
            clause = heading.clause
            # A numbered requirement is a clause of the section above it, not a new section.
            if heading.title:
                numbered = clause is not None and not clause.isalpha()
                section = f"{clause} {heading.title}" if numbered else heading.title
        if section and SKIPPED.search(section):
            continue
        first = True
        for page, last_page, text in _sentences([x for x in lines[begin:end] if x.text]):
            yield _Unit(
                text, page, last_page, section, clause, starts_section=first and heading is not None
            )
            first = False


def _sentences(lines: Sequence[Line]) -> Iterator[tuple[int, int, str]]:
    """Joins lines into items, then splits those into sentences, with first and last page."""
    item: list[Line] = []
    for line in lines:
        if item and LIST_ITEM.match(line.text):
            yield from _split(item)
            item = []
        item.append(line)
    if item:
        yield from _split(item)


def _split(item: Sequence[Line]) -> Iterator[tuple[int, int, str]]:
    # Every word keeps its page, because text without full stops can run on for several pages.
    words = [(word, line.page) for line in item for word in line.text.split()]
    text = " ".join(word for word, _ in words)
    begin = 0
    for end in [m.start() for m in SENTENCE_END.finditer(text)] + [len(text)]:
        size = len(text[begin:end].split())
        sentence, words = words[:size], words[size:]
        for i in range(0, size, MAX_WORDS):
            part = sentence[i : i + MAX_WORDS]
            yield part[0][1], part[-1][1], " ".join(word for word, _ in part)
        begin = end + 1


def _pack(units: Iterator[_Unit]) -> Iterator[Chunk]:
    held: list[_Unit] = []
    # How many of `held` were already in the passage before.
    repeated = 0
    for unit in units:
        size = sum(u.words for u in held)
        new_section = unit.starts_section and size >= MIN_WORDS
        if held and (new_section or size + unit.words > MAX_WORDS):
            if len(held) > repeated:
                yield _to_chunk(held, repeated)
            last = held[-1]
            overlap = (
                not unit.starts_section
                and last.words <= OVERLAP_WORDS
                and last.words + unit.words <= MAX_WORDS
            )
            held = [last] if overlap else []
            repeated = len(held)
        held.append(unit)
    if len(held) > repeated:
        yield _to_chunk(held, repeated)


def _to_chunk(units: Sequence[_Unit], repeated: int) -> Chunk:
    clauses = [u.clause for u in units if u.clause]
    return Chunk(
        text=" ".join(u.text for u in units),
        # A sentence repeated from the passage before would send readers a page too early.
        page=units[repeated].page,
        last_page=units[-1].last_page,
        section=units[0].section,
        clauses=(clauses[0], clauses[-1]) if clauses else None,
    )


def _is_prose(text: str) -> bool:
    tokens = text.split()
    solid = "".join(tokens)
    if len(tokens) < 5 or sum(map(str.isalpha, solid)) / len(solid) < MIN_LETTERS:
        return False
    words = re.findall(r"[A-Za-z]+", text)
    long = [w for w in words if len(w) >= LONG_WORD]
    # One long word is a chemical name. Several are lost spaces.
    glued = len(long) > 1 and sum(map(len, long)) / sum(map(len, words)) > MAX_IN_LONG_WORDS
    singles = sum(len(t) == 1 and t.isalpha() for t in tokens) / len(tokens)
    return not glued and singles <= MAX_SINGLE_LETTERS
