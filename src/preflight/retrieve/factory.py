"""Turns a config into a working pipeline. Lead-owned.

One place maps the `impl` names in YAML to classes, so the benchmark and the product
cannot build the same config in two different ways.
"""

from __future__ import annotations

from pathlib import Path

from preflight.config import PipelineConfig, RerankConfig, RetrieverConfig
from preflight.index.bm25 import BM25Retriever
from preflight.index.dense import DenseRetriever
from preflight.index.store import PassageStore
from preflight.paths import INDEX_DIR
from preflight.retrieve.fusion import make_fuser
from preflight.retrieve.pipeline import Pipeline
from preflight.retrieve.rerank import RERANKERS, CrossEncoderReranker, CrossEncoderScorer
from preflight.schemas import Corpus, DatasetRef, IndexMeta


def index_path(cfg: RetrieverConfig, corpus: Corpus, index_root: Path = INDEX_DIR) -> Path:
    if cfg.impl == "pyserini_bm25":
        return index_root / f"bm25-{corpus}"
    if cfg.impl == "dense_exact":
        return index_root / f"dense-{cfg.params['model']}-{corpus}"
    raise ValueError(f"unknown retriever impl '{cfg.impl}'")


def make_retriever(
    cfg: RetrieverConfig, corpus: Corpus, index_root: Path = INDEX_DIR
) -> BM25Retriever | DenseRetriever:
    path = index_path(cfg, corpus, index_root)
    # Unknown params fail here instead of being recorded in a manifest but ignored.
    if cfg.impl == "dense_exact":
        return DenseRetriever(path, **cfg.params)
    return BM25Retriever(path, **cfg.params)


def store_path(corpus: Corpus, index_root: Path = INDEX_DIR) -> Path:
    return index_root / f"passages-{corpus}"


def make_reranker(cfg: RerankConfig, store: PassageStore) -> CrossEncoderReranker:
    if cfg.method != "cross_encoder":
        raise ValueError(f"unknown rerank method '{cfg.method}'")
    params = dict(cfg.params)
    weight = params.pop("weight")
    return CrossEncoderReranker(CrossEncoderScorer(**params), store, weight=weight)


def model_ids(config: PipelineConfig) -> dict[str, str]:
    """Pinned models that no index records. The embedder is in its index's metadata."""
    if not config.rerank:
        return {}
    return {"rerank": RERANKERS[config.rerank.params["model"]].model_id}


def build_pipeline(
    config: PipelineConfig, index_root: Path = INDEX_DIR
) -> tuple[Pipeline, dict[str, IndexMeta]]:
    """Return the pipeline and what each of its indexes says it contains."""
    if config.rewrite:
        raise NotImplementedError("query rewriting needs an LLM budget, which is not set yet")
    fuser = make_fuser(config.fusion) if config.fusion else None
    retrievers = {
        name: make_retriever(cfg, config.corpus, index_root)
        for name, cfg in config.retrievers.items()
    }
    metas = {name: r.meta for name, r in retrievers.items()}
    reranker = None
    if config.rerank:
        store = PassageStore(store_path(config.corpus, index_root))
        reranker = make_reranker(config.rerank, store)
        metas["passages"] = store.meta
    return Pipeline(config, retrievers, fuser=fuser, reranker=reranker), metas


def shared_dataset(metas: dict[str, IndexMeta]) -> DatasetRef:
    """The corpus every index was built from; a run over mixed corpora has no meaning."""
    first, *rest = (m.dataset for m in metas.values())
    if any(d != first for d in rest):
        raise ValueError(f"indexes were built from different corpora: {metas}")
    return first
