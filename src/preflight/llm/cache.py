"""Saves each LLM response on disk, so repeating a run costs nothing and gives the same result.

Models don't return the same text twice, so without this a rerun could not reproduce a table.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from preflight.schemas import LLMResponse


def request_key(request: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()


class DiskCache:
    def __init__(self, root: Path) -> None:
        self._root = root

    def get(self, request: Mapping[str, Any]) -> LLMResponse | None:
        path = self._path(request)
        if not path.exists():
            return None
        return LLMResponse.model_validate(json.loads(path.read_text())["response"])

    def put(self, request: Mapping[str, Any], response: LLMResponse) -> None:
        path = self._path(request)
        path.parent.mkdir(parents=True, exist_ok=True)
        # The request is stored too, so a saved answer can be read and checked on its own.
        body = {"request": request, "response": response.model_dump()}
        # Renamed into place, so a crash can't leave half a file that later fails to load. The
        # random name keeps threads that ask the same thing from sharing one partial file.
        partial = path.with_suffix(f".{uuid.uuid4().hex}.partial")
        partial.write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n")
        partial.rename(path)

    def _path(self, request: Mapping[str, Any]) -> Path:
        key = request_key(request)
        return self._root / key[:2] / f"{key}.json"
