"""Make a page for labeling answers by hand, and the same traces as JSONL.

    uv run python -m scripts.export_traces --written-by people

Open data/traces/label.html in a browser. It works offline and saves a labels file, which goes in
labels/human/. The page leaves out what the checking model said: seeing its verdict first would
pull your labels towards it, and those labels are what we will judge it by.

`--again` makes data/traces/label_again.html instead: 20 results from the first round, to label a
second time without seeing the first labels (EVAL.md).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from preflight.eval.questions import EVALSETS, load_questions
from preflight.paths import REPO_ROOT, TRACES
from preflight.trace.record import ABSTAINED, Trace
from preflight.trace.store import TraceStore

LABELS = REPO_ROOT / "labels" / "human" / "answers-2026-12-30.jsonl"
TEMPLATE = Path(__file__).with_name("label_page.html")
SLOT = "/*TRACES*/[]"
ROUND = '/*ROUND*/"label"'
# From the plan for Phase 6. Refusals of off-topic questions would tell us nothing.
AGAIN = {"answered": 14, "refused": 6}


def choose(traces: Iterable[Trace], written_by: str | None, n: int) -> list[Trace]:
    """Finished answers and abstentions, one per question, in a random order that stays the same
    when questions are added.

    The newest trace of a question wins. Errors are left out: there is nothing to judge.
    """
    newest: dict[str, Trace] = {}
    for trace in traces:
        done = trace.outcome in ABSTAINED or (trace.outcome == "answered" and trace.is_checked)
        if done and (written_by is None or trace.written_by == written_by):
            newest[trace.question_id or trace.query] = trace
    kinds = {(t.answer_version, t.search_config, t.corpus_revision) for t in newest.values()}
    if len(kinds) > 1:
        # Failure counts from two prompts or two collections would describe neither of them.
        raise ValueError(f"these answers come from {len(kinds)} versions; rerun the older ones")
    order = sorted(newest, key=lambda question: hashlib.sha256(question.encode()).digest())
    return [newest[question] for question in order[:n]]


def choose_again(traces: Sequence[Trace], covered: set[str]) -> list[Trace]:
    """A fixed sample of labeled results. It never looks at the labels."""
    order = sorted(traces, key=lambda t: hashlib.sha256(f"again {t.question_id}".encode()).digest())
    answered = [t for t in order if t.outcome == "answered"]
    refused = [t for t in order if t.outcome in ABSTAINED and t.question_id in covered]
    picked = answered[: AGAIN["answered"]] + refused[: AGAIN["refused"]]
    return [t for t in order if t in picked]


def to_label(trace: Trace) -> dict[str, Any]:
    """What a labeler sees: everything except the machine's own verdicts."""
    number = {p.passage_id: n for n, p in enumerate(trace.passages, start=1)}
    sentences = trace.answer.sentences if trace.answer else []
    return {
        "trace_id": trace.trace_id,
        "question_id": trace.question_id,
        "question": trace.query,
        "outcome": trace.outcome,
        "sentences": [
            {"text": s.text, "sources": [number[c] for c in s.citations]} for s in sentences
        ],
        "passages": [{"source": p.source, "text": p.text, "url": p.url} for p in trace.passages],
    }


def page(rows: Sequence[dict[str, Any]], name: str = "label") -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    for slot in (SLOT, ROUND):
        if template.count(slot) != 1:
            raise ValueError(f"{TEMPLATE.name} must contain {slot} once")
    template = template.replace(ROUND, json.dumps(name))
    # A "</script>" inside a passage would end the page's code early.
    return template.replace(SLOT, json.dumps(rows).replace("<", "\\u003c"))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=TRACES)
    parser.add_argument("--written-by", choices=["ai", "stella", "people"])
    parser.add_argument("-n", type=int, default=100)
    parser.add_argument("--again", action="store_true", help="the second round, 20 results")
    args = parser.parse_args(argv)
    traces: Iterable[Trace] = TraceStore(args.traces)
    if args.again:
        labeled = {json.loads(line)["trace_id"] for line in LABELS.read_text().splitlines()}
        traces = [t for t in traces if t.trace_id in labeled]
    chosen = choose(traces, args.written_by, args.n)
    if not chosen:
        print("There are no answers to label yet.", file=sys.stderr)
        return 1
    out = args.traces.parent
    if args.again:
        sets = (load_questions(f) for f in sorted(EVALSETS.glob("standin_*.jsonl")))
        covered = {q.question_id for qs in sets for q in qs if q.expected == "covered"}
        chosen = choose_again(chosen, covered)
        file = out / "label_again.html"
        file.write_text(page([to_label(t) for t in chosen], "again"), encoding="utf-8")
        print(f"{len(chosen)} results to label again: {file}")
        return 0
    lines = [t.model_dump_json() + "\n" for t in chosen]
    (out / "traces.jsonl").write_text("".join(lines), encoding="utf-8")
    (out / "label.html").write_text(page([to_label(t) for t in chosen]), encoding="utf-8")
    print(f"{len(chosen)} traces: {out / 'label.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
