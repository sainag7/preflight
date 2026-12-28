from __future__ import annotations

from pathlib import Path

import pytest

from preflight.data.parse import clean_lines, is_readable, read_pdf
from tests.pdf import write_pdf

pytest.importorskip("pypdfium2")


def test_reads_each_page_of_a_real_pdf(tmp_path: Path) -> None:
    path = write_pdf(tmp_path / "a.pdf", [["First page", "second line"], ["Next (page)"]])
    pages = read_pdf(path)
    assert [p.split("\r\n") for p in pages] == [["First page", "second line"], ["Next (page)"]]


def test_a_damaged_file_raises(tmp_path: Path) -> None:
    (tmp_path / "a.pdf").write_bytes(b"not a pdf")
    with pytest.raises(Exception, match="PDF"):
        read_pdf(tmp_path / "a.pdf")


def test_running_headers_go_and_the_text_stays() -> None:
    pages = [f"NASA-STD-1\nPage {n} of 9\nBody text {'abcdefghi'[n]}\n{n}" for n in range(6)]
    assert [x.text for x in clean_lines(pages)] == [f"Body text {c}" for c in "abcdef"]


def test_a_line_repeated_in_the_middle_of_pages_stays() -> None:
    page = "\n".join([*"abcd", "The bolt is tight.", *"efgh"])
    assert sum(x.text == "The bolt is tight." for x in clean_lines([page] * 5)) == 5


def test_contents_rows_go() -> None:
    assert clean_lines(["1. SCOPE.......... 6\nReal text"])[0].text == "Real text"


def test_words_split_across_lines() -> None:
    page = "engineering high high strength strength engi\ufffeneering high\ufffestrength odd\ufffe"
    (line,) = clean_lines([page])
    assert line.text == "engineering high high strength strength engineering high-strength odd-"


def test_pages_are_counted_from_one() -> None:
    assert [x.page for x in clean_lines(["a", "", "b"])] == [1, 3]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("the load on the bolt is in the plane of the joint " * 20, True),
        ("the load on the bolt", False),
        ("xqz wvk plm " * 200, False),
    ],
)
def test_readable_means_enough_english(text: str, expected: bool) -> None:
    assert is_readable(clean_lines([text])) is expected


def test_a_footer_stored_in_the_middle_of_the_text_goes() -> None:
    def page(n: int) -> str:
        body = [f"Line {c}{'xyzuvw'[n]}" for c in "abcdefghij"]
        footer = ["APPROVED FOR PUBLIC RELEASE", f"{n} of 157", "The bolt is tight."]
        return "\n".join(body[:5] + footer + body[5:])

    texts = [x.text for x in clean_lines([page(n) for n in range(6)])]
    assert not any("RELEASE" in t or "157" in t for t in texts)
    assert texts.count("The bolt is tight.") == 6
