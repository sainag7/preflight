"""Divides the benchmark queries into dev (for choices) and test (for reporting).

Everything written about one source document stays on one side (D-003). Otherwise a
setting tuned on dev would have already seen the documents that test asks about.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Self

from pydantic import Field, field_validator, model_validator

from preflight.schemas import Contract, Query


class Split(Contract):
    version: str = "v2"
    seed: int
    dev: tuple[str, ...] = Field(min_length=1)
    test: tuple[str, ...] = Field(min_length=1)

    @field_validator("dev", "test")
    @classmethod
    def _sorted_and_unique(cls, ids: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(ids)) != len(ids):
            raise ValueError("a query is listed twice")
        return tuple(sorted(ids))

    @model_validator(mode="after")
    def _sides_do_not_overlap(self) -> Self:
        if both := set(self.dev) & set(self.test):
            raise ValueError(f"{len(both)} queries are in both dev and test, e.g. {min(both)}")
        return self

    @property
    def hash(self) -> str:
        """Identity of who is on which side, and nothing else.

        Taken from the sorted IDs, not the file, so reformatting the file does not make
        old runs look as if they used another split.
        """
        body = json.dumps({"dev": self.dev, "test": self.test})
        return hashlib.sha256(body.encode()).hexdigest()[:16]


def make_split(queries: Sequence[Query], dev_fraction: float = 0.3, seed: int = 0) -> Split:
    """Assign whole documents, keeping every intent's dev share close to `dev_fraction`.

    Visit documents from most queries to fewest, in seeded random order within a size.
    Put each one on the side that keeps the running dev share of its intents closest to
    the target. Large documents go first because they are the hardest to balance; the
    many single-passage documents then correct what is left. Because the share is held
    throughout, both sides also get a fair part of the large documents.
    """
    if not 0 < dev_fraction < 1:
        raise ValueError("dev_fraction must be between 0 and 1")
    if len({q.query_id for q in queries}) != len(queries):
        raise ValueError("duplicate query IDs")

    documents: dict[str, list[Query]] = defaultdict(list)
    for q in queries:
        if q.source_doc_id is None or q.intent is None:
            raise ValueError(f"{q.query_id} needs a source_doc_id and an intent to be split")
        documents[q.source_doc_id].append(q)

    def visit_order(doc_id: str) -> tuple[int, str, str]:
        # A hash instead of a shuffle: the order cannot depend on how the input was sorted.
        shuffled = hashlib.sha256(f"{seed}:{doc_id}".encode()).hexdigest()
        return -len(documents[doc_id]), shuffled, doc_id

    dev: list[str] = []
    test: list[str] = []
    # Per intent: dev queries so far, minus what a perfect split would have by now.
    surplus: dict[str, float] = defaultdict(float)
    for doc_id in sorted(documents, key=visit_order):
        intents = Counter(q.intent or "" for q in documents[doc_id])
        # The surplus each intent would have if this document went to test or to dev.
        if_test = {i: surplus[i] - dev_fraction * n for i, n in intents.items()}
        if_dev = {i: if_test[i] + n for i, n in intents.items()}
        to_dev = _error(if_dev) < _error(if_test)
        surplus.update(if_dev if to_dev else if_test)
        (dev if to_dev else test).extend(q.query_id for q in documents[doc_id])
    return Split(seed=seed, dev=tuple(dev), test=tuple(test))


def _error(surplus: dict[str, float]) -> float:
    # Squared, so one badly unbalanced intent is worse than several slightly off.
    # Sorted and rounded, so floating-point noise cannot decide a tie.
    return round(sum(surplus[i] ** 2 for i in sorted(surplus)), 9)


def check_split(split: Split, queries: Sequence[Query]) -> None:
    """Raise unless `split` covers exactly these queries and divides no document.

    The file holds only query IDs, so a hand edit could break D-003 and still load.
    """
    side = dict.fromkeys(split.dev, "dev") | dict.fromkeys(split.test, "test")
    if side.keys() != {q.query_id for q in queries}:
        raise ValueError("the split does not cover exactly the given queries")
    seen: dict[str, str] = {}
    for q in queries:
        if q.source_doc_id is None:
            raise ValueError(f"{q.query_id} has no source_doc_id")
        if seen.setdefault(q.source_doc_id, side[q.query_id]) != side[q.query_id]:
            raise ValueError(f"document {q.source_doc_id} is on both sides of the split")


def load_split(path: Path) -> Split:
    return Split.model_validate_json(path.read_text())
