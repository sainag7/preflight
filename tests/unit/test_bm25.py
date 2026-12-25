"""BM25 logic that needs neither Java nor Pyserini. Lucene itself is stubbed out here and
exercised for real in tests/integration/test_bm25_lucene.py.
"""

from __future__ import annotations

import json
import random
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from preflight.index import bm25
from preflight.index.bm25 import Hit, build_index, exact_top_k, write_shards
from preflight.schemas import DatasetRef, IndexMeta, Passage
from scripts import build_bm25
from scripts.build_bm25 import build, main


class FakeLucene:
    """Returns the n best by score, with ties in arbitrary storage order, as Lucene does."""

    def __init__(self, stored: list[Hit]) -> None:
        self._ranked = sorted(stored, key=lambda hit: -hit[1])  # stable: keeps storage order
        self.requests: list[int] = []

    def fetch(self, n: int) -> list[Hit]:
        self.requests.append(n)
        return self._ranked[:n]


def _shuffled(hits: list[Hit], seed: int) -> list[Hit]:
    return random.Random(seed).sample(hits, len(hits))


# A tied group far larger than TIE_MARGIN, with better and worse hits around it.
TIED = [("top", 9.0)] + [(f"tie{i:04d}", 5.0) for i in range(1500)] + [("low", 1.0)]


@pytest.mark.parametrize("k", [1, 2, 10, 1000, 1501, 1502, 5000])
@pytest.mark.parametrize("seed", [0, 1])
def test_ties_at_the_cut_do_not_depend_on_storage_order(k: int, seed: int):
    expected = sorted(TIED, key=lambda hit: (-hit[1], hit[0]))[:k]
    assert exact_top_k(FakeLucene(_shuffled(TIED, seed)).fetch, k) == expected


def test_one_request_is_enough_without_a_long_tie():
    lucene = FakeLucene([(f"p{i:04d}", float(-i)) for i in range(5000)])
    assert len(exact_top_k(lucene.fetch, 10)) == 10
    assert lucene.requests == [10 + bm25.TIE_MARGIN]


def test_a_tied_group_that_ends_with_the_requested_hits_is_still_checked_further():
    # Exactly k + TIE_MARGIN tied hits come back, so there may be more behind them.
    hits = [(f"p{i:04d}", 1.0) for i in range(5 + bm25.TIE_MARGIN + 1)]
    assert exact_top_k(FakeLucene(hits[::-1]).fetch, 5) == hits[:5]


def test_fewer_hits_than_k_and_none_are_valid():
    assert exact_top_k(FakeLucene([("b", 1.0), ("a", 1.0)]).fetch, 10) == [("a", 1.0), ("b", 1.0)]
    assert exact_top_k(FakeLucene([]).fetch, 10) == []


def test_k_must_be_positive():
    with pytest.raises(ValueError, match="positive"):
        exact_top_k(FakeLucene([]).fetch, 0)


