"""Turns a config into a working pipeline. Lead-owned.

One place maps the `impl` names in YAML to classes, so the benchmark and the product
cannot build the same config in two different ways.
"""

from __future__ import annotations

from pathlib import Path

from preflight.config import PipelineConfig, RetrieverConfig
from preflight.index.bm25 import BM25Retriever
from preflight.paths import INDEX_DIR
from preflight.retrieve.pipeline import Pipeline
from preflight.schemas import Corpus, DatasetRef, IndexMeta


def index_path(impl: str, corpus: Corpus, index_root: Path = INDEX_DIR) -> Path:
    prefix = {"pyserini_bm25": "bm25"}[impl]
    return index_root / f"{prefix}-{corpus}"


def _retriever(cfg: RetrieverConfig, corpus: Corpus, index_root: Path) -> BM25Retriever:
    if cfg.impl != "pyserini_bm25":
        raise ValueError(f"unknown retriever impl '{cfg.impl}'")
    # Unknown params fail here instead of being recorded in a manifest but ignored.
    return BM25Retriever(index_path(cfg.impl, corpus, index_root), **cfg.params)


def build_pipeline(
    config: PipelineConfig, index_root: Path = INDEX_DIR
) -> tuple[Pipeline, dict[str, IndexMeta]]:
    """Return the pipeline and what each of its indexes says it contains."""
    if config.fusion or config.rewrite or config.rerank:
        raise NotImplementedError("fusion, rewriting and reranking arrive in Phases 2 and 3")
    retrievers = {
        name: _retriever(cfg, config.corpus, index_root) for name, cfg in config.retrievers.items()
    }
    return Pipeline(config, retrievers), {name: r.meta for name, r in retrievers.items()}


def shared_dataset(metas: dict[str, IndexMeta]) -> DatasetRef:
    """The corpus every index was built from; a run over mixed corpora has no meaning."""
    first, *rest = (m.dataset for m in metas.values())
    if any(d != first for d in rest):
        raise ValueError(f"indexes were built from different corpora: {metas}")
    return first
