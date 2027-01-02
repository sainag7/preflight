from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from preflight.config import PipelineConfig, RetrieverConfig
from preflight.paths import REPO_ROOT
from preflight.retrieve import factory
from preflight.schemas import DatasetRef, IndexMeta


def _meta(n: int) -> IndexMeta:
    return IndexMeta(
        dataset=DatasetRef(
            name="fixture", revision="fixture-v1", n_passages=n, is_full_corpus=False
        ),
        impl="pyserini_bm25",
        impl_version="0",
        hardware="test",
        built_at=datetime.now(UTC),
        build_seconds=0,
        size_bytes=1,
        git_sha="a" * 40,
        git_dirty=False,
        text_sha256="0" * 64,
    )


class FakeBM25:
    def __init__(self, index_dir: Path, k1: float = 0.0, b: float = 0.0) -> None:
        self.args = (index_dir, k1, b)
        self.meta = _meta(6)


def test_the_baseline_config_reaches_bm25_unchanged(monkeypatch: pytest.MonkeyPatch):
    built: list[FakeBM25] = []
    monkeypatch.setattr(
        factory, "BM25Retriever", lambda *a, **k: built.append(FakeBM25(*a, **k)) or built[-1]
    )
    config = PipelineConfig.from_yaml(REPO_ROOT / "configs" / "bm25_default.yaml")
    pipeline, metas = factory.build_pipeline(config, Path("/ix"))
    assert built[0].args == (Path("/ix/bm25-stella"), 0.9, 0.4)
    assert pipeline.config == config
    assert metas == {"bm25": built[0].meta}


def test_a_misspelled_parameter_is_an_error(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(factory, "BM25Retriever", FakeBM25)
    bad = PipelineConfig(
        id="x",
        corpus="stella",
        retrievers={"bm25": RetrieverConfig(impl="pyserini_bm25", top_k=5, params={"K1": 1})},
    )
    with pytest.raises(TypeError, match="K1"):
        factory.build_pipeline(bad)


def test_an_unknown_impl_is_an_error():
    bad = PipelineConfig(
        id="x", corpus="stella", retrievers={"r": RetrieverConfig(impl="other", top_k=5)}
    )
    with pytest.raises(ValueError, match="other"):
        factory.build_pipeline(bad)


def test_indexes_over_different_corpora_cannot_be_mixed():
    assert factory.shared_dataset({"a": _meta(6), "b": _meta(6)}).n_passages == 6
    with pytest.raises(ValueError, match="different corpora"):
        factory.shared_dataset({"a": _meta(6), "b": _meta(7)})


def test_the_app_runs_the_benchmarked_default() -> None:
    """Only the corpus may differ, or the benchmark would describe another system."""
    configs = Path(__file__).resolve().parents[2] / "configs"
    app = PipelineConfig.from_yaml(configs / "product.yaml").model_dump(exclude={"id", "corpus"})
    default = PipelineConfig.from_yaml(configs / "rerank_bm25.yaml")
    assert app == default.model_dump(exclude={"id", "corpus"})


def test_the_hosted_server_differs_only_in_its_device() -> None:
    configs = Path(__file__).resolve().parents[2] / "configs"
    here = PipelineConfig.from_yaml(configs / "product.yaml").model_dump(exclude={"id"})
    there = PipelineConfig.from_yaml(configs / "product_cuda.yaml").model_dump(exclude={"id"})
    assert there["rerank"]["params"].pop("device") == "cuda"
    assert here["rerank"]["params"].pop("device") == "mps"
    assert there == here
