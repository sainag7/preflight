"""Finds section and clause numbers in plain lines.

Standards are cited by clause, and the PDF text has no markup for one. A numbered line alone proves
little: "2.0 Uniform Material" may be a table row, and "3. Tighten the bolt" a list item. Real
section numbers count upwards through the whole document, so we keep the longest run that does.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Sequence
from dataclasses import dataclass

from preflight.data.parse import Line

Number = tuple[int, ...]

NUMBERED = re.compile(r"((?:[A-Z]\.)?\d{1,2}(?:\.\d{1,2}){0,5})\.?\s+(?=[A-Z\[])(.+)")
APPENDIX = re.compile(r"APPENDIX\s+([A-Z])\b[\s:.\u2013\u2014-]*(.*)", re.IGNORECASE)
NAMED = re.compile(
    r"(?:[IVX]+\.\s+|\d{1,2}\.?0?\s+)?(abstract|summary|introduction|background|results|discussion|"
    r"results and discussion|conclusions?|concluding remarks|references|bibliography|"
    r"acknowledge?ments?|nomenclature)[:.]?",
    re.IGNORECASE,
)
# Lists of other people's titles match many searches and answer none.
SKIPPED = re.compile(r"references|bibliography|acknowledge?ments?", re.IGNORECASE)
# How many numbers in a row may be missing, because a heading was laid out oddly.
MAX_GAP = 3
FIRST_APPENDIX = 100
# An appendix heading outweighs any numbered list inside that appendix.
APPENDIX_WEIGHT = 50
MAX_TITLE = 90


@dataclass(frozen=True)
class Heading:
    index: int  # position in the list of lines
    clause: str | None  # "4.2.1", or None for a heading without a number
    title: str | None  # None when the number starts a sentence instead of a titled section


def find_headings(lines: Sequence[Line]) -> list[Heading]:
    numbered = [
        Heading(h.index, h.clause, _title(h.title or "", _next_text(lines, h.index)))
        for h in _counting_up(lines)
    ]
    taken = {h.index for h in numbered}
    named = [
        Heading(i, None, line.text.strip(" :."))
        for i, line in enumerate(lines)
        if i not in taken and NAMED.fullmatch(line.text)
    ]
    return sorted(numbered + named, key=lambda h: h.index)


def _title(text: str, next_line: str) -> str | None:
    """The title after a section number, or None if the number starts a requirement."""
    # "10.2.5 Curing. The material shall be..." has its title and text on one line.
    run_in = re.match(r"([A-Z][^.]{2,60})\.\s+\S", text)
    if run_in:
        return run_in[1]
    # "... (Supplement to" / "Section 4.3.1)" is one title on two lines.
    if text.count("(") > text.count(")") and ")" in next_line:
        text = f"{text} {next_line[: next_line.index(')') + 1]}"
        next_line = ""
    unfinished = next_line[:1].islower()
    if text.startswith("[") or " shall " in text or unfinished or len(text) > MAX_TITLE:
        return None
    return None if text.endswith((".", ",", ";")) else text


def _next_text(lines: Sequence[Line], index: int) -> str:
    return lines[index + 1].text if index + 1 < len(lines) else ""


def _counting_up(lines: Sequence[Line]) -> list[Heading]:
    """The longest chain of numbered lines in which each follows from the one before it."""
    found = [c for i, line in enumerate(lines) if (c := _candidate(i, line.text))]
    best: list[int] = []
    before: list[int | None] = []
    for j, (number, _) in enumerate(found):
        weight = APPENDIX_WEIGHT if len(number) == 1 and number[0] >= FIRST_APPENDIX else 1
        length, previous = (weight, None) if _can_start(number) else (0, None)
        for i in range(j):
            # `>=` prefers the latest chain, so the body wins over a table of contents.
            if best[i] and best[i] + weight >= length and _follows(found[i][0], number):
                length, previous = best[i] + weight, i
        best.append(length)
        before.append(previous)
    if not best or max(best) < 2:
        return []
    at: int | None = max(range(len(best)), key=lambda j: (best[j], j))
    chain = []
    while at is not None:
        chain.append(found[at][1])
        at = before[at]
    return chain[::-1]


def _candidate(index: int, text: str) -> tuple[Number, Heading] | None:
    if match := APPENDIX.fullmatch(text):
        letter = match[1].upper()
        # "Appendix A shows the test data" is part of a sentence, not a heading.
        starts_well = not match[2] or match[2][0].isupper()
        if len(text) > MAX_TITLE or text.endswith(".") or not starts_well:
            return None
        title = f"Appendix {letter}: {match[2]}".removesuffix(": ")
        return (FIRST_APPENDIX + ord(letter),), Heading(index, letter, title)
    if match := NUMBERED.fullmatch(text):
        clause = match[1]
        parts = clause.split(".")
        first = FIRST_APPENDIX + ord(parts[0]) if parts[0].isalpha() else int(parts[0])
        number = (first, *map(int, parts[1:]))
        # "1.0" and "1" are the same section.
        while len(number) > 1 and number[-1] == 0:
            number = number[:-1]
        if 0 in number:
            return None
        return number, Heading(index, clause, match[2])
    return None


def _can_start(number: Number) -> bool:
    return all(part <= MAX_GAP for part in number)


def _follows(a: Number, b: Number) -> bool:
    """Whether section `b` could come next after `a`: 4.2.1 -> 4.2.2, 4.3 or 5, or 4.2 -> 4.2.1."""
    if a[0] < FIRST_APPENDIX <= b[0]:
        return True
    shared = 0
    while shared < min(len(a), len(b)) and a[shared] == b[shared]:
        shared += 1
    if shared == len(b):
        return False
    step = b[shared] - (a[shared] if shared < len(a) else 0)
    return 1 <= step <= MAX_GAP and all(part <= MAX_GAP for part in b[shared + 1 :])


def matrix_appendices(lines: Sequence[Line], headings: Sequence[Heading]) -> set[int]:
    """Lines of appendices that repeat every requirement as a checklist.

    Indexing both copies would return each requirement twice, once under the wrong clause.
    """
    starts = [h.index for h in headings if h.clause and h.clause.isalpha()] + [len(lines)]
    skipped: set[int] = set()
    for begin, end in itertools.pairwise(starts):
        opening = " ".join(line.text for line in lines[begin : begin + 8])
        if re.search(r"(compliance|identification) matrix", opening, re.IGNORECASE):
            skipped.update(range(begin, end))
    return skipped
