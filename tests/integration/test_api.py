"""The web API, called in-process with a fake ranker. No network, index or model."""

from __future__ import annotations

import asyncio
import socket
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from pytest_socket import SocketBlockedError, disable_socket, enable_socket

pytest.importorskip("fastapi")

from preflight.api import main
from preflight.api.main import create_app
from tests.asgi import Reply, call, with_app
from tests.unit.test_service import make_service


@pytest.fixture(autouse=True)
def _network_stays_blocked() -> None:
    """An event loop wakes itself through a local Unix socket. Internet sockets still raise."""
    enable_socket()  # undoes the stricter block, which the next line replaces
    disable_socket(allow_unix_socket=True)


def test_the_network_is_still_blocked() -> None:
    with pytest.raises(SocketBlockedError), pytest.warns(UserWarning, match="socket"):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM)


@pytest.fixture
def ask(tmp_path: Path) -> Callable[..., Reply]:
    app = create_app(lambda: make_service(tmp_path, ["ntrs-1-2", "std-S-1"]))

    def run(method: str, path: str, body: Any = None) -> Reply:
        return with_app(app, lambda: call(app, method, path, body))

    return run


def test_search(ask: Callable[..., Reply]) -> None:
    status, body = ask("POST", "/search", {"query": "  bolt loads ", "k": 5})
    assert status == 200
    assert body["query"] == "bolt loads"
    assert [r["source"]["doc_id"] for r in body["results"]] == ["ntrs-1", "std-S"]
    assert body["results"][1]["passages"][0]["url"] == "https://x/s.pdf#page=9"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"query": ""},
        {"query": "   "},
        {"query": "x" * 501},
        {"query": "x", "k": 0},
        {"query": "x", "k": 21},
        {"query": "x", "extra": 1},
    ],
)
def test_bad_searches_are_refused(ask: Callable[..., Reply], body: dict[str, Any]) -> None:
    assert ask("POST", "/search", body)[0] == 422


def test_review_answers_every_item_in_order(ask: Callable[..., Reply]) -> None:
    status, body = ask("POST", "/review", {"items": ["one", "two"], "k": 1})
    assert status == 200
    assert [i["query"] for i in body["items"]] == ["one", "two"]
    assert [len(i["results"]) for i in body["items"]] == [1, 1]


@pytest.mark.parametrize("items", [[], [""], ["x"] * 11])
def test_bad_reviews_are_refused(ask: Callable[..., Reply], items: list[str]) -> None:
    assert ask("POST", "/review", {"items": items})[0] == 422


def test_doc(ask: Callable[..., Reply]) -> None:
    status, body = ask("GET", "/doc/std-S-1")
    assert (status, body["locator"]) == (200, "clause 4.1, PDF p. 9")
    assert ask("GET", "/doc/nope-1")[0] == 404


def test_health(ask: Callable[..., Reply]) -> None:
    status, body = ask("GET", "/health")
    assert (status, body["documents"], body["passages"]) == (200, 2, 7)


def test_a_long_queue_is_refused_and_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "MAX_WAITING", 2)
    release = threading.Event()

    def load() -> Any:
        service = make_service(tmp_path, ["ntrs-1-2"])
        answer = service.search

        def slow(text: str, k: int) -> Any:
            if text == "slow":
                release.wait(5)
            return answer(text, k)

        service.search = slow
        return service

    app = create_app(load)

    async def work() -> list[int]:
        def search(text: str) -> Awaitable[Reply]:
            return call(app, "POST", "/search", {"query": text})

        busy = [asyncio.ensure_future(search("slow")) for _ in range(2)]
        await asyncio.sleep(0.05)
        refused = (await search("next"))[0]
        release.set()
        finished = [status for status, _ in await asyncio.gather(*busy)]
        return [refused, *finished, (await search("after"))[0]]

    assert with_app(app, work) == [503, 200, 200, 200]


def test_a_failed_start_stops_the_server() -> None:
    def broken() -> Any:
        raise FileNotFoundError("no index")

    app = create_app(broken)
    with pytest.raises((RuntimeError, FileNotFoundError), match="no index"):
        with_app(app, lambda: call(app, "GET", "/health"))


def test_half_an_emoji_is_searched_not_a_crash(ask: Callable[..., Reply]) -> None:
    status, body = ask("POST", "/search", {"query": "bolt \ud800"})
    assert (status, body["query"]) == (200, "bolt ?")


def test_health_answers_while_the_queue_is_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "MAX_WAITING", 0)
    app = create_app(lambda: make_service(tmp_path, []))
    assert with_app(app, lambda: call(app, "GET", "/health"))[0] == 200


def test_a_review_stops_when_its_reader_leaves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def gone(_: Any) -> bool:
        return True

    monkeypatch.setattr(main.Request, "is_disconnected", gone)
    app = create_app(lambda: make_service(tmp_path, ["ntrs-1-2"]))
    body = {"items": ["one", "two"]}
    assert with_app(app, lambda: call(app, "POST", "/review", body)) == (200, {"items": []})
