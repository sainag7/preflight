from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from preflight.data.stella import (
    DOCUMENT_COPIES,
    dataset_ref,
    iter_dev_corpus,
    iter_passages,
    load_qrels,
    load_queries,
)
from preflight.schemas import STELLA_PASSAGES, STELLA_REVISION, Passage
from scripts.download_stella import SHA256, ensure_files, verify_files

REPO = Path(__file__).resolve().parents[2]
MINI = REPO / "tests" / "fixtures" / "stella_mini"

# The three labelled passages and the one distractor that seed 0 picks.
PINNED_SAMPLE = [
    "engineering/90001_0.txt",
    "engineering/90002_0.txt",
    "aeronautics/90004_0.txt",
    "aeronautics/90004_1.txt",
]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """An editable copy of the fixture corpus."""
    return Path(shutil.copytree(MINI, tmp_path / "stella"))


def append(path: Path, line: str) -> None:
    with path.open("a") as f:
        f.write(line + "\n")


def edit_first(path: Path, change: Callable[[dict[str, Any]], object]) -> None:
    first, rest = path.read_text().split("\n", 1)
    row = json.loads(first)
    change(row)
    path.write_text(json.dumps(row) + "\n" + rest)


def ids(passages: list[Passage]) -> list[str]:
    return [p.passage_id for p in passages]


# --- passages


def test_passages_keep_file_order_and_split_the_id():
    found = list(iter_passages(MINI))
    rows = [json.loads(line) for line in (MINI / "corpus.jsonl").open()]
    assert [(p.passage_id, p.text) for p in found] == [(r["_id"], r["text"]) for r in rows]
    # The category may itself contain an underscore.
    space = found[3]
    assert (space.passage_id, space.doc_id, space.ordinal, space.source) == (
        "space_sciences/90003_0.txt",
        "space_sciences/90003",
        0,
        "stella",
    )


def test_passages_are_streamed(root: Path):
    append(root / "corpus.jsonl", "not json")
    # The bad last line is only reached if we ask for it.
    assert next(iter_passages(root)).passage_id == "engineering/90001_0.txt"


def test_a_repeated_passage_is_found_anywhere_in_the_file(root: Path):
    append(
        root / "corpus.jsonl", '{"_id": "engineering/90001_0.txt", "title": "", "text": "other"}'
    )
    with pytest.raises(ValueError, match=r"corpus\.jsonl:7: duplicate passage"):
        list(iter_passages(root))


def test_the_same_number_in_another_document_is_not_a_duplicate(root: Path):
    append(root / "corpus.jsonl", '{"_id": "aeronautics/90001_0.txt", "title": "", "text": "x"}')
    assert len(list(iter_passages(root))) == 7


@pytest.mark.parametrize(
    "line",
    [
        "",
        "[]",
        '{"_id": "engineering/9_1.txt", "title": "", "text": "cut o',
        '{"title": "", "text": "x"}',
        '{"_id": "engineering/9_1.txt", "title": ""}',
        '{"_id": "engineering/9_1.txt", "title": "", "text": "  "}',
        '{"_id": "engineering/9_1.txt", "title": "", "text": null}',
        '{"_id": "engineering/9_1.txt", "text": "x"}',
        '{"_id": "engineering/9_1.txt", "title": "Not empty", "text": "x"}',
        '{"_id": "engineering/9.txt", "title": "", "text": "x"}',
        '{"_id": "engineering/9_1", "title": "", "text": "x"}',
        '{"_id": "engineering/9_01.txt", "title": "", "text": "x"}',
        '{"_id": "engineering/9_99999999999.txt", "title": "", "text": "x"}',
        '{"_id": "9_1.txt", "title": "", "text": "x"}',
    ],
)
def test_a_malformed_passage_raises_with_its_line(root: Path, line: str):
    append(root / "corpus.jsonl", line)
    with pytest.raises(ValueError, match=r"corpus\.jsonl:7: "):
        list(iter_passages(root))


# --- queries and labels


def test_queries_are_tied_to_their_relevant_passage():
    queries = load_queries(MINI)
    rows = [json.loads(line) for line in (MINI / "queries_en.jsonl").open()]
    assert [q.query_id for q in queries] == [r["_id"] for r in rows]
    q = queries[2]
    assert q.text == "Does fin thickness or sweep angle raise flutter speed more?"
    assert (q.query_id, q.qtype, q.intent) == ("TCQ_90004_1", "TCQ", "Comparison / Trade-off")
    assert (q.group_id, q.source_doc_id) == ("aeronautics/90004_1.txt", "aeronautics/90004")
    # The TAQ query for the same passage joins the same group.
    assert (queries[5].qtype, queries[5].group_id) == ("TAQ", q.group_id)


