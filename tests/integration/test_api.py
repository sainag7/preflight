"""The web API, called in-process with a fake ranker. No network, index or model."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from pytest_socket import SocketBlockedError, disable_socket, enable_socket

pytest.importorskip("fastapi")

from preflight.api import main
from preflight.api.answers import CONFIG
from preflight.api.main import create_app
from preflight.config import AnswerConfig, ModelConfig
from preflight.generate.answerer import Answerer
from preflight.trace.store import TraceStore
from tests.asgi import Reply, call, with_app
from tests.fakes import ScriptedLLM, reply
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


def answering(
    tmp_path: Path, llm: ScriptedLLM, ids: list[str], load: Callable[[], Any] | None = None
) -> Any:
    config = AnswerConfig.from_yaml(CONFIG).model_copy(
        update={"writer": model("writer"), "checker": model("checker"), "min_confidence": 0.0}
    )
    return create_app(
        load or (lambda: make_service(tmp_path, ids)),
        lambda: Answerer(llm, config, TraceStore(tmp_path / "traces.sqlite")),
    )


def model(name: str) -> ModelConfig:
    return ModelConfig(name=name, max_tokens=10, effort="low")


WRITTEN = reply(
    {
        "can_answer": True,
        "sentences": [
            {"text": "Bolts shall hold.", "sources": [2]},
            {"text": "It was fired.", "sources": [1, 2]},
        ],
    }
)


def test_an_answer_arrives_before_its_check_and_numbers_its_sources(tmp_path: Path) -> None:
    llm = ScriptedLLM(writer=[WRITTEN], checker=[reply({"reason": "r", "supported": True})])
    app = answering(tmp_path, llm, ["ntrs-1-2", "std-S-1"])
    status, (first, last) = with_app(
        app, lambda: call(app, "POST", "/answer", {"query": "bolts"}, events=True)
    )
    assert status == 200
    assert [first["done"], last["done"]] == [False, True]
    assert [s["support"] for s in first["sentences"]] == ["unverified"] * 2
    assert [s["support"] for s in last["sentences"]] == ["supported"] * 2
    # Numbered in reading order, not in the order the writer saw them.
    assert [s["sources"] for s in last["sentences"]] == [[1], [2, 1]]
    assert [s["passage_id"] for s in last["sources"]] == ["std-S-1", "ntrs-1-2"]
    assert last["sources"][0]["url"] == "https://x/s.pdf#page=9"
    assert first["trace_id"] == last["trace_id"]


def test_no_answer_is_one_event(tmp_path: Path) -> None:
    app = answering(tmp_path, ScriptedLLM(writer=[TimeoutError()]), ["ntrs-1-2"])
    status, events = with_app(
        app, lambda: call(app, "POST", "/answer", {"query": "bolts"}, events=True)
    )
    assert (status, [e["outcome"] for e in events], events[0]["done"]) == (200, ["failed"], True)


def test_without_a_budget_the_server_says_so(ask: Callable[..., Reply]) -> None:
    assert ask("GET", "/health")[1]["answers"] is False
    assert ask("POST", "/answer", {"query": "bolts"})[0] == 501


def test_searches_go_on_while_an_answer_is_written(tmp_path: Path) -> None:
    release = threading.Event()

    class Slow(ScriptedLLM):
        def complete(self, **request: Any) -> Any:
            release.wait(5)
            return super().complete(**request)

    app = answering(tmp_path, Slow(writer=[reply(None)]), ["ntrs-1-2"])

    async def work() -> tuple[int, int, int]:
        writing = [
            asyncio.ensure_future(call(app, "POST", "/answer", {"query": f"q{n}"}, events=True))
            for n in range(main.MAX_WRITING)
        ]
        await asyncio.sleep(0.1)
        search = (await call(app, "POST", "/search", {"query": "bolts"}))[0]
        extra = (await call(app, "POST", "/answer", {"query": "one more"}))[0]
        release.set()
        await asyncio.gather(*writing)
        after = (await call(app, "POST", "/answer", {"query": "later"}, events=True))[0]
        return search, extra, after

    assert with_app(app, work) == (200, 503, 200)


def test_every_verdict_reaches_its_own_sentence(tmp_path: Path) -> None:
    rows = [("Right.", [1]), ("No source.", []), ("Wrong.", [2]), ("Unclear.", [1])]
    draft = reply({"can_answer": True, "sentences": [{"text": t, "sources": n} for t, n in rows]})

    class Judge(ScriptedLLM):
        def complete(self, **request: Any) -> Any:
            if request["model"] == "writer":
                return draft
            sentence = json.loads(request["prompt"])["sentence"]
            if sentence == "Unclear.":
                raise TimeoutError
            return reply({"reason": "r", "supported": sentence == "Right."})

    app = answering(tmp_path, Judge(), ["ntrs-1-2", "std-S-1"])
    _, (_, last) = with_app(
        app, lambda: call(app, "POST", "/answer", {"query": "bolts"}, events=True)
    )
    assert [(s["text"], s["support"]) for s in last["sentences"]] == [
        ("Right.", "supported"),
        ("No source.", "unsupported"),
        ("Wrong.", "unsupported"),
        ("Unclear.", "unverified"),
    ]


def test_a_burst_cannot_get_past_the_limit(tmp_path: Path) -> None:
    app = answering(tmp_path, ScriptedLLM(writer=[TimeoutError()]), ["ntrs-1-2"])

    async def work() -> list[int]:
        asked = [call(app, "POST", "/answer", {"query": f"q{n}"}, events=True) for n in range(12)]
        return [status for status, _ in await asyncio.gather(*asked)]

    assert sorted(with_app(app, work)) == [200] * main.MAX_WRITING + [503] * 8


@pytest.mark.parametrize(("stage", "paid"), [("search", []), ("writing", ["writer"])])
def test_nothing_more_is_bought_for_a_reader_who_left(
    tmp_path: Path, stage: str, paid: list[str]
) -> None:
    go_on = threading.Event()

    class Slow(ScriptedLLM):
        def complete(self, **request: Any) -> Any:
            found = super().complete(**request)
            go_on.wait(5)
            return found

    llm = Slow(writer=[WRITTEN], checker=[reply({"reason": "r", "supported": True})])
    ids = ["ntrs-1-2", "std-S-1"]

    def load() -> Any:
        service = make_service(tmp_path, ids)
        prepare = service.prepare

        def slow(text: str, n: int) -> Any:
            if stage == "search":
                go_on.wait(5)
            return prepare(text, n)

        service.prepare = slow
        return service

    app = answering(tmp_path, llm, ids, load)

    async def work() -> int:
        leave = asyncio.Event()
        asked = asyncio.ensure_future(
            call(app, "POST", "/answer", {"query": "bolts"}, events=True, leave=leave)
        )
        await asyncio.sleep(0.1)
        leave.set()
        go_on.set()
        await asyncio.wait([asked])
        await asyncio.sleep(0.1)
        # The place is free again.
        return (await call(app, "GET", "/health"))[0]

    assert with_app(app, work) == 200
    assert [c["model"] for c in llm.calls] == paid


def test_answers_are_never_held_back_by_a_proxy(tmp_path: Path) -> None:
    app = answering(tmp_path, ScriptedLLM(writer=[TimeoutError()]), ["ntrs-1-2"])
    headers: list[tuple[bytes, bytes]] = []

    async def spy(scope: Any, receive: Any, send: Any) -> None:
        async def watched(message: Any) -> None:
            headers.extend(message.get("headers", []))
            await send(message)

        await app(scope, receive, watched)

    with_app(app, lambda: call(spy, "POST", "/answer", {"query": "bolts"}, events=True))
    assert dict(headers)[b"cache-control"] == b"no-cache, no-transform"
