"""The resumable vector store, with a small fake in place of a real model."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from preflight.index import vectors
from preflight.index.vectors import JOB_FILE, VectorIndex, build_vectors, check_vectors
from preflight.schemas import DatasetRef, IndexMeta, Passage
from tests.fakes import HashEmbedder


@pytest.fixture(autouse=True)
def _fixed_commit(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(vectors, "git_state", lambda: ("a" * 40, False))


def _build(
    passages: list[Passage], path: Path, embedder: HashEmbedder | None = None, **kw: Any
) -> IndexMeta:
    dataset = DatasetRef(name="fixture", revision="fixture-v1", n_passages=6, is_full_corpus=False)
    args: dict[str, Any] = {"params": {"dtype": "float16"}, "versions": "1", "shard_size": 4}
    return build_vectors(passages, path, dataset, embedder or HashEmbedder(), **(args | kw))


def test_every_passage_keeps_its_own_vector(passages: list[Passage], tmp_path: Path):
    meta = _build(passages, tmp_path / "ix")
    index = VectorIndex(tmp_path / "ix")
    assert index.meta == meta
    assert index.passage_ids == [p.passage_id for p in passages]
    assert [len(b) for b in index.blocks()] == [4, 2]
    expected = HashEmbedder().embed_passages([p.text for p in passages])
    np.testing.assert_allclose(np.concatenate(list(index.blocks())), expected, atol=1e-3)
    # Random access across the shard boundary, in the order asked for.
    order = np.array([5, 0, 3, 4])
    np.testing.assert_allclose(index.rows(order), expected[order], atol=1e-3)


class Interrupted(HashEmbedder):
    def __init__(self, fail_after: int) -> None:
        super().__init__()
        self.left = fail_after

    def embed_passages(self, texts: Any) -> Any:
        if self.left == 0:
            raise KeyboardInterrupt
        self.left -= 1
        return super().embed_passages(texts)


def test_an_interrupted_build_resumes_and_matches_an_uninterrupted_one(
    passages: list[Passage], tmp_path: Path
):
    with pytest.raises(KeyboardInterrupt):
        _build(passages, tmp_path / "ix", Interrupted(fail_after=1))
    # Nothing that could be mistaken for a finished index.
    assert not (tmp_path / "ix").exists()
    # Allowed to embed only once more, so the first shard must be reused.
    resumed = _build(passages, tmp_path / "ix", Interrupted(fail_after=1))
    whole = _build(passages, tmp_path / "whole")
    assert resumed.text_sha256 == whole.text_sha256
    a, b = VectorIndex(tmp_path / "ix"), VectorIndex(tmp_path / "whole")
    assert a.passage_ids == b.passage_ids
    np.testing.assert_array_equal(
        np.concatenate(list(a.blocks())), np.concatenate(list(b.blocks()))
    )


@pytest.mark.parametrize(
    ("change", "named"),
    [({"params": {"dtype": "float32"}}, "params"), ({"versions": "2"}, "versions")],
)
def test_a_build_never_mixes_two_setups(
    passages: list[Passage], tmp_path: Path, change: dict[str, Any], named: str
):
    with pytest.raises(KeyboardInterrupt):
        _build(passages, tmp_path / "ix", Interrupted(fail_after=1))
    with pytest.raises(ValueError, match=named):
        _build(passages, tmp_path / "ix", **change)


def test_a_build_does_not_resume_from_another_commit(
    passages: list[Passage], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    with pytest.raises(KeyboardInterrupt):
        _build(passages, tmp_path / "ix", Interrupted(fail_after=1))
    monkeypatch.setattr(vectors, "git_state", lambda: ("b" * 40, False))
    with pytest.raises(ValueError, match="git_sha"):
        _build(passages, tmp_path / "ix")


def test_a_half_written_shard_is_ignored(passages: list[Passage], tmp_path: Path):
    with pytest.raises(KeyboardInterrupt):
        _build(passages, tmp_path / "ix", Interrupted(fail_after=0))
    (tmp_path / ".ix.building" / "00000.partial").write_bytes(b"garbage")
    assert (tmp_path / ".ix.building" / JOB_FILE).exists()
    _build(passages, tmp_path / "ix")
    assert len(VectorIndex(tmp_path / "ix").passage_ids) == 6


def test_a_short_corpus_is_refused(passages: list[Passage], tmp_path: Path):
    with pytest.raises(ValueError, match="embedded 5 passages, expected 6"):
        _build(passages[:5], tmp_path / "ix")
    assert not (tmp_path / "ix").exists()


def test_a_finished_index_is_never_overwritten(passages: list[Passage], tmp_path: Path):
    _build(passages, tmp_path / "ix")
    with pytest.raises(FileExistsError):
        _build(passages, tmp_path / "ix")


@pytest.mark.parametrize("bad", [np.nan, np.inf, 0.0])
def test_broken_vectors_are_caught(bad: float):
    good = HashEmbedder().embed_passages(["a b", "c d"]).astype(np.float16)
    check_vectors(good, 2, good.shape[1])
    good[1] = bad
    with pytest.raises(ValueError, match="length 1"):
        check_vectors(good, 2, good.shape[1])


def test_a_missing_shard_is_noticed_on_opening(passages: list[Passage], tmp_path: Path):
    _build(passages, tmp_path / "ix")
    (tmp_path / "ix" / "00001.npy").unlink()
    with pytest.raises(ValueError, match="expected 6"):
        VectorIndex(tmp_path / "ix")


class Broken(HashEmbedder):
    def embed_passages(self, texts: Any) -> Any:
        return np.full((len(texts), self.dim), np.nan)


def test_a_build_stops_on_broken_vectors(passages: list[Passage], tmp_path: Path):
    with pytest.raises(ValueError, match="length 1"):
        _build(passages, tmp_path / "ix", Broken())
    assert not list(tmp_path.rglob("*.npy"))


def test_a_resumed_build_checks_what_it_finds(passages: list[Passage], tmp_path: Path):
    with pytest.raises(KeyboardInterrupt):
        _build(passages, tmp_path / "ix", Interrupted(fail_after=1))
    np.save(tmp_path / ".ix.building" / "00000.npy", np.zeros((4, HashEmbedder.dim)))
    with pytest.raises(ValueError, match="length 1"):
        _build(passages, tmp_path / "ix")