def test_qrels_keep_file_order():
    qrels = load_qrels(MINI)
    assert len(qrels) == 6
    first = qrels[0]
    assert (first.query_id, first.passage_id, first.relevance) == (
        "TCQ_90001_0",
        "engineering/90001_0.txt",
        1,
    )


@pytest.mark.parametrize(
    ("label", "message"),
    [
        ("TCQ_90001_0\taeronautics/90004_0.txt\t1", "more than one relevant"),
        ("TCQ_90001_0\tengineering/90001_0.txt\t1", "duplicate label"),
        ("TCQ_1_1\tengineering/90001_0.txt\t1", "not in"),
        ("TCQ_90001_0\tengineering/90001_0.txt", "expected query ID"),
        ("TCQ_90001_0\tengineering/90001_1.txt\t-1", "expected query ID"),
        ("TCQ_90001_0\tnonsense\t1", "malformed passage ID"),
        ("", "expected query ID"),
    ],
)
def test_a_bad_label_raises(root: Path, label: str, message: str):
    append(root / "qrels" / "test.tsv", label)
    with pytest.raises(ValueError, match=message):
        load_queries(root)


def test_a_label_of_zero_is_not_a_relevant_passage(root: Path):
    append(root / "qrels" / "test.tsv", "TCQ_90001_0\taeronautics/90004_0.txt\t0")
    assert load_queries(root)[0].group_id == "engineering/90001_0.txt"


def test_a_query_without_a_relevant_passage_raises(root: Path):
    path = root / "qrels" / "test.tsv"
    path.write_text(path.read_text().replace("TCQ_90002_0\tengineering/90002_0.txt\t1\n", ""))
    with pytest.raises(ValueError, match="'TCQ_90002_0' has no relevant passage"):
        load_queries(root)


def test_a_missing_header_does_not_cost_a_label(root: Path):
    path = root / "qrels" / "test.tsv"
    path.write_text(path.read_text().split("\n", 1)[1])
    with pytest.raises(ValueError, match="expected the header"):
        load_qrels(root)


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r.pop("metadata"),
        lambda r: r["metadata"].pop("query_intention"),
        lambda r: r["metadata"].update(query_type="user"),
        lambda r: r.update(text=""),
        lambda r: r.update(_id="TAQ_90001_0"),
    ],
)
def test_a_malformed_or_repeated_query_raises(root: Path, change: Callable[[dict], object]):
    edit_first(root / "queries_en.jsonl", change)
    with pytest.raises(ValueError, match=r"queries_en\.jsonl:\d+: "):
        load_queries(root)


# --- development corpus


@pytest.fixture
def larger(root: Path) -> Path:
    """The fixture plus 100 distractors, so samples have something to choose from."""
    for i in range(100):
        append(
            root / "corpus.jsonl",
            json.dumps({"_id": f"general/{i}_0.txt", "title": "", "text": f"filler {i}"}),
        )
    return root


def test_the_dev_corpus_has_every_labelled_passage_and_the_exact_count(larger: Path):
    sample = ids(list(iter_dev_corpus(larger, n_distractors=20)))
    labelled = {q.passage_id for q in load_qrels(larger)}
    assert labelled <= set(sample)
    assert len(sample) == len(set(sample)) == len(labelled) + 20
    everything = ids(list(iter_passages(larger)))
    assert sample == [p for p in everything if p in set(sample)], "must keep file order"


def test_the_sample_depends_only_on_the_ids_and_the_seed(larger: Path):
    def sample(n: int = 20, seed: int = 0) -> set[str]:
        return set(ids(list(iter_dev_corpus(larger, n_distractors=n, seed=seed))))

    before = sample()
    assert sample() == before
    assert sample(seed=1) != before
    assert before < sample(n=40)
    path = larger / "corpus.jsonl"
    path.write_text("".join(reversed(path.read_text().splitlines(keepends=True))))
    assert sample() == before


def test_the_sample_is_the_same_on_every_machine_and_python_version():
    # Pinned: if this changes, dev-corpus numbers from before and after can't be compared.
    assert ids(list(iter_dev_corpus(MINI, n_distractors=1, seed=0))) == PINNED_SAMPLE


def test_all_distractors_can_be_used_but_not_more():
    assert list(iter_dev_corpus(MINI, n_distractors=3)) == list(iter_passages(MINI))
    with pytest.raises(ValueError, match="asked for 4 distractors, only 3 exist"):
        next(iter_dev_corpus(MINI, n_distractors=4))
    with pytest.raises(ValueError, match="at least 1"):
        next(iter_dev_corpus(MINI, n_distractors=0))


