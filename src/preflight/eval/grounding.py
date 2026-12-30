"""Summarizes a batch of answers. Every number rests on a model's judgment until Phase 6."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from typing import Any

from preflight.trace.record import Trace

CAVEAT = (
    "Support was judged by a language model that has not been compared with human labels. "
    "Treat the shares as a rough signal, not a measurement."
)


def summarize(traces: Sequence[Trace]) -> dict[str, Any]:
    """Shares are null when there is nothing to divide by, which is not the same as zero."""
    answers = [t.answer.sentences for t in traces if t.answer and not t.answer.abstained]
    sentences = [s for a in answers for s in a]
    support = Counter(s.support for s in sentences)
    return {
        "questions": len(traces),
        "written_by": dict(Counter(t.written_by for t in traces)),
        "outcomes": dict(Counter(t.outcome for t in traces)),
        "answers": len(answers),
        "sentences": len(sentences),
        "support": dict(support),
        # A sentence whose check failed counts against us: it was not shown to be supported.
        "sentences_supported": _share(support["supported"], len(sentences)),
        "answers_fully_supported": _share(
            sum(all(s.support == "supported" for s in a) for a in answers), len(answers)
        ),
        "cost_usd": round(sum(t.cost_usd for t in traces), 4),
        "caveat": CAVEAT,
    }


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None
