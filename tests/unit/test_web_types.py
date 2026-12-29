"""The web app's types and numbers must follow the Python side, which is the source of truth."""

from __future__ import annotations

import json
import re
from typing import get_args

import pytest

pytest.importorskip("fastapi")

from pydantic import BaseModel

from preflight.api import models
from preflight.paths import REPO_ROOT
from preflight.schemas import Support
from preflight.trace.record import Outcome
from scripts.render_web import OUT, files

WEB = REPO_ROOT / "web"
SHARED = (
    "Scores",
    "PassageHit",
    "SourceInfo",
    "SourceResult",
    "SearchResponse",
    "ReviewResponse",
    "PassageView",
    "SentenceView",
    "AnswerResponse",
    "Health",
)


@pytest.mark.parametrize("name", SHARED)
def test_types_have_the_same_fields(name: str) -> None:
    model: type[BaseModel] = getattr(models, name)
    text = (WEB / "lib" / "types.ts").read_text()
    found = re.search(rf"export type {name} = \{{(.*?)\n\}};", text, re.DOTALL)
    assert found, f"{name} is missing from types.ts"
    fields = set(re.findall(r"^  (\w+):", found.group(1), re.MULTILINE))
    assert fields == set(model.model_fields)


def test_the_website_knows_every_outcome_and_verdict() -> None:
    text = (WEB / "lib" / "types.ts").read_text()
    for field, values in (("outcome", get_args(Outcome)), ("support", get_args(Support))):
        line = re.search(rf"^  {field}: (.*);$", text, re.MULTILINE)
        assert line
        assert set(re.findall(r'"(\w+)"', line[1])) == set(values)


def test_the_pages_show_the_committed_results() -> None:
    """Run `uv run python -m scripts.render_web` if this fails."""
    for name, text in files().items():
        assert json.loads((OUT / name).read_text()) == json.loads(text)
