"""Guards on what a stage returns.

A duplicate or misordered hit doesn't crash anything; it just makes nDCG wrong. So
the pipeline checks every ranked list instead of trusting each implementation.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from preflight.schemas import Candidate


def check_ranking(
    stage: str,
    candidates: Sequence[Candidate],
    limit: int,
    allowed: Collection[str] | None = None,
) -> list[Candidate]:
    """Return the list unchanged, or raise naming the stage that broke the contract.

    `allowed` is for stages that may only reorder what they were given.
    """
    ids = [c.passage_id for c in candidates]
    if len(ids) > limit:
        raise ValueError(f"{stage} returned {len(ids)} candidates, limit is {limit}")
    if len(set(ids)) != len(ids):
        raise ValueError(f"{stage} returned duplicate passages")
    keys = [(-c.score, c.passage_id) for c in candidates]
    if keys != sorted(keys):
        raise ValueError(f"{stage} results are not sorted by score, then passage_id")
    if allowed is not None and not set(ids) <= set(allowed):
        raise ValueError(f"{stage} returned passages it was not given")
    return list(candidates)