def test_a_labelled_passage_missing_from_the_corpus_raises(root: Path):
    path = root / "corpus.jsonl"
    path.write_text(path.read_text().split("\n", 1)[1])
    with pytest.raises(ValueError, match=r"missing from the corpus.*90001_0"):
        next(iter_dev_corpus(root, n_distractors=1))


# --- dataset reference


def test_only_the_complete_corpus_can_be_called_full():
    full = dataset_ref("stella", STELLA_PASSAGES)
    assert full.is_full_corpus
    assert full.revision == STELLA_REVISION
    for wrong in (STELLA_PASSAGES - 1, STELLA_PASSAGES + 1, 200_500):
        with pytest.raises(ValidationError, match="every passage"):
            dataset_ref("stella", wrong)


def test_the_dev_corpus_is_never_full():
    assert not dataset_ref("stella_dev_corpus", 200_500).is_full_corpus
    assert not dataset_ref("stella_dev_corpus", STELLA_PASSAGES).is_full_corpus


def test_other_corpora_are_refused():
    with pytest.raises(ValueError, match="not a STELLA corpus"):
        dataset_ref("product", 10)


# --- download script

CONTENT = b"small fake file"
EXPECTED = {"corpus.jsonl": hashlib.sha256(CONTENT).hexdigest()}


def never_fetch(name: str, root: Path) -> None:
    raise AssertionError(f"tried to download {name}")


def test_verified_files_are_not_downloaded_again(tmp_path: Path):
    (tmp_path / "corpus.jsonl").write_bytes(CONTENT)
    assert ensure_files(tmp_path, EXPECTED, never_fetch) == []


def test_a_wrong_file_stops_the_script_and_is_left_alone(tmp_path: Path):
    path = tmp_path / "corpus.jsonl"
    path.write_bytes(b"something else")
    with pytest.raises(ValueError, match="SHA-256"):
        ensure_files(tmp_path, EXPECTED, never_fetch)
    assert path.read_bytes() == b"something else"


def test_only_missing_files_are_fetched_and_then_verified(tmp_path: Path):
    expected = EXPECTED | {"qrels/test.tsv": EXPECTED["corpus.jsonl"]}
    (tmp_path / "corpus.jsonl").write_bytes(CONTENT)

    def fetch(name: str, root: Path, content: bytes = CONTENT) -> None:
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_bytes(content)

    assert ensure_files(tmp_path, expected, fetch) == ["qrels/test.tsv"]
    (tmp_path / "qrels" / "test.tsv").unlink()
    with pytest.raises(ValueError, match="SHA-256"):
        ensure_files(tmp_path, expected, lambda name, root: fetch(name, root, b"corrupt"))


def test_the_data_doc_lists_the_hashes_and_revision_the_script_uses():
    doc = (REPO / "docs" / "DATA.md").read_text()
    assert STELLA_REVISION in doc
    for name, digest in SHA256.items():
        assert f"| `{name}` | `{digest}` |" in doc


def test_the_corpus_hash_is_the_one_that_was_profiled():
    profile = json.loads((REPO / "results" / "recon" / "stella_profile.json").read_text())
    assert SHA256["corpus.jsonl"] == profile["corpus_sha256"]


def test_files_that_are_not_the_pinned_ones_cannot_back_a_run():
    # The fixture has the right file names and format, but it is not STELLA.
    with pytest.raises(ValueError, match="SHA-256"):
        verify_files(MINI, ["queries_en.jsonl"])


def test_copied_reports_count_as_one_document():
    found = json.loads((REPO / "results" / "recon" / "document_copies.json").read_text())
    whole = [p["documents"] for p in found["pairs"] if p["shared"] / p["smaller_has"] > 0.5]
    assert {b: a for a, b in whole} == DOCUMENT_COPIES
    # Nothing is borderline: every other pair shares under a tenth.
    assert all(p["shared"] / p["smaller_has"] < 0.1 for p in found["pairs"][len(whole) :])


def test_queries_about_a_copy_belong_to_the_original(tmp_path: Path):
    copy, original = next(iter(DOCUMENT_COPIES.items()))
    (tmp_path / "qrels").mkdir()
    labels = f"query-id\tcorpus-id\tscore\nq1\t{copy}_1.txt\t1\nq2\t{original}_1.txt\t1\n"
    (tmp_path / "qrels" / "test.tsv").write_text(labels)
    metadata = {"query_type": "TCQ", "query_intention": "x"}
    rows = [json.dumps({"_id": q, "text": "t", "metadata": metadata}) for q in ("q1", "q2")]
    (tmp_path / "queries_en.jsonl").write_text("\n".join(rows) + "\n")
    q1, q2 = load_queries(tmp_path)
    assert q1.source_doc_id == q2.source_doc_id == original
    # The label itself is untouched: only grouping changes.
    assert q1.group_id == f"{copy}_1.txt"
