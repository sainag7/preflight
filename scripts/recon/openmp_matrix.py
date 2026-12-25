"""Record which import orders of PyTorch, FAISS, Lucene and scikit-learn are safe.

FAISS is not a project dependency (D-006), so its cases run in a temporary overlay
environment. Each case gets a time limit because one failure mode is a deadlock.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WITHOUT_FAISS = ["torch,lucene", "lucene,torch", "torch,sklearn", "sklearn,torch"]
WITH_FAISS = ["torch,faiss", "faiss,torch"]
LIMIT_S = 60


def run(order: str) -> dict[str, object]:
    overlay = ["--with", "faiss-cpu==1.16.1"] if "faiss" in order else []
    cmd = ["uv", "run", "--no-sync", *overlay, "python", "scripts/recon/smoke_stack.py", order]
    # A new session, so a hung case can be stopped together with its children.
    proc = subprocess.Popen(
        cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True
    )
    try:
        out, _ = proc.communicate(timeout=LIMIT_S)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        return {"order": order, "outcome": f"hung (stopped after {LIMIT_S} s)"}
    if proc.returncode == 0:
        return {"order": order, "outcome": "ok", "checks": json.loads(out.splitlines()[-1])}
    kind = "wrong results" if out.strip().endswith(b"}") else "crashed"
    return {"order": order, "outcome": f"{kind} (exit {proc.returncode})"}


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(run, WITHOUT_FAISS + WITH_FAISS))
    path = ROOT / "results" / "recon" / "openmp_matrix.json"
    path.write_text(json.dumps(results, indent=2) + "\n")
    for r in results:
        print(r["order"], "->", r["outcome"])
