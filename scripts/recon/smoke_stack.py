"""Can Pyserini, FAISS and PyTorch share one process without corrupting results?

Pyserini's install guide warns that duplicate OpenMP runtimes on macOS can "silently
produce incorrect results", so this compares answers with NumPy; not crashing is not
enough. Usage: smoke_stack.py LIBS, where LIBS is an import order drawn from torch,
faiss, lucene and sklearn, e.g. "torch,lucene". Run it under a timeout: one failure mode
is a deadlock. FAISS is not a project dependency; to test it, use `uv run --with faiss-cpu`.
"""

from __future__ import annotations

import importlib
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

MODULES = {"lucene": "pyserini.search.lucene", "sklearn": "sklearn.neighbors"}
libs = {n: importlib.import_module(MODULES.get(n, n)) for n in sys.argv[1].split(",")}
LuceneSearcher = importlib.import_module(MODULES["lucene"]).LuceneSearcher
omp_users = sorted({"torch", "faiss", "sklearn"} & set(sys.modules))

rng = np.random.default_rng(0)
x = rng.standard_normal((50_000, 256), dtype=np.float32)
x /= np.linalg.norm(x, axis=1, keepdims=True)
q = x[:200] + 0.05 * rng.standard_normal((200, 256), dtype=np.float32)

truth = np.argsort(-(q @ x.T), axis=1, kind="stable")[:, :10]
checks: dict[str, bool] = {}


def check_faiss(label: str) -> None:
    index = libs["faiss"].IndexFlatIP(256)
    index.add(x)
    checks[label] = bool((index.search(q, 10)[1] == truth).all())


if "faiss" in libs:
    check_faiss("faiss == numpy")
if "torch" in libs:
    torch = libs["torch"]
    for device in ("cpu", "mps"):
        scores = torch.from_numpy(q).to(device) @ torch.from_numpy(x).to(device).T
        checks[f"torch {device} == numpy"] = bool(
            (scores.topk(10).indices.cpu().numpy() == truth).all()
        )
    if "faiss" in libs:
        check_faiss("faiss == numpy after torch ran")

if "sklearn" in libs and "torch" in libs:
    nn = libs["sklearn"].NearestNeighbors(n_neighbors=1, algorithm="brute").fit(x[:2000])
    found = nn.kneighbors(q, return_distance=False)[:, 0]
    checks["sklearn finds itself"] = bool((found == np.arange(200)).all())
    again = libs["torch"].from_numpy(q) @ libs["torch"].from_numpy(x).T
    checks["torch cpu == numpy after sklearn"] = bool(
        (again.topk(10).indices.numpy() == truth).all()
    )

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

checks["lucene finds the right doc"] = top == "c"
print(json.dumps({"order": sys.argv[1], "openmp_users_loaded": omp_users, **checks}))
sys.exit(not all(checks.values()))
