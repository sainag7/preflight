"""The search API: uv run --extra bench --extra product uvicorn preflight.api.main:app

Runs on this machine only. Rate limits and everything else a public site needs come with deployment.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import TypeVar

from fastapi import FastAPI, HTTPException, Request

from preflight.api.models import (
    Health,
    PassageView,
    ReviewRequest,
    ReviewResponse,
    SearchRequest,
    SearchResponse,
)
from preflight.api.service import SearchService
from preflight.paths import REPO_ROOT

CONFIG = REPO_ROOT / "configs" / "product.yaml"
# Searches waiting for their turn. Beyond this, "busy" now beats an answer much later.
MAX_WAITING = 20

T = TypeVar("T")


def create_app(load: Callable[[], SearchService] | None = None) -> FastAPI:
    """`load` is replaced in tests, which have no index and no model."""
    load = load or (lambda: SearchService.load(CONFIG))
    worker: ThreadPoolExecutor | None = None
    service: SearchService | None = None
    waiting = 0

    async def run(work: Callable[[SearchService], T]) -> T:
        nonlocal waiting
        assert worker is not None
        assert service is not None
        if waiting >= MAX_WAITING:
            raise HTTPException(503, "Search is busy. Try again in a few seconds.")
        waiting += 1
        try:
            return await asyncio.get_running_loop().run_in_executor(worker, work, service)
        finally:
            waiting -= 1

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        nonlocal worker, service
        # One thread owns the search engine. SQLite connections belong to the thread that opened
        # them, and two searches on one GPU would only slow each other down.
        worker = ThreadPoolExecutor(1)

        def start() -> SearchService:
            loaded = load()
            # The first search compiles GPU kernels, which no user should have to wait for.
            loaded.search("vibration test", 1)
            return loaded

        service = await asyncio.get_running_loop().run_in_executor(worker, start)
        yield
        worker.shutdown()

    app = FastAPI(title="PreFlight search", version="0.1", lifespan=lifespan)

    @app.get("/health")
    async def health() -> Health:
        # Answers at once even when the queue is full: busy is not broken.
        assert service is not None
        return service.health()

    @app.post("/search")
    async def search(request: SearchRequest) -> SearchResponse:
        return await run(lambda s: s.search(request.query, request.k))

    @app.post("/review")
    async def review(request: ReviewRequest, connection: Request) -> ReviewResponse:
        # One job per item, so a long list lets other people's searches in between.
        found: list[SearchResponse] = []
        for item in request.items:
            # Nobody is left to read the rest.
            if await connection.is_disconnected():
                break
            found.append(await run(lambda s, item=item: s.search(item, request.k)))
        return ReviewResponse(items=found)

    @app.get("/doc/{passage_id}")
    async def doc(passage_id: str) -> PassageView:
        try:
            return await run(lambda s: s.passage(passage_id))
        except KeyError:
            raise HTTPException(404, "There is no passage with this ID.") from None

    return app


# Importing this must not load a model, or a test could never import it: loading waits for startup.
app = create_app()
