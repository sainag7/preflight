from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from preflight.index.fingerprint import passage_row
from preflight.index.store import PassageStore, build_store
from preflight.schemas import DatasetRef, Passage


def _dataset(n: int) -> DatasetRef:
    return DatasetRef(name="fixture", revision="fixture-v1", n_passages=n, is_full_corpus=False)


def test_texts_come_back_exactly_and_in_the_order_asked(passages: list[Passage], tmp_path: Path):
    odd = passages[0].model_copy(update={"passage_id": "x/1_0.txt", "text": "é 'quoted'\n\x00;--"})
    everything = [*passages, odd]
    meta = build_store(everything, tmp_path / "s", _dataset(len(everything)))
    store = PassageStore(tmp_path / "s")
    for chosen in (everything, everything[::-1], [odd, odd]):
        assert store.texts([p.passage_id for p in chosen]) == [p.text for p in chosen]
    rows = "".join(map(passage_row, everything)).encode()
    assert meta.text_sha256 == store.meta.text_sha256 == hashlib.sha256(rows).hexdigest()


def test_an_unknown_id_is_an_error_not_a_gap(passages: list[Passage], tmp_path: Path):
    build_store(passages, tmp_path / "s", _dataset(len(passages)))
    with pytest.raises(KeyError, match="nope"):
        PassageStore(tmp_path / "s").texts([passages[0].passage_id, "nope"])


def test_an_incomplete_build_leaves_nothing_behind(passages: list[Passage], tmp_path: Path):
    with pytest.raises(ValueError, match="expected 99"):
        build_store(passages, tmp_path / "s", _dataset(99))
    assert list(tmp_path.iterdir()) == []
    build_store(passages, tmp_path / "s", _dataset(len(passages)))
    with pytest.raises(FileExistsError):
        build_store(passages, tmp_path / "s", _dataset(len(passages)))
