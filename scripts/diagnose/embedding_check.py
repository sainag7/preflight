"""A ten-minute check of an embedding setup before spending a night on it. Dev queries only.

    uv run --extra bench python -m scripts.diagnose.embedding_check MODEL

Embeds the dev queries' passages plus a few thousand others on the GPU, as the real job does,
and the queries on the CPU, as search does. A wrong prefix, pooling or precision setting
raises no error, but shows up here as a poor score. The numbers are far too high to report,
because there is little to confuse the model.
"""

from __future__ import annotations

import sys
from itertools import islice

import numpy as np

from preflight.data.stella import iter_dev_corpus, load_queries
from preflight.eval.splits import load_split
from preflight.index.embed import MODELS, SentenceTransformerEmbedder
from preflight.paths import SPLITS_DIR

N_OTHERS = 5_000


def main(name: str) -> None:
    dev = set(load_split(SPLITS_DIR / "stella_split_v2.json").dev)
    queries = [q for q in load_queries() if q.query_id in dev]
    relevant = {q.group_id for q in queries}
    corpus = list(iter_dev_corpus())
    passages = [p for p in corpus if p.passage_id in relevant]
    passages += islice((p for p in corpus if p.passage_id not in relevant), N_OTHERS)
    texts = [p.text for p in passages]
    where = {p.passage_id: i for i, p in enumerate(passages)}
    answer = np.array([where[q.group_id or ""] for q in queries])

    vectors = SentenceTransformerEmbedder(name, device="mps").embed_passages(texts)
    vectors = vectors.astype(np.float32)
    model = SentenceTransformerEmbedder(name)
    with_prefix = model.embed_queries([q.text for q in queries])
    again = model.embed_passages(texts[:200])
    print(f"{name}: GPU and CPU vectors agree to cosine {(again * vectors[:200]).sum(1).min():.5f}")

    def first(q: np.ndarray) -> float:
        scores = q @ vectors.T
        return float((scores.argmax(1) == answer).mean())

    print(f"  right passage ranked first: {first(with_prefix):.3f} of {len(queries)} dev queries")
    if MODELS[name].query_prefix:
        bare = model.embed_passages([q.text for q in queries])
        print(f"  the same without the query prefix: {first(bare):.3f}")


if __name__ == "__main__":
    main(sys.argv[1])
