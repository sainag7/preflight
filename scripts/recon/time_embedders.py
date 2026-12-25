"""Embedding throughput on this machine, and the full-corpus hours it implies.

Run models one at a time with nothing else heavy running, or the numbers mean nothing.
Usage: time_embedders.py N_PASSAGES
"""

from __future__ import annotations

import json
import platform
import random
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import torch
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "data" / "raw" / "stella" / "corpus.jsonl"
N_CORPUS = 2_405_044
MODELS = {
    "Snowflake/snowflake-arctic-embed-l-v2.0": "ac6544c8a46e00af67e330e85a9028c66b8cfd9a",
    "BAAI/bge-m3": "5617a9f61b028005a4858fdac845db406aefb181",
    "Snowflake/snowflake-arctic-embed-m-v1.5": "e58a8f756156a1293d763f17e3aae643474e9b8a",
}


def sample(n: int) -> list[str]:
    # The file is grouped by subject, so the first n lines would not be representative.
    wanted = set(random.Random(0).sample(range(N_CORPUS), n))
    with CORPUS.open() as f:
        texts = [json.loads(line)["text"] for i, line in enumerate(f) if i in wanted]
    # Shuffle too: in file order, later chunks are different subjects, which would look
    # like the machine slowing down.
    random.Random(1).shuffle(texts)
    return texts


def main(n: int) -> None:
    texts = sample(n)
    out = []
    for model_id, revision in MODELS.items():
        kw = {"revision": revision, "local_files_only": True}
        half = SentenceTransformer(
            model_id, device="mps", model_kwargs={"dtype": torch.float16}, **kw
        )
        lengths = [len(t) for t in half.tokenizer(texts[:2000])["input_ids"]]

        # Half precision is only usable if it gives the same vectors as fp32 on the CPU.
        full = SentenceTransformer(
            model_id, device="cpu", model_kwargs={"dtype": torch.float32}, **kw
        )
        a = half.encode(texts[:32], normalize_embeddings=True).astype(np.float32)
        b = full.encode(texts[:32], normalize_embeddings=True)
        cosine = (a * b).sum(1) / np.linalg.norm(a, axis=1)
        del full

        speeds = {}
        for batch in (32, 128):
            start = time.perf_counter()
            half.encode(texts[:1024], batch_size=batch, normalize_embeddings=True)
            speeds[batch] = 1024 / (time.perf_counter() - start)
        best = max(speeds, key=speeds.__getitem__)

        rates, start = [], time.perf_counter()
        for i in range(0, n, 2000):
            t0 = time.perf_counter()
            chunk = texts[i : i + 2000]
            vectors = half.encode(chunk, batch_size=best, normalize_embeddings=True)
            rates.append(len(chunk) / (time.perf_counter() - t0))
        rate = n / (time.perf_counter() - start)
        dim = vectors.shape[1]
        out.append(
            {
                "model": model_id,
                "revision": revision,
                "dim": dim,
                "passages_timed": n,
                "batch_size": best,
                "batch_sweep_passages_per_s": {k: round(v, 1) for k, v in speeds.items()},
                "passages_per_s": round(rate, 1),
                # A falling series means the laptop is heating up and long runs are slower.
                "passages_per_s_by_chunk": [round(r, 1) for r in rates],
                "full_corpus_hours": round(N_CORPUS / rate / 3600, 1),
                "full_corpus_fp16_gb": round(N_CORPUS * dim * 2 / 1e9, 2),
                "mean_tokens": round(float(np.mean(lengths)), 1),
                "max_tokens": max(lengths),
                "min_cosine_fp16_mps_vs_fp32_cpu": round(float(cosine.min()), 5),
            }
        )
        print(json.dumps(out[-1]), flush=True)
        del half
        torch.mps.empty_cache()

    report = {
        "measured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "machine": f"{platform.machine()} macOS {platform.mac_ver()[0]}",
        "torch": torch.__version__,
        "models": out,
    }
    path = ROOT / "results" / "recon" / "embedding_throughput.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main(int(sys.argv[1]))
