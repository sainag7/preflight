from __future__ import annotations

from pathlib import Path

import pytest

from preflight.data.stella import iter_passages, load_qrels, load_queries
from preflight.schemas import Passage, Query

MINI = Path(__file__).parent / "fixtures" / "stella_mini"


@pytest.fixture(scope="session")
def passages() -> list[Passage]:
    return list(iter_passages(MINI))


@pytest.fixture(scope="session")
def queries() -> list[Query]:
    return load_queries(MINI)


@pytest.fixture(scope="session")
def qrels() -> dict[str, str]:
    """query_id -> the single relevant passage_id, as in STELLA."""
    return {r.query_id: r.passage_id for r in load_qrels(MINI)}
