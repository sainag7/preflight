"""Can Pyserini, FAISS and PyTorch share one process without corrupting results?

Pyserini's install guide warns that duplicate OpenMP runtimes on macOS can "silently
produce incorrect results", so this compares answers with NumPy; not crashing is not
enough. Usage: smoke_stack.py {torch-first|faiss-first}
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from preflight.index.java import ensure_java21

ensure_java21()
assert "KMP_DUPLICATE_LIB_OK" not in os.environ, "the unsafe override must not be set"

if sys.argv[1] == "torch-first":
    import torch  # noqa: I001 - import order is what is being tested
    import faiss
else:
    import faiss
    import torch
from pyserini.search.lucene import LuceneSearcher

rng = np.random.default_rng(0)
x = rng.standard_normal((50_000, 256), dtype=np.float32)
x /= np.linalg.norm(x, axis=1, keepdims=True)
q = x[:200] + 0.05 * rng.standard_normal((200, 256), dtype=np.float32)

truth = np.argsort(-(q @ x.T), axis=1, kind="stable")[:, :10]
index = faiss.IndexFlatIP(256)
index.add(x)
_, by_faiss = index.search(q, 10)
by_mps = (torch.from_numpy(q).to("mps") @ torch.from_numpy(x).to("mps").T).topk(10).indices
_, by_faiss_again = index.search(q, 10)

with tempfile.TemporaryDirectory() as tmp:
    docs = Path(tmp) / "docs"
    docs.mkdir()
    texts = {"a": "fin flutter speed", "b": "motor thermal soak", "c": "parachute igniter wiring"}
    (docs / "d.jsonl").write_text(
        "\n".join(json.dumps({"id": i, "contents": t}) for i, t in texts.items())
    )
    cmd = [sys.executable, "-m", "pyserini.index.lucene", "--collection", "JsonCollection"]
    cmd += ["--input", str(docs), "--index", f"{tmp}/ix", "--generator"]
    cmd += ["DefaultLuceneDocumentGenerator", "--threads", "1"]
    built = subprocess.run(cmd, capture_output=True, text=True)
    if built.returncode:
        sys.exit(built.stdout[-2000:] + built.stderr[-2000:])
    top = LuceneSearcher(f"{tmp}/ix").search("igniter", k=1)[0].docid

checks = {
    "faiss == numpy": bool((by_faiss == truth).all()),
    "torch mps == numpy": bool((by_mps.cpu().numpy() == truth).all()),
    "faiss == numpy after torch ran": bool((by_faiss_again == truth).all()),
    "lucene finds the right doc": top == "c",
}
print(sys.argv[1], json.dumps(checks))
sys.exit(not all(checks.values()))
