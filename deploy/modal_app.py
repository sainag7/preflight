"""The public search server, on Modal (D-056). docs/DEPLOY.md has the steps.

    uv run --group deploy modal deploy deploy/modal_app.py
    uv run --extra bench --extra product --group deploy modal run deploy/modal_app.py

The second one compares its rankings with this computer's, without opening anything to the web.

It only searches: no budget and no sign-in for a language model ever reach it. It stops when idle,
and at most one server runs at a time, which bounds the cost and lets the limits live in memory.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import modal

from preflight.manifest import git_state
from preflight.paths import INDEX_DIR, REPO_ROOT
from preflight.retrieve.rerank import RERANKERS
from preflight.trace.record import running_code

ROOT = Path("/app")
PILOT = Path("/pilot")
JAVA = "/usr/lib/jvm/java-21-openjdk-amd64"
MODEL = RERANKERS["gte-modernbert"]

image = (
    modal.Image.from_registry("python:3.12-slim-trixie")
    .apt_install("openjdk-21-jdk-headless")
    # The same locked versions as on the computer that ran the benchmark.
    .uv_sync(extras=["bench", "product"], extra_options="--no-dev")
    .env({"HF_HOME": "/models", "JAVA_HOME": JAVA, "PYTHONPATH": str(ROOT / "src")})
    # The repository also holds copies of the model in another format, four times its size.
    .run_commands(f"hf download {MODEL.hub_id} --revision {MODEL.revision} --exclude 'onnx/*'")
)
# Only the product collection. The benchmark's corpus and the downloaded PDFs stay at home.
for name in ("bm25-product", "catalog-product", "passages-product"):
    image = image.add_local_dir(INDEX_DIR / name, str(ROOT / "indexes" / name), copy=True)
image = (
    image.env({"HF_HUB_OFFLINE": "1", "PREFLIGHT_COMMIT": running_code()})
    .add_local_dir("configs", str(ROOT / "configs"))
    .add_local_dir("src", str(ROOT / "src"), ignore=["**/__pycache__"])
)

app = modal.App("preflight")
# Private: questions, what they found, and feedback.
pilot = modal.Volume.from_name("preflight-pilot", create_if_missing=True)


CONFIG = ROOT / "configs" / "product_cuda.yaml"
HARDWARE = {"image": image, "gpu": "T4", "cpu": 2, "memory": 4096, "max_containers": 1}


@app.function(
    **HARDWARE,
    volumes={str(PILOT): pilot},
    scaledown_window=300,
    startup_timeout=300,
    timeout=120,
)
# Searches still run one at a time. This lets the others wait in our queue, which says "busy".
@modal.concurrent(max_inputs=50)
# Only our website holds the key, so the address it reports for a visitor can be believed.
@modal.asgi_app(requires_proxy_auth=True)
def search():
    from functools import partial

    from preflight.api.limits import RateLimit
    from preflight.api.main import create_app
    from preflight.api.service import SearchService
    from preflight.trace.pilot import PilotLog

    log = PilotLog.start(PILOT)
    load = partial(SearchService.load, CONFIG, traces=log.traces)
    return create_app(load, log=log, limit=RateLimit())


@app.function(**HARDWARE, startup_timeout=300, timeout=600)
def rank(questions: list[str]) -> dict:
    """What the hosted chip finds. Only someone signed in to our Modal account can call this."""
    return _rank(CONFIG, questions)


def _rank(config: Path, questions: list[str]) -> dict:
    from preflight.api.service import SearchService

    start = time.perf_counter()
    service = SearchService.load(config)
    service.warm_up()
    loaded = time.perf_counter() - start
    found = [service.search(q, 10) for q in questions]
    return {
        "config": config.stem,
        "load_s": round(loaded, 2),
        "search_ms": [round(r.timings_ms["total"], 1) for r in found],
        "documents": [[x.source.doc_id for x in r.results] for r in found],
    }


@app.local_entrypoint()
def compare(questions: str = "data/evalsets/cat45_questions_v1.txt") -> None:
    """Saves both rankings, so that any table about them can be made from a file."""
    from datetime import UTC, datetime

    from preflight.eval.questions import load_questions

    asked = load_questions(REPO_ROOT / questions)
    texts = [q.text for q in asked]
    sha, dirty = git_state()
    call = rank.spawn(texts)
    here = _rank(REPO_ROOT / "configs" / "product.yaml", texts)
    there = call.get()
    pairs = list(zip(here["documents"], there["documents"], strict=True))
    now = datetime.now(UTC)
    out = REPO_ROOT / "results" / "deploy" / f"{now:%Y%m%dT%H%M%SZ}-rankings.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "provenance": {"git_sha": sha, "git_dirty": dirty, "at": now.isoformat()},
        "questions_from": Path(questions).name,
        "questions": [q.question_id for q in asked],
        "same_order": sum(a == b for a, b in pairs),
        "same_first": sum(a[:1] == b[:1] for a, b in pairs),
        "same_documents": sum(set(a) == set(b) for a, b in pairs),
        "here": here,
        "there": there,
    }
    out.write_text(json.dumps(report, indent=1) + "\n")
    print({k: v for k, v in report.items() if k.startswith("same")}, out)
