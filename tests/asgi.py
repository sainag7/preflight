"""Calls a web app in-process, without the extra library that the usual test client needs."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any

App = Callable[..., Coroutine[Any, Any, None]]
Reply = tuple[int, Any]


async def call(
    app: App,
    method: str,
    path: str,
    body: Any = None,
    *,
    events: bool = False,
    leave: asyncio.Event | None = None,
    headers: dict[str, str] | None = None,
) -> Reply:
    """`events` reads a stream of server-sent events into a list. The reader leaves at `leave`."""
    sent: list[dict[str, Any]] = []
    raw = b"" if body is None else json.dumps(body).encode()

    received = False

    async def receive() -> dict[str, Any]:
        nonlocal received
        if received:
            await (leave or asyncio.Event()).wait()
            return {"type": "http.disconnect"}
        received = events
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [
            (b"content-type", b"application/json"),
            (b"host", b"test"),
            *[(name.encode(), value.encode()) for name, value in (headers or {}).items()],
        ],
        "client": ("127.0.0.1", 1),
        "server": ("test", 80),
    }
    await app(scope, receive, send)
    content = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    if events:
        blocks = [b for b in content.decode().split("\n\n") if b]
        return sent[0]["status"], [json.loads(b.removeprefix("data: ")) for b in blocks]
    return sent[0]["status"], json.loads(content)


def with_app[T](app: App, work: Callable[[], Awaitable[T]]) -> T:
    """Run `work` between the app's startup and shutdown."""

    async def main() -> T:
        inbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        outbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        lifespan = asyncio.create_task(app({"type": "lifespan"}, inbox.get, outbox.put))
        await inbox.put({"type": "lifespan.startup"})
        started = await outbox.get()
        if started["type"] != "lifespan.startup.complete":
            raise RuntimeError(started.get("message"))
        try:
            return await work()
        finally:
            await inbox.put({"type": "lifespan.shutdown"})
            await lifespan

    return asyncio.run(main())
