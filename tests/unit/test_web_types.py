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
from scripts import render_examples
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
    "Saved",
    "Stats",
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


def test_the_website_cuts_text_where_the_server_does() -> None:
    text = (WEB / "lib" / "api.ts").read_text()
    for name in ("MAX_QUERY", "MAX_ITEMS", "MAX_COMMENT"):
        assert f"export const {name} = {getattr(models, name)};" in text


def test_every_example_has_saved_results() -> None:
    """Run `python -m scripts.render_examples` if this fails."""
    saved = [
        models.SearchResponse.model_validate(r) for r in json.loads(render_examples.OUT.read_text())
    ]
    assert [r.query for r in saved] == render_examples.questions()
    assert all(r.results and r.config_id == "product" for r in saved)
    # A saved result is nobody's search, so it can't collect feedback.
    assert all(r.trace_id is None for r in saved)


def test_the_pages_show_the_committed_results() -> None:
    """Run `uv run python -m scripts.render_web` if this fails."""
    for name, text in files().items():
        assert json.loads((OUT / name).read_text()) == json.loads(text)
