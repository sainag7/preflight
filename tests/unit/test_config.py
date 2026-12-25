from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from preflight.config import PipelineConfig

CONFIGS = Path(__file__).parents[2] / "configs"
ONE: dict[str, Any] = {"bm25": {"impl": "x", "top_k": 10}}
TWO: dict[str, Any] = ONE | {"dense": {"impl": "y", "top_k": 10}}


def cfg(**kw: Any) -> PipelineConfig:
    return PipelineConfig.model_validate({"id": "a", "corpus": "fixture", "retrievers": ONE} | kw)


@pytest.mark.parametrize("path", sorted(CONFIGS.glob("*.yaml")), ids=lambda p: p.name)
def test_every_committed_config_loads(path: Path):
    PipelineConfig.from_yaml(path)


@pytest.mark.parametrize(
    "bad",
    [
        {"retrievers": {}},
        {"retrievers": TWO},
        {"rewrite": {"method": "m"}},
        {"retrievers": {"bm25@rw1": ONE["bm25"]}},
        {"rerank": {"method": "m", "top_k": 5, "out_k": 10}},
        {"reranker": None},
        {"rerank": {"method": "m", "top_k": 11, "out_k": 5}},
        {
            "fusion": {"method": "m", "top_k": 100},
            "rerank": {"method": "m", "top_k": 50, "out_k": 5},
        },
        {"retrievers": {"total": ONE["bm25"]}},
        {"id": "rung/0"},
        {"id": "../escape"},
    ],
    ids=[
        "none",
        "two-no-fusion",
        "rewrite-no-fusion",
        "reserved-suffix",
        "out>top",
        "typo",
        "rerank-deeper-than-pool",
        "rerank-deeper-than-retrievers",
        "reserved-stage-name",
        "slash-in-id",
        "path-escape",
    ],
)
def test_invalid_configs_fail(bad: dict[str, Any]):
    with pytest.raises(ValidationError):
        cfg(**bad)


def test_hash_tracks_behaviour_not_name():
    assert cfg().config_hash == cfg(id="renamed").config_hash
    assert cfg().config_hash != cfg(retrievers={"bm25": {"impl": "x", "top_k": 11}}).config_hash