def test_shards_hold_every_passage_in_order(
    passages: list[Passage], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(bm25, "SHARD_LINES", 4)
    n, digest = write_shards(iter(passages), tmp_path / "shards")
    assert n == len(passages)
    files = sorted((tmp_path / "shards").iterdir())
    assert len(files) == 2
    rows = [json.loads(line) for f in files for line in f.read_text().splitlines()]
    assert rows == [{"id": p.passage_id, "contents": p.text} for p in passages]
    # The fingerprint covers the text, and doesn't depend on how it was divided into files.
    monkeypatch.setattr(bm25, "SHARD_LINES", 2)
    assert write_shards(iter(passages), tmp_path / "again") == (n, digest)
    altered = [passages[0].model_copy(update={"text": "leaked answer"}), *passages[1:]]
    assert write_shards(iter(altered), tmp_path / "altered") != (n, digest)


# --- build_index with Lucene stubbed out ---


def _dataset(n: int) -> DatasetRef:
    return DatasetRef(name="fixture", revision="fixture-v1", n_passages=n, is_full_corpus=False)


class FakeReader:
    def __init__(self, n: int) -> None:
        self._n = n

    def numDocs(self) -> int:
        return self._n

    def close(self) -> None:
        pass


@pytest.fixture
def fake_lucene(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """An "indexer" that loses `state["skipped"]` documents."""
    state = {"skipped": 0}

    def run(shards: Path, lucene_dir: Path, threads: int) -> str:
        lines = sum(len(f.read_text().splitlines()) for f in shards.iterdir())
        lucene_dir.mkdir()
        (lucene_dir / "count").write_text(str(lines - state["skipped"]))
        return "indexer log"

    monkeypatch.setattr(bm25, "ensure_java21", lambda: None)
    monkeypatch.setattr(bm25, "version", lambda _: "0-fake")
    monkeypatch.setattr(bm25, "_run_indexer", run)
    monkeypatch.setattr(
        bm25, "_open_reader", lambda path: FakeReader(int((path / "count").read_text()))
    )
    return state


@pytest.mark.usefixtures("fake_lucene")
def test_build_leaves_only_the_index(passages: list[Passage], tmp_path: Path):
    meta = build_index(iter(passages), tmp_path / "ix", _dataset(len(passages)))
    assert [p.name for p in tmp_path.iterdir()] == ["ix"]
    assert sorted(p.name for p in (tmp_path / "ix").iterdir()) == [bm25.META_FILE, bm25.LUCENE_DIR]
    saved = (tmp_path / "ix" / bm25.META_FILE).read_text()
    assert IndexMeta.model_validate_json(saved) == meta
    assert (meta.params["default_k1"], meta.params["default_b"]) == (0.9, 0.4)


def test_a_document_skipped_by_lucene_fails_the_build(
    passages: list[Passage], tmp_path: Path, fake_lucene: dict[str, int]
):
    fake_lucene["skipped"] = 1
    with pytest.raises(ValueError, match="the Lucene index has 5 passages, expected 6") as caught:
        build_index(passages, tmp_path / "ix", _dataset(6))
    assert "indexer log" in caught.value.__notes__[0]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.usefixtures("fake_lucene")
def test_a_short_passage_stream_fails_the_build(passages: list[Passage], tmp_path: Path):
    with pytest.raises(ValueError, match="the passage stream has 5 passages"):
        build_index(passages[:5], tmp_path / "ix", _dataset(6))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.usefixtures("fake_lucene")
def test_an_interrupted_build_leaves_nothing(passages: list[Passage], tmp_path: Path):
    def interrupted():
        yield passages[0]
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        build_index(interrupted(), tmp_path / "ix", _dataset(6))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.usefixtures("fake_lucene")
def test_an_existing_index_is_replaced_only_with_force(passages: list[Passage], tmp_path: Path):
    ix = tmp_path / "ix"
    build(passages[:5], ix, _dataset(5), threads=1, force=False)
    with pytest.raises(FileExistsError):
        build_index(passages, ix, _dataset(6))
    with pytest.raises(SystemExit, match="--force"):
        build(passages, ix, _dataset(6), threads=1, force=False)
    # A failed replacement must not cost us the index we had.
    with pytest.raises(ValueError, match="expected 6"):
        build(passages[:5], ix, _dataset(6), threads=1, force=True)
    old = IndexMeta.model_validate_json((ix / bm25.META_FILE).read_text())
    assert old.dataset.n_passages == 5
    build(passages, ix, _dataset(6), threads=1, force=True)
    new = IndexMeta.model_validate_json((ix / bm25.META_FILE).read_text())
    assert new.dataset.n_passages == 6
    assert [p.name for p in tmp_path.iterdir()] == ["ix"]


@pytest.mark.usefixtures("fake_lucene")
@pytest.mark.parametrize("corpus", ["stella", "stella_dev_corpus"])
def test_the_script_connects_the_loader_to_the_build(
    corpus: str, passages: list[Passage], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    loader = SimpleNamespace(
        iter_passages=lambda: iter(passages),
        iter_dev_corpus=lambda: iter(passages),
        dataset_ref=lambda _, n: _dataset(n),
    )
    monkeypatch.setattr(build_bm25, "stella", loader)
    # Hash checks have their own tests; here the files are six fake passages.
    monkeypatch.setattr(build_bm25, "verify_files", lambda _: None)
    args = ["--corpus", corpus, "--index-dir", str(tmp_path / "ix")]
    if corpus == "stella":
        # Six passages are not STELLA, and only the published count is accepted.
        with pytest.raises(ValueError, match="expected 2,405,044"):
            main(args)
    else:
        main(args)
        assert (tmp_path / "ix" / bm25.META_FILE).exists()


def test_force_never_deletes_something_that_is_not_an_index(tmp_path: Path):
    (tmp_path / "thesis.docx").write_text("precious")
    with pytest.raises(SystemExit, match="not a BM25 index"):
        main(["--corpus", "stella", "--index-dir", str(tmp_path), "--force"])
    assert (tmp_path / "thesis.docx").exists()


def test_indexer_failure_shows_its_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def failed(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        assert cmd[0] == sys.executable
        return subprocess.CompletedProcess(cmd, 1, stdout="OutOfMemoryError")

    monkeypatch.setattr(subprocess, "run", failed)
    with pytest.raises(RuntimeError, match="OutOfMemoryError"):
        bm25._run_indexer(tmp_path / "shards", tmp_path / "lucene", 1)


def test_an_indexer_that_exits_with_zero_but_builds_nothing_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def did_nothing(cmd: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout="is not a valid option")

    monkeypatch.setattr(subprocess, "run", did_nothing)
    with pytest.raises(RuntimeError, match="not a valid option"):
        bm25._run_indexer(tmp_path / "shards", tmp_path / "lucene", 1)


def test_a_wrong_corpus_file_is_never_indexed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / "corpus.jsonl").write_text("{}")
    monkeypatch.setattr(build_bm25, "STELLA_DIR", tmp_path)
    with pytest.raises(ValueError, match="SHA-256"):
        main(["--corpus", "stella", "--index-dir", str(tmp_path / "ix")])
    assert not (tmp_path / "ix").exists()
