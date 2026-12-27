"""Embedding models: which ones, at which revision, and how each wants its queries written.

PyTorch is an optional extra, so it is imported only when a model is loaded.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from preflight.interfaces import Vectors


@dataclass(frozen=True)
class ModelSpec:
    hub_id: str
    revision: str
    dim: int
    # Added to queries only. Copied from the model's own config_sentence_transformers.json;
    # leaving it out raises no error and just lowers accuracy.
    query_prefix: str = ""


MODELS = {
    "arctic-embed-l-v2.0": ModelSpec(
        hub_id="Snowflake/snowflake-arctic-embed-l-v2.0",
        revision="ac6544c8a46e00af67e330e85a9028c66b8cfd9a",
        dim=1024,
        query_prefix="query: ",
    ),
    "bge-m3": ModelSpec(
        hub_id="BAAI/bge-m3",
        revision="5617a9f61b028005a4858fdac845db406aefb181",
        dim=1024,
    ),
    "arctic-embed-m-v1.5": ModelSpec(
        hub_id="Snowflake/snowflake-arctic-embed-m-v1.5",
        revision="e58a8f756156a1293d763f17e3aae643474e9b8a",
        dim=768,
        query_prefix="Represent this sentence for searching relevant passages: ",
    ),
}


class SentenceTransformerEmbedder:
    """Implements `Embedder` for a name in MODELS. Vectors have length 1, so a dot product is
    the cosine similarity.
    """

    def __init__(self, name: str, *, device: str = "cpu", batch_size: int = 32) -> None:
        import torch  # pyright: ignore[reportMissingImports]
        from sentence_transformers import (  # pyright: ignore[reportMissingImports]
            SentenceTransformer,
        )

        self.name = name
        self.spec = MODELS[name]
        self.device = device
        self._batch_size = batch_size
        # Half precision on the GPU gives the same vectors (cosine 1.0, Phase 0) in half the
        # memory. The CPU has no fast half precision, and is only used for queries.
        self.dtype = "float32" if device == "cpu" else "float16"
        self._torch = torch
        self._model: Any = SentenceTransformer(
            self.spec.hub_id,
            revision=self.spec.revision,
            device=device,
            local_files_only=True,
            model_kwargs={"dtype": getattr(torch, self.dtype)},
        )

    @property
    def model_id(self) -> str:
        return f"{self.spec.hub_id}@{self.spec.revision}"

    @property
    def dim(self) -> int:
        return self.spec.dim

    def embed_queries(self, texts: Sequence[str]) -> Vectors:
        # One at a time: in a batch, shorter queries are padded, which shifts the vector
        # slightly. A query must get the same results alone as in a benchmark run.
        return self._encode([self.spec.query_prefix + t for t in texts], batch_size=1)

    def embed_passages(self, texts: Sequence[str]) -> Vectors:
        return self._encode(list(texts), self._batch_size)

    def _encode(self, texts: list[str], batch_size: int) -> Vectors:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        vectors = self._model.encode(
            texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False
        )
        if self.device == "mps":
            # Otherwise the allocator's cache keeps growing over a long run.
            self._torch.mps.empty_cache()
        # Normalized again because the model does it in half precision, which is less exact.
        # Storing passages in half precision brings part of that error back (D-016).
        vectors = np.asarray(vectors, dtype=np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
