"""The search API: uv run --extra bench --extra product uvicorn preflight.api.main:app

As started here, it is for this machine only. deploy/modal_app.py adds what a public site needs:
rate limits, and a lock so that only our website can reach it.
"""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import partial
from typing import TypeVar

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse

from preflight.api.answers import Writer, load_writer, view
from preflight.api.limits import RateLimit
from preflight.api.models import (
    AnswerRequest,
    AnswerResponse,
    FeedbackRequest,
    Health,
    PassageView,
    ReviewRequest,
    ReviewResponse,
    Saved,
    SearchRequest,
    SearchResponse,
    Stats,
)
from preflight.api.service import SearchService
from preflight.paths import REPO_ROOT, TRACES
from preflight.trace.pilot import Feedback, PilotLog

CONFIG = REPO_ROOT / "configs" / "product.yaml"
# Searches waiting for their turn. Beyond this, "busy" now beats an answer much later.
MAX_WAITING = 20
# Answers being written at once. Each one costs money and takes several seconds.
MAX_WRITING = 4
# Set by our website, which is the only caller that a public server lets in.
CLIENT = "x-preflight-client"

T = TypeVar("T")


class Job:
    """An answer on its way to one reader."""

    def __init__(self, connection: Request) -> None:
        self._connection = connection
        self._streaming = False
        self._gone = False
        # Each version of the answer, then None. An error takes the place of what it prevented.
        self.ready: asyncio.Queue[AnswerResponse | Exception | None] = asyncio.Queue()

    async def abandoned(self) -> bool:
        # Once the reply has started, the web framework listens for the reader leaving, and closes
        # `events`. Two listeners would take each other's message.
        return self._gone if self._streaming else await self._connection.is_disconnected()

    def events(self, first: AnswerResponse | None) -> AsyncIterator[str]:
        self._streaming = True
        return self._events(first)

    async def _events(self, update: AnswerResponse | Exception | None) -> AsyncIterator[str]:
        try:
            while update is not None:
                if isinstance(update, Exception):
                    raise update
                yield f"data: {update.model_dump_json()}\n\n"
                update = await self.ready.get()
        finally:
            self._gone = True


