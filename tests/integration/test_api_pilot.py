"""What a public server adds: saved feedback, counts and rate limits."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from preflight.api.answers import CONFIG
from preflight.api.limits import RateLimit
from preflight.api.main import CLIENT, create_app
from preflight.config import AnswerConfig
from preflight.generate.answerer import Answerer
from preflight.trace.pilot import PilotLog
from tests.asgi import Reply, call, with_app
from tests.fakes import ScriptedLLM
from tests.integration.test_api import _network_stays_blocked  # noqa: F401
from tests.unit.test_service import make_service

Ask = Callable[..., Reply]


def asker(tmp_path: Path, log: PilotLog | None, limit: RateLimit | None = None) -> Ask:
    traces = log.traces if log else None
    app = create_app(lambda: make_service(tmp_path, ["ntrs-1-2"], traces), log=log, limit=limit)

    def ask(method: str, path: str, body: Any = None, who: str = "a") -> Reply:
        return with_app(app, lambda: call(app, method, path, body, headers={CLIENT: who}))

    return ask


@pytest.fixture
def log(tmp_path: Path) -> PilotLog:
    return PilotLog.start(tmp_path / "pilot")


def test_feedback_is_saved_with_its_search(tmp_path: Path, log: PilotLog) -> None:
    ask = asker(tmp_path, log)
    trace_id = ask("POST", "/search", {"query": "bolts"}, who="203.0.113.7")[1]["trace_id"]
    body = {"trace_id": trace_id, "helpful": True, "comment": " Found it "}
    assert ask("POST", "/feedback", body, who="203.0.113.7") == (200, {"saved": True})
    (saved,) = log.feedback()
    assert (saved.trace_id, saved.helpful, saved.comment) == (trace_id, True, "Found it")
    assert [t.query for t in log] == ["bolts"]
    # The website promises that addresses are never saved.
    files = list((tmp_path / "pilot").iterdir())
    assert files
    assert all(b"203.0.113.7" not in f.read_bytes() for f in files)


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"trace_id": "0" * 32, "helpful": True}, 404),
        ({"trace_id": "x", "helpful": True}, 422),
        ({"trace_id": "0" * 32}, 422),
        ({"trace_id": "0" * 32, "helpful": True, "comment": "x" * 1001}, 422),
    ],
)
def test_bad_feedback_is_refused(
    tmp_path: Path, log: PilotLog, body: dict[str, Any], status: int
) -> None:
    assert asker(tmp_path, log)("POST", "/feedback", body)[0] == status
    assert log.feedback() == []


def test_feedback_that_could_not_be_saved_says_so(
    tmp_path: Path, log: PilotLog, monkeypatch: pytest.MonkeyPatch
) -> None:
    ask = asker(tmp_path, log)
    trace_id = ask("POST", "/search", {"query": "bolts"})[1]["trace_id"]

    def full(_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(log, "save", full)
    assert ask("POST", "/feedback", {"trace_id": trace_id, "helpful": True})[0] == 503


def test_stats_count_without_showing_a_question(tmp_path: Path, log: PilotLog) -> None:
    ask = asker(tmp_path, log)
    empty = ask("GET", "/stats")[1]
    assert (empty["searches"], empty["p50_ms"]) == (0, None)
    ids = [ask("POST", "/search", {"query": "secret"})[1]["trace_id"] for _ in range(3)]
    ask("POST", "/feedback", {"trace_id": ids[0], "helpful": True})
    ask("POST", "/feedback", {"trace_id": ids[1], "helpful": False, "comment": "secret"})
    status, body = ask("GET", "/stats")
    assert status == 200
    assert body == {
        "searches": 3,
        "p50_ms": 5.0,
        "p95_ms": 5.0,
        "feedback": 2,
        "helpful": 1,
        "spent_today_usd": 0,
        "unreadable_files": 0,
    }


def test_a_server_that_saves_nothing_says_so(tmp_path: Path) -> None:
    ask = asker(tmp_path, None)
    assert ask("POST", "/search", {"query": "bolts"})[1]["trace_id"] is None
    assert ask("GET", "/stats")[0] == 501
    assert ask("POST", "/feedback", {"trace_id": "0" * 32, "helpful": True})[0] == 501


def test_one_address_cannot_use_up_the_server(tmp_path: Path, log: PilotLog) -> None:
    ask = asker(tmp_path, log, RateLimit(per_minute=2))
    search = ("POST", "/search", {"query": "bolts"})
    assert [ask(*search)[0] for _ in range(3)] == [200, 200, 429]
    assert ask(*search, who="b")[0] == 200
    assert ask("POST", "/review", {"items": ["x", "y", "z"]}, who="c")[0] == 429


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/health", None),
        ("GET", "/stats", None),
        ("GET", "/doc/ntrs-1-2", None),
        ("POST", "/search", {"query": "x"}),
        ("POST", "/review", {"items": ["x"]}),
        ("POST", "/answer", {"query": "x"}),
        ("POST", "/feedback", {"trace_id": "0" * 32, "helpful": True}),
    ],
)
def test_nothing_is_left_without_a_limit(
    tmp_path: Path, log: PilotLog, method: str, path: str, body: Any
) -> None:
    limit = RateLimit(per_minute=1)
    traces = log.traces
    app = create_app(
        lambda: make_service(tmp_path, ["ntrs-1-2"], traces),
        lambda: Answerer(ScriptedLLM(), AnswerConfig.from_yaml(CONFIG), traces),
        log=log,
        limit=limit,
    )
    headers: list[tuple[bytes, bytes]] = []

    async def spy(scope: Any, receive: Any, send: Any) -> None:
        async def watched(message: Any) -> None:
            headers.extend(message.get("headers", []))
            await send(message)

        await app(scope, receive, watched)

    limit.wait("a")
    status, _ = with_app(app, lambda: call(spy, method, path, body, headers={CLIENT: "a"}))
    assert status == 429
    assert 0 < int(dict(headers)[b"retry-after"]) <= 60


def test_every_endpoint_is_in_the_test_above(tmp_path: Path) -> None:
    app = create_app(lambda: make_service(tmp_path, []))
    assert set(app.openapi()["paths"]) == {
        "/health", "/stats", "/doc/{passage_id}", "/search", "/review", "/answer", "/feedback"
    }  # fmt: skip
