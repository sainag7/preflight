"""Downloads stay polite, are never repeated, and never leave half a file."""

from __future__ import annotations

import io
import urllib.error
from email.message import Message
from http.client import HTTPException
from pathlib import Path

import pytest

from preflight.data import fetch
from preflight.data.fetch import USER_AGENT, Fetcher


class Clock:
    """Time that moves only when something sleeps."""

    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def http_error(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = Message()
    if retry_after:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError("https://example.test", code, "no", headers, None)


def make(responses: list[bytes | Exception], clock: Clock, offline: bool = False) -> Fetcher:
    def opener(_: str) -> bytes:
        response = responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    return Fetcher(opener, sleep=clock.sleep, clock=lambda: clock.now, offline=offline)


def test_a_cached_file_is_not_downloaded_again(tmp_path: Path) -> None:
    fetcher = make([b"one"], Clock())
    path = tmp_path / "a" / "file.json"
    assert fetcher.get("u", path) == b"one"
    assert fetcher.get("u", path) == b"one"
    assert fetcher.requests == 1
    assert [p.name for p in path.parent.iterdir()] == ["file.json"]


def test_requests_start_at_least_a_second_apart(tmp_path: Path) -> None:
    clock = Clock()
    fetcher = make([b"1", b"2", b"3"], clock)
    for n in range(3):
        fetcher.get("u", tmp_path / str(n))
    assert clock.now == 102.0


def test_a_server_fault_is_tried_again_and_not_cached(tmp_path: Path) -> None:
    clock = Clock()
    fetcher = make([http_error(503), TimeoutError(), b"fine"], clock)
    assert fetcher.get("u", tmp_path / "f") == b"fine"
    assert clock.slept[0] == 5


def test_retry_after_is_respected(tmp_path: Path) -> None:
    clock = Clock()
    make([http_error(429, "120"), b"fine"], clock).get("u", tmp_path / "f")
    assert clock.slept[0] == 120


@pytest.mark.parametrize("code", [403, 404])
def test_a_refusal_is_final(tmp_path: Path, code: int) -> None:
    fetcher = make([http_error(code), b"never"], Clock())
    with pytest.raises(urllib.error.HTTPError):
        fetcher.get("u", tmp_path / "f")
    assert fetcher.requests == 1
    assert not (tmp_path / "f").exists()


def test_it_gives_up_after_four_tries(tmp_path: Path) -> None:
    fetcher = make([http_error(500)] * 4, Clock())
    with pytest.raises(urllib.error.HTTPError):
        fetcher.get("u", tmp_path / "f")
    assert fetcher.requests == 4


def test_offline_never_downloads(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        make([b"x"], Clock(), offline=True).get("u", tmp_path / "f")


def test_the_user_agent_names_no_person() -> None:
    assert "@" not in USER_AGENT
    assert "github" not in USER_AGENT.lower()


def test_a_truncated_or_huge_reply_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def reply(body: bytes, length: int) -> None:
        response = io.BytesIO(body)
        response.headers = {"Content-Length": str(length)}  # pyright: ignore[reportAttributeAccessIssue]
        monkeypatch.setattr(fetch.urllib.request, "urlopen", lambda *_, **__: response)

    monkeypatch.setattr(fetch, "MAX_BYTES", 10)
    reply(b"whole", 5)
    assert fetch.http_get("https://x") == b"whole"
    reply(b"who", 5)
    with pytest.raises(HTTPException, match="got 3 of 5"):
        fetch.http_get("https://x")
    reply(b"", 11)
    with pytest.raises(fetch.TooLarge):
        fetch.http_get("https://x")
