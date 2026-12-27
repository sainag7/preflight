from __future__ import annotations

from pathlib import Path

import pytest

from scripts import build_dense


def test_the_corpus_is_verified_before_hours_of_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def bad_corpus(*_: object) -> None:
        raise ValueError("wrong corpus")

    def too_late(*_: object, **__: object) -> None:
        raise AssertionError("loaded a model before verifying the corpus")

    monkeypatch.setattr(build_dense, "verify_files", bad_corpus)
    monkeypatch.setattr(build_dense, "SentenceTransformerEmbedder", too_late)
    with pytest.raises(ValueError, match="wrong corpus"):
        build_dense.main(["--model", "bge-m3", "--corpus", "stella", "--index-root", str(tmp_path)])
