"""How sure the search is that it found something relevant."""

from __future__ import annotations

import math
from collections.abc import Sequence

from preflight.schemas import Candidate


def confidence(candidates: Sequence[Candidate]) -> float:
    """The reader model's highest raw score among the passages an answer would be written from.

    The final score can't be used: it is rescaled within each search, so the best passage gets
    about 1 even when nothing fits. No passages at all means no confidence.
    """
    return max((c.stage_scores["rerank"] for c in candidates), default=-math.inf)
