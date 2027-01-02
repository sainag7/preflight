"""The public search server, on Modal (D-056). docs/DEPLOY.md has the steps.

    uv run --group deploy modal deploy deploy/modal_app.py

It only searches: no budget and no sign-in for a language model ever reach it. It stops when idle,
and at most one server runs at a time, which bounds the cost and lets the limits live in memory.
"""

from __future__ import annotations

from pathlib import Path

import modal

from preflight.paths import INDEX_DIR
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
    .run_commands(f"hf download {MODEL.hub_id} --revision {MODEL.revision}")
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


@app.function(
    image=image,
    gpu="T4",
    cpu=2,
    memory=4096,
    volumes={str(PILOT): pilot},
    max_containers=1,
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
    config = ROOT / "configs" / "product_cuda.yaml"
    load = partial(SearchService.load, config, traces=log.traces)
    return create_app(load, log=log, limit=RateLimit())
