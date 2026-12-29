"""The search API: uv run --extra bench --extra product uvicorn preflight.api.main:app

Runs on this machine only. Rate limits and everything else a public site needs come with deployment.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from functools import partial
from typing import TypeVar

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from preflight.api.answers import Writer, load_writer, view
from preflight.api.models import (
    AnswerRequest,
    Health,
    PassageView,
    ReviewRequest,
    ReviewResponse,
    SearchRequest,
    SearchResponse,
)
from preflight.api.service import SearchService
from preflight.paths import REPO_ROOT, TRACES
from preflight.trace.record import Trace
from preflight.trace.store import TraceStore

CONFIG = REPO_ROOT / "configs" / "product.yaml"
# Searches waiting for their turn. Beyond this, "busy" now beats an answer much later.
MAX_WAITING = 20
# Answers being written at once. Each one costs money and takes several seconds.
MAX_WRITING = 4

T = TypeVar("T")


def create_app(
    load: Callable[[], SearchService] | None = None,
    load_answers: Callable[[], Writer | None] | None = None,
) -> FastAPI:
    """The arguments are replaced in tests, which have no index, no model and no budget. With a fake
    search and no fake writer, there are no answers."""
    if load is None:
        load = partial(SearchService.load, CONFIG, traces=TraceStore(TRACES))
        load_answers = load_answers or load_writer
    worker: ThreadPoolExecutor | None = None
    writers: ThreadPoolExecutor | None = None
    answers: Writer | None = None
    writing = 0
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

    async def write(work: Callable[[], Trace]) -> Trace:
        nonlocal writing
        assert writers is not None
        writing += 1
        job = asyncio.get_running_loop().run_in_executor(writers, work)

        def finished(_: object) -> None:
            nonlocal writing
            writing -= 1

        # Counted until the thread is done, even if the reader has gone: it is still being paid for.
        job.add_done_callback(finished)
        return await asyncio.shield(job)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        nonlocal worker, writers, service, answers
        # One thread owns the search engine. SQLite connections belong to the thread that opened
        # them, and two searches on one GPU would only slow each other down.
        worker = ThreadPoolExecutor(1)

        def start() -> SearchService:
            loaded = load()
            loaded.warm_up()
            return loaded

        service = await asyncio.get_running_loop().run_in_executor(worker, start)
        answers = load_answers() if load_answers else None
        # Apart from the search thread, or one person's answer would hold up everyone's search.
        writers = ThreadPoolExecutor(MAX_WRITING)
        yield
        writers.shutdown()
        worker.shutdown()

    app = FastAPI(title="PreFlight search", version="0.1", lifespan=lifespan)

    @app.get("/health")
    async def health() -> Health:
        # Answers at once even when the queue is full: busy is not broken.
        assert service is not None
        return service.health(answers=answers is not None)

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

    @app.post("/answer")
    async def answer(request: AnswerRequest) -> StreamingResponse:
        """Server-sent events: the answer once it is written, then again once it is checked."""
        writer = answers
        if writer is None:
            raise HTTPException(501, "This server only searches. It has no budget for answers.")
        if writing >= MAX_WRITING:
            raise HTTPException(503, "Too many answers are being written. Try again shortly.")
        prepared = await run(lambda s: s.prepare(request.query, writer.config.passages))
        trace = await write(lambda: writer.write(prepared.found))

        async def events() -> AsyncIterator[str]:
            unchecked = trace.outcome == "answered"
            yield _event(view(trace, prepared.views, done=not unchecked))
            if unchecked:
                checked = await write(lambda: writer.check(trace))
                yield _event(view(checked, prepared.views, done=True))

        # "no-transform" stops a proxy from holding events back to compress them.
        headers = {"Cache-Control": "no-cache, no-transform"}
        return StreamingResponse(events(), media_type="text/event-stream", headers=headers)

    @app.get("/doc/{passage_id}")
    async def doc(passage_id: str) -> PassageView:
        try:
            return await run(lambda s: s.passage(passage_id))
        except KeyError:
            raise HTTPException(404, "There is no passage with this ID.") from None

    return app


def _event(body: BaseModel) -> str:
    return f"data: {body.model_dump_json()}\n\n"


# Importing this must not load a model, or a test could never import it: loading waits for startup.
app = create_app()
