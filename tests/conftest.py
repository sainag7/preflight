from __future__ import annotations

import json
from pathlib import Path

import pytest

from preflight.schemas import Passage, Query

MINI = Path(__file__).parent / "fixtures" / "stella_mini"


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.fixture(scope="session")
def passages() -> list[Passage]:
    out = []
    for row in _jsonl(MINI / "corpus.jsonl"):
        doc_id, ordinal = row["_id"].removesuffix(".txt").rsplit("_", 1)
        out.append(
            Passage(
                passage_id=row["_id"],
                doc_id=doc_id,
                text=row["text"],
                source="stella",
                ordinal=int(ordinal),
            )
        )
    return out


@pytest.fixture(scope="session")
def queries() -> list[Query]:
    return [
        Query(
            query_id=row["_id"],
            text=row["text"],
            qtype=row["metadata"]["query_type"],
            intent=row["metadata"]["query_intention"],
            group_id=row["_id"].split("_", 1)[1],
        )
        for row in _jsonl(MINI / "queries_en.jsonl")
    ]


@pytest.fixture(scope="session")
def qrels() -> dict[str, str]:
    """query_id -> the single relevant passage_id, as in STELLA."""
    rows = (MINI / "qrels" / "test.tsv").read_text().splitlines()[1:]
    return {q: p for q, p, _ in (r.split("\t") for r in rows)}
