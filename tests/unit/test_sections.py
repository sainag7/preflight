"""Clause numbers are what a reader checks, so a wrong one is worse than none."""

from __future__ import annotations

from preflight.data.parse import Line
from preflight.data.sections import find_headings, matrix_appendices


def lines(*texts: str) -> list[Line]:
    return [Line(1, text) for text in texts]


def clauses(*texts: str) -> list[str | None]:
    return [h.clause for h in find_headings(lines(*texts))]


def test_numbers_that_count_up_are_sections() -> None:
    assert clauses("1. SCOPE", "1.1 Purpose", "1.2 Limits", "2. TESTS", "2.1 Loads") == [
        "1",
        "1.1",
        "1.2",
        "2",
        "2.1",
    ]


def test_a_numbered_list_inside_a_section_is_not_sections() -> None:
    found = clauses(
        "1. SCOPE",
        "2. TESTS",
        "2.1 Loads",
        "1. Tighten the bolt",
        "2. Check it",
        "2.2 Heat",
        "3. END",
    )
    assert found == ["1", "2", "2.1", "2.2", "3"]


def test_a_table_row_is_not_a_section() -> None:
    assert clauses("1. SCOPE", "1.1 Purpose", "20.5 Volts", "1.2 Limits") == ["1", "1.1", "1.2"]


def test_the_body_wins_over_the_table_of_contents() -> None:
    found = find_headings(lines("1. SCOPE", "2. TESTS", "1. SCOPE", "This covers", "2. TESTS"))
    assert [h.index for h in found] == [2, 4]


def test_a_missing_heading_does_not_end_the_chain() -> None:
    assert clauses("1. SCOPE", "2. TESTS", "4. LOADS", "4.2 Limits") == ["1", "2", "4", "4.2"]


def test_a_list_inside_an_appendix_does_not_replace_the_appendices() -> None:
    texts = ["1. SCOPE", "2. TESTS", "3. LOADS", "APPENDIX A: FORMS"]
    texts += [f"{n}. ITEM" for n in range(4, 12)] + ["APPENDIX B: REFERENCES", "B.1 Purpose"]
    assert clauses(*texts) == ["1", "2", "3", "A", "B", "B.1"]


def test_a_sentence_about_an_appendix_is_not_a_heading() -> None:
    assert clauses("1. SCOPE", "2. TESTS", "Appendix A and the following") == ["1", "2"]


def test_titles() -> None:
    found = find_headings(
        lines(
            "1. SCOPE",
            "This is text.",
            "1.1 [REQ 1] The part shall hold.",
            "1.2 Curing. The coating shall be cured in",
            "an oven.",
            "1.3 The bolt is tightened until the",
            "washer turns.",
            "1.4 Preload (Supplement to",
            "Section 2)",
        )
    )
    assert [h.title for h in found] == [
        "SCOPE",
        None,
        "Curing",
        None,
        "Preload (Supplement to Section 2)",
    ]


def test_one_numbered_line_proves_nothing() -> None:
    assert clauses("Text", "1. Remove the cover") == []


def test_checklist_appendices_are_found() -> None:
    text = lines(
        "1. SCOPE", "2. TESTS", "APPENDIX A", "COMPLIANCE MATRIX", "2.1 Again", "APPENDIX B", "More"
    )
    assert matrix_appendices(text, find_headings(text)) == {2, 3, 4}
