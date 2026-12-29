from __future__ import annotations

import pytest

from preflight.data.chunk import MAX_WORDS, chunk_document
from preflight.data.parse import Line


def sentence(word: str, n: int) -> str:
    return " ".join([word.capitalize(), *[word] * (n - 1)]) + "."


def test_passages_end_at_sentences_and_repeat_a_short_last_one() -> None:
    texts = [sentence(w, 25) for w in ("alpha", "bravo", "charlie", "delta", "echo", "foxtrot")]
    chunks = chunk_document([Line(1, " ".join(texts))])
    assert [c.text for c in chunks] == [" ".join(texts[:4]), " ".join(texts[3:])]


def test_every_word_survives_and_no_passage_is_too_long() -> None:
    words = [f"word{chr(97 + n % 26)}{chr(97 + n // 26)}" for n in range(400)]
    chunks = chunk_document([Line(1, " ".join(words))])
    assert all(len(c.text.split()) <= MAX_WORDS for c in chunks)
    assert [w for c in chunks for w in c.text.split()] == words


def test_each_passage_knows_its_page() -> None:
    lines = [Line(3, sentence("alpha", 100)), Line(4, sentence("bravo", 100))]
    assert [(c.page, c.text[:5]) for c in chunk_document(lines)] == [(3, "Alpha"), (4, "Bravo")]


def test_a_sentence_across_two_pages_belongs_to_the_first() -> None:
    lines = [Line(7, "The motor case holds"), Line(8, "the pressure during the burn.")]
    (chunk,) = chunk_document(lines)
    assert chunk.page == 7
    assert chunk.text == "The motor case holds the pressure during the burn."


def test_abbreviations_do_not_end_a_sentence() -> None:
    text = sentence("alpha", 90) + " See Fig. 3 of the report by A. Smith et al. for bolt loads."
    chunks = chunk_document([Line(1, text + " " + sentence("bravo", 60))])
    assert any(
        "See Fig. 3 of the report by A. Smith et al. for bolt loads." in c.text for c in chunks
    )


def test_short_clauses_share_a_passage_and_long_ones_do_not() -> None:
    lines = [
        Line(1, "1. SCOPE"),
        Line(1, sentence("alpha", 10)),
        Line(1, "1.1 Purpose"),
        Line(1, sentence("bravo", 50)),
        Line(2, "1.2 Limits"),
        Line(2, sentence("charlie", 50)),
    ]
    found = [(c.clauses, c.section, c.page) for c in chunk_document(lines, is_standard=True)]
    assert found == [(("1", "1.1"), "1 SCOPE", 1), (("1.2", "1.2"), "1.2 Limits", 2)]


def test_a_requirement_keeps_its_clause_and_the_title_above_it() -> None:
    lines = [
        Line(1, "1. TESTS"),
        Line(1, sentence("alpha", 50)),
        Line(1, "1.1 [REQ 1] The part shall hold the load."),
        Line(1, sentence("bravo", 50)),
    ]
    last = chunk_document(lines, is_standard=True)[-1]
    assert (last.clauses, last.section) == (("1.1", "1.1"), "1 TESTS")


def test_reference_lists_and_number_tables_are_left_out() -> None:
    lines = [
        Line(1, "Introduction"),
        Line(1, sentence("alpha", 60)),
        Line(2, "1.0 2.0 3.0 4.0 5.0 6.0 7.0 8.0"),
        Line(3, "References"),
        Line(3, sentence("bravo", 60)),
    ]
    assert not any("bravo" in c.text for c in chunk_document(lines))
    numbers = [Line(1, " ".join(str(n) for n in range(80)))]
    assert chunk_document(numbers) == []


def test_a_standard_starts_at_its_first_clause_and_skips_the_checklist() -> None:
    lines = [
        Line(1, sentence("preface", 60)),
        Line(2, "1. SCOPE"),
        Line(2, sentence("alpha", 60)),
        Line(2, "2. TESTS"),
        Line(2, sentence("bravo", 60)),
        Line(3, "APPENDIX A"),
        Line(3, "REQUIREMENTS COMPLIANCE MATRIX"),
        Line(3, sentence("again", 60)),
    ]
    text = " ".join(c.text for c in chunk_document(lines, is_standard=True))
    assert "Alpha" in text
    assert "Bravo" in text
    assert "Preface" not in text
    assert "Again" not in text


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("The crush load can be estimated for this case by summing six contributions.", True),
        (
            "Hydroxyterminatedpolybutadiene binds the propellant grain in most such motors.",
            True,
        ),
        (
            "Thecrushloadcanbeestimated forthiscaseasbefore,by summingupthecontribution of 6.",
            False,
        ),
        ("I o o L t = the thrust - A a i of the o m n vehicle", False),
        ("The gas flow a = b + c is steady across the nozzle throat.", True),
    ],
)
def test_text_with_lost_spaces_or_letters_is_dropped(text: str, kept: bool) -> None:
    assert bool(chunk_document([Line(1, text)])) is kept


def test_text_without_full_stops_keeps_the_page_of_each_part() -> None:
    lines = [Line(n, " ".join(f"word{c}" for c in "abcdefgh" * 15)) for n in (3, 4, 5)]
    assert [(c.page, c.last_page) for c in chunk_document(lines)] == [(3, 3), (4, 4), (5, 5)]


def test_a_repeated_sentence_does_not_set_the_page() -> None:
    long = "Then " + "and so on " * 35 + "it ends."
    lines = [Line(7, long), Line(7, "This short one is repeated."), Line(8, long)]
    first, second = chunk_document(lines)
    assert second.text.startswith("This short one is repeated.")
    assert (first.page, first.last_page, second.page, second.last_page) == (7, 7, 8, 8)


def test_a_passage_across_two_pages_names_both() -> None:
    lines = [Line(1, "The first part of a sentence"), Line(2, "goes on over the page.")]
    (chunk,) = chunk_document(lines)
    assert (chunk.page, chunk.last_page) == (1, 2)


def test_the_first_page_is_where_the_passage_starts() -> None:
    lines = [Line(4, "It starts on this page."), Line(5, "It ends on the next one.")]
    (chunk,) = chunk_document(lines)
    assert (chunk.page, chunk.last_page) == (4, 5)
