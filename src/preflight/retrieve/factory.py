"""Turns a config into a working pipeline. Lead-owned.

One place maps the `impl` names in YAML to classes, so the benchmark and the product
cannot build the same config in two different ways.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from preflight.config import (
    ModelConfig,
    PipelineConfig,
    RerankConfig,
    RetrieverConfig,
    RewriteConfig,
)
from preflight.index.bm25 import BM25Retriever
from preflight.index.dense import DenseRetriever
from preflight.index.store import PassageStore
from preflight.interfaces import LLMClient, Reranker
from preflight.paths import INDEX_DIR
from preflight.retrieve.fusion import make_fuser
from preflight.retrieve.listwise import ListwiseReranker, TwoStepReranker
from preflight.retrieve.pipeline import Pipeline
from preflight.retrieve.rerank import RERANKERS, CrossEncoderReranker, CrossEncoderScorer
from preflight.retrieve.rewrite import LLMRewriter
from preflight.schemas import Corpus, DatasetRef, IndexMeta

NEEDS_LLM = "this config calls an LLM, so it needs a client"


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


def _cross_encoder(params: dict[str, Any], store: PassageStore) -> CrossEncoderReranker:
    params = dict(params)
    weight = params.pop("weight")
    return CrossEncoderReranker(CrossEncoderScorer(**params), store, weight=weight)


def _model(params: dict[str, Any]) -> tuple[ModelConfig, dict[str, Any]]:
    """The model's settings, and the rest of the stage's."""
    own = {"name": params["model"]} | {k: params[k] for k in ("max_tokens", "effort")}
    return ModelConfig(**own), {k: v for k, v in params.items() if k not in ("model", *own)}


def _listwise(params: dict[str, Any], store: PassageStore, llm: LLMClient) -> ListwiseReranker:
    model, rest = _model(params)
    return ListwiseReranker(llm, store, model, **rest)


def make_reranker(cfg: RerankConfig, store: PassageStore, llm: LLMClient | None = None) -> Reranker:
    if cfg.method == "cross_encoder":
        return _cross_encoder(cfg.params, store)
    if cfg.method not in ("llm", "cross_encoder_then_llm"):
        raise ValueError(f"unknown rerank method '{cfg.method}'")
    if llm is None:
        raise ValueError(NEEDS_LLM)
    if cfg.method == "llm":
        return _listwise(cfg.params, store, llm)
    if extra := cfg.params.keys() ^ {"cross_encoder", "llm"}:
        raise ValueError(f"expected cross_encoder and llm settings, check {sorted(extra)}")
    first = _cross_encoder(cfg.params["cross_encoder"], store)
    return TwoStepReranker(first, _listwise(cfg.params["llm"], store, llm))


def make_rewriter(cfg: RewriteConfig, llm: LLMClient | None) -> LLMRewriter:
    if llm is None:
        raise ValueError(NEEDS_LLM)
    model, rest = _model(cfg.params)
    return LLMRewriter(llm, model, cfg.method, **rest)


def needs_llm(config: PipelineConfig) -> bool:
    return bool(config.rewrite or (config.rerank and config.rerank.method != "cross_encoder"))


def model_ids(config: PipelineConfig) -> dict[str, str]:
    """Models that no index records. The embedder is in its index's metadata."""
    found: dict[str, str] = {}
    if config.rewrite:
        found["rewrite"] = config.rewrite.params["model"]
    if config.rerank:
        params, method = config.rerank.params, config.rerank.method
        if method != "llm":
            local = params if method == "cross_encoder" else params["cross_encoder"]
            found["rerank"] = RERANKERS[local["model"]].model_id
        if method != "cross_encoder":
            found["rerank_llm"] = (params if method == "llm" else params["llm"])["model"]
    return found


def build_pipeline(
    config: PipelineConfig, index_root: Path = INDEX_DIR, llm: LLMClient | None = None
) -> tuple[Pipeline, dict[str, IndexMeta]]:
    """Return the pipeline and what each of its indexes says it contains.

    `llm` is passed in and never built here, so no config can start spending on its own.
    """
    rewriter = make_rewriter(config.rewrite, llm) if config.rewrite else None
    fuser = make_fuser(config.fusion) if config.fusion else None
    retrievers = {
        name: make_retriever(cfg, config.corpus, index_root)
        for name, cfg in config.retrievers.items()
    }
    metas = {name: r.meta for name, r in retrievers.items()}
    reranker = None
    if config.rerank:
        store = PassageStore(store_path(config.corpus, index_root))
        reranker = make_reranker(config.rerank, store, llm)
        metas["passages"] = store.meta
    pipeline = Pipeline(config, retrievers, fuser=fuser, rewriter=rewriter, reranker=reranker)
    return pipeline, metas


def shared_dataset(metas: dict[str, IndexMeta]) -> DatasetRef:
    """The corpus every index was built from; a run over mixed corpora has no meaning."""
    first, *rest = (m.dataset for m in metas.values())
    if any(d != first for d in rest):
        raise ValueError(f"indexes were built from different corpora: {metas}")
    return first
