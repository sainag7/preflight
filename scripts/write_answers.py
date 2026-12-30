"""Answer a list of questions with the whole system, and keep a trace of each.

    uv run --extra bench --extra product --extra llm python -m scripts.write_answers \
        --questions data/evalsets/standin_questions_v1.jsonl

Prints what it would cost and stops. Add --confirm-spend to go on. The cap in
PREFLIGHT_LLM_BUDGET_USD holds either way.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from preflight.api.answers import CONFIG
from preflight.api.main import CONFIG as SEARCH_CONFIG
from preflight.api.service import SearchService
from preflight.config import AnswerConfig
from preflight.eval.grounding import summarize
from preflight.eval.questions import Question, load_questions, sample_stella_dev
from preflight.generate.answerer import Answerer, Found, version
from preflight.generate.second_try import SecondTry
from preflight.llm.budget import Budget
from preflight.llm.cache import DiskCache
from preflight.llm.client import AnthropicClient
from preflight.llm.estimate import estimate
from preflight.manifest import RunStart
from preflight.paths import DATA_DIR, REPO_ROOT, TRACES
from preflight.trace.record import Trace
from preflight.trace.store import TraceStore

OUT_DIR = REPO_ROOT / "results" / "answers"
AT_ONCE = 4


def answer_all(answerer: Answerer, asked: Sequence[tuple[Question, Found]]) -> list[Trace]:
    """In question order. A failed answer is a trace with its reason, not a missing row."""
    with ThreadPoolExecutor(AT_ONCE) as pool:
        return list(pool.map(lambda qf: answerer.check(answerer.write(qf[1], qf[0])), asked))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--questions", type=Path, help=".jsonl, or .txt with one per line")
    source.add_argument("--stella-dev", type=int, metavar="N", help="sample N dev questions")
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--confirm-spend", action="store_true")
    args = parser.parse_args(argv)
    start = RunStart.capture()
    if start.git_dirty and args.confirm_spend:
        parser.error("uncommitted changes: commit first, or the answers can't be traced to code")

    questions = (
        load_questions(args.questions) if args.questions else sample_stella_dev(args.stella_dev)
    )
    config = AnswerConfig.from_yaml(args.config)
    service = SearchService.load(SEARCH_CONFIG)
    asked = [(q, service.prepare(q.text, config.passages).found) for q in questions]
    far = sum(not f.passages or f.confidence < config.min_confidence for _, f in asked)

    cost = estimate([f for _, f in asked], config, DiskCache(DATA_DIR / "llm" / "cache"))
    budget = Budget.from_env()
    left = budget.cap_usd - budget.spent()
    print(
        f"{len(asked)} questions, {far} without a close enough source\n"
        f"about {cost.calls} calls, likely ${cost.likely_usd:.2f}, at most ${cost.most_usd:.2f} "
        "if no call has to be repeated\n"
        f"${left:.2f} left of the ${budget.cap_usd:.2f} cap"
    )
    if not args.confirm_spend:
        print("Nothing was sent. Add --confirm-spend to go on.")
        return 0
    if cost.likely_usd > left:
        print("The budget doesn't cover this. Nothing was sent.", file=sys.stderr)
        return 1

    before = budget.spent()
    client = AnthropicClient.from_env()
    answerer = Answerer(client, config, TraceStore(TRACES))
    traces = answer_all(answerer, asked)
    if config.second_try:
        again = SecondTry(
            answerer,
            client,
            config.second_try,
            lambda words: service.prepare(words, config.passages).found,
        )
        traces = again.run([(q, t) for (q, _), t in zip(asked, traces, strict=True)])
    out = {
        "provenance": {
            "git_sha": start.git_sha,
            "git_dirty": start.git_dirty,
            "started_at": start.started_at.isoformat(),
        },
        "questions_from": args.questions.name if args.questions else "stella_dev",
        "config": config.model_dump(mode="json", exclude_none=True),
        "answer_version": version(config),
        "corpus_revision": traces[0].corpus_revision,
        "summary": summarize(traces),
        "estimated_usd": round(cost.likely_usd, 4),
        # From the ledger, so it includes money set aside for calls that failed.
        "charged_usd": round(budget.spent() - before, 4),
        "rows": [
            {
                "question_id": t.question_id,
                "trace_id": t.trace_id,
                "outcome": t.outcome,
                "confidence": None if t.confidence is None else round(t.confidence, 3),
                "support": [s.support for s in t.answer.sentences] if t.answer else [],
            }
            | ({"searched_for": t.searched_for} if t.searched_for else {})
            for t in traces
        ],
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{start.started_at:%Y%m%dT%H%M%SZ}-{config.id}.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out["summary"], indent=2))
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