def create_app(
    load: Callable[[], SearchService] | None = None,
    load_answers: Callable[[], Writer | None] | None = None,
    log: PilotLog | None = None,
    limit: RateLimit | None = None,
) -> FastAPI:
    """The arguments are replaced in tests, which have no index, no model and no budget. With a fake
    search and no fake writer, there are no answers. Without `limit`, nobody is slowed down."""
    if load is None:
        # A search trace isn't worth holding up everyone's search for a locked file, so the log
        # waits only briefly.
        log = log or PilotLog(TRACES)
        load = partial(SearchService.load, CONFIG, traces=log.traces)
        load_answers = load_answers or load_writer
    worker: ThreadPoolExecutor | None = None
    writers: ThreadPoolExecutor | None = None
    answers: Writer | None = None
    writing = 0
    running: set[asyncio.Task[None]] = set()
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

    def allow(connection: Request, cost: int = 1) -> None:
        """Called by every endpoint. Each call also forgets old addresses, so none outstays its hour
        because of requests that weren't counted."""
        if limit and (seconds := limit.wait(connection.headers.get(CLIENT, "unknown"), cost)):
            headers = {"Retry-After": str(seconds)}
            raise HTTPException(429, "Too many searches from one address.", headers)

    async def produce(query: str, writer: Writer, job: Job) -> None:
        """One answer from search to check. It holds its place until it is done, even if the reader
        has gone, because a call that is under way is still being paid for."""
        nonlocal writing
        loop = asyncio.get_running_loop()
        try:
            prepared = await run(lambda s: s.prepare(query, writer.config.passages))
            if await job.abandoned():
                return
            trace = await loop.run_in_executor(writers, writer.write, prepared.found)
            unchecked = trace.outcome == "answered"
            job.ready.put_nowait(view(trace, prepared.views, done=not unchecked))
            if unchecked and not await job.abandoned():
                checked = await loop.run_in_executor(writers, writer.check, trace)
                job.ready.put_nowait(view(checked, prepared.views, done=True))
        except Exception as error:
            job.ready.put_nowait(error)
        finally:
            writing -= 1
            job.ready.put_nowait(None)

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
    async def health(connection: Request) -> Health:
        allow(connection)
        # Answers at once even when the queue is full: busy is not broken.
        assert service is not None
        return service.health(answers=answers is not None)

    @app.post("/search")
    async def search(request: SearchRequest, connection: Request) -> SearchResponse:
        allow(connection)
        return await run(lambda s: s.search(request.query, request.k))

    @app.post("/review")
    async def review(request: ReviewRequest, connection: Request) -> ReviewResponse:
        allow(connection, len(request.items))
        # One job per item, so a long list lets other people's searches in between.
        found: list[SearchResponse] = []
        for item in request.items:
            # Nobody is left to read the rest.
            if await connection.is_disconnected():
                break
            found.append(await run(lambda s, item=item: s.search(item, request.k)))
        return ReviewResponse(items=found)

    @app.post("/answer")
    async def answer(request: AnswerRequest, connection: Request) -> StreamingResponse:
        """Server-sent events: the answer once it is written, then again once it is checked."""
        nonlocal writing
        if answers is None:
            raise HTTPException(501, "This server only searches. It has no budget for answers.")
        allow(connection)
        if writing >= MAX_WRITING:
            raise HTTPException(503, "Too many answers are being written. Try again shortly.")
        # Taken before the search, or a burst would all get in while they wait for it.
        writing += 1
        job = Job(connection)
        task = asyncio.create_task(produce(request.query, answers, job))
        # The event loop keeps only weak references to tasks.
        running.add(task)
        task.add_done_callback(running.discard)
        # Waited for here, so that a failure still gets its own status code.
        first = await job.ready.get()
        if isinstance(first, Exception):
            raise first
        # "no-transform" stops a proxy from holding events back to compress them.
        headers = {"Cache-Control": "no-cache, no-transform"}
        return StreamingResponse(job.events(first), media_type="text/event-stream", headers=headers)

    @app.post("/feedback")
    async def feedback(request: FeedbackRequest, connection: Request) -> Saved:
        allow(connection)
        if log is None:
            raise HTTPException(501, "This server saves no feedback.")
        try:
            if not await asyncio.to_thread(log.knows, request.trace_id):
                raise HTTPException(404, "There is no search with this ID.")
            entry = Feedback(created_at=datetime.now(UTC), **request.model_dump())
            await asyncio.to_thread(log.save, entry)
        except (sqlite3.Error, OSError):
            # Never "saved" when it wasn't.
            raise HTTPException(503, "The feedback could not be saved. Try again.") from None
        return Saved(saved=True)

    @app.get("/stats")
    async def stats(connection: Request) -> Stats:
        allow(connection)
        if log is None:
            raise HTTPException(501, "This server saves nothing to count.")
        return await asyncio.to_thread(count, log)

    @app.get("/doc/{passage_id}")
    async def doc(passage_id: str, connection: Request) -> PassageView:
        allow(connection)
        try:
            return await run(lambda s: s.passage(passage_id))
        except KeyError:
            raise HTTPException(404, "There is no passage with this ID.") from None

    return app


def count(log: PilotLog) -> Stats:
    times, opinions = log.search_ms(), log.feedback()
    p50, p95 = (float(np.percentile(times, p)) if times else None for p in (50, 95))
    return Stats(
        searches=len(times),
        p50_ms=p50,
        p95_ms=p95,
        feedback=len(opinions),
        helpful=sum(f.helpful for f in opinions),
        spent_today_usd=log.spent_today(),
        unreadable_files=log.unreadable(),
    )


# Importing this must not load a model, or a test could never import it: loading waits for startup.
app = create_app()
