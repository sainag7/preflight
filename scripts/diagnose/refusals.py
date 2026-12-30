"""Why do on-topic questions get no answer: is there no source, or does search miss it?

    uv run --extra bench --extra product python -m scripts.diagnose.refusals

Searches for each refused question again in NASA's vocabulary. An AI wrote those wordings after
reading the failures, so this shows what a good rewrite could reach, not what one would. No model is
called.
"""

from __future__ import annotations

import json
import sys

from preflight.api.answers import CONFIG
from preflight.api.main import CONFIG as SEARCH_CONFIG
from preflight.api.service import SearchService
from preflight.config import AnswerConfig
from preflight.eval.questions import EVALSETS, load_questions
from preflight.manifest import RunStart
from preflight.paths import REPO_ROOT
from scripts.failure_tables import failure_types, load_labels, load_results

WORDINGS = EVALSETS / "reworded_refusals_v1.jsonl"
OUT = REPO_ROOT / "results" / "diagnostics" / "refusals.json"


def main() -> int:
    start = RunStart.capture()
    config = AnswerConfig.from_yaml(CONFIG)
    service = SearchService.load(SEARCH_CONFIG)
    results, types = load_results(), failure_types()
    before = {x["question_id"]: results[x["trace_id"]] for x in load_labels()}
    wordings = load_questions(WORDINGS)
    refused = {q for q, t in types.items() if t == "refused_covered"}
    if {q.question_id for q in wordings} != refused:
        raise ValueError(f"{WORDINGS.name} doesn't hold exactly the refused questions")
    rows = []
    for q in wordings:
        found = service.prepare(q.text, config.passages).found
        old = before[q.question_id]
        rows.append(
            {
                "question_id": q.question_id,
                "outcome": old["outcome"],
                "confidence": old["confidence"],
                "reworded": q.text,
                "reworded_confidence": round(found.confidence, 3),
                "top": [{"source": p.source, "passage_id": p.passage_id} for p in found.passages],
            }
        )
        print(f"\n## {q.question_id} {old['confidence']} -> {found.confidence:.2f} | {q.text}")
        for p in found.passages[:3]:
            print(f"   {p.source[:110]} :: {' '.join(p.text.split())[:230]}")
    out = {
        "provenance": {"git_sha": start.git_sha, "git_dirty": start.git_dirty},
        "threshold": config.min_confidence,
        "corpus_revision": service.health(answers=False).corpus_revision,
        "rows": rows,
    }
    if not start.git_dirty:
        OUT.write_text(json.dumps(out, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
