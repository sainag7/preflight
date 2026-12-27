"""Model settings that fail silently when wrong. A fake model records what it is asked to embed."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from preflight.index.embed import MODELS, SentenceTransformerEmbedder

ARCTIC_M_PREFIX = "Represent this sentence for searching relevant passages: "


def test_the_models_are_the_ones_the_indexes_were_built_with():
    """Copied from each model's page. A wrong prefix or revision only shows up as a worse score."""
    found = {n: (m.hub_id, m.revision, m.dim, m.query_prefix) for n, m in MODELS.items()}
    assert found == {
        "arctic-embed-l-v2.0": (
            "Snowflake/snowflake-arctic-embed-l-v2.0",
            "ac6544c8a46e00af67e330e85a9028c66b8cfd9a",
            1024,
            "query: ",
        ),
        "bge-m3": ("BAAI/bge-m3", "5617a9f61b028005a4858fdac845db406aefb181", 1024, ""),
        "arctic-embed-m-v1.5": (
            "Snowflake/snowflake-arctic-embed-m-v1.5",
            "e58a8f756156a1293d763f17e3aae643474e9b8a",
            768,
            ARCTIC_M_PREFIX,
        ),
    }


class FakeModel:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], int]] = []

    def encode(self, texts: list[str], *, batch_size: int, **_: Any) -> np.ndarray:
        self.calls.append((texts, batch_size))
        return np.full((len(texts), 4), 3.0, dtype=np.float16)


@pytest.fixture
def embedder() -> SentenceTransformerEmbedder:
    # Skips __init__, which would need PyTorch and the weights.
    made = object.__new__(SentenceTransformerEmbedder)
    made.spec, made.device, made._batch_size = MODELS["arctic-embed-m-v1.5"], "cpu", 32
    made._model = FakeModel()
    return made


def test_only_queries_get_the_prefix_and_they_go_one_at_a_time(
    embedder: SentenceTransformerEmbedder,
):
    embedder.embed_queries(["fin flutter"])
    embedder.embed_passages(["fin flutter"])
    assert embedder._model.calls == [([ARCTIC_M_PREFIX + "fin flutter"], 1), (["fin flutter"], 32)]


def test_vectors_come_out_with_length_one(embedder: SentenceTransformerEmbedder):
    vectors = embedder.embed_passages(["a", "b"])
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-6)
    assert vectors.dtype == np.float32
    assert embedder.embed_queries([]).shape == (0, 768)
