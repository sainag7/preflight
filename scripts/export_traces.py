"""Make a page for labeling answers by hand, and the same traces as JSONL.

    uv run python -m scripts.export_traces --written-by people

Open data/traces/label.html in a browser. It works offline and saves a labels file, which goes in
labels/human/. The page leaves out what the checking model said: seeing its verdict first would
pull your labels towards it, and those labels are what we will judge it by.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from preflight.paths import TRACES
from preflight.trace.record import ABSTAINED, Trace
from preflight.trace.store import TraceStore

TEMPLATE = Path(__file__).with_name("label_page.html")
SLOT = "/*TRACES*/[]"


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


def page(rows: Sequence[dict[str, Any]]) -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(SLOT) != 1:
        raise ValueError(f"{TEMPLATE.name} must contain {SLOT} once")
    # A "</script>" inside a passage would end the page's code early.
    return template.replace(SLOT, json.dumps(rows).replace("<", "\\u003c"))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traces", type=Path, default=TRACES)
    parser.add_argument("--written-by", choices=["ai", "stella", "people"])
    parser.add_argument("-n", type=int, default=100)
    args = parser.parse_args(argv)
    chosen = choose(TraceStore(args.traces), args.written_by, args.n)
    if not chosen:
        print("There are no answers to label yet.", file=sys.stderr)
        return 1
    out = args.traces.parent
    lines = [t.model_dump_json() + "\n" for t in chosen]
    (out / "traces.jsonl").write_text("".join(lines), encoding="utf-8")
    (out / "label.html").write_text(page([to_label(t) for t in chosen]), encoding="utf-8")
    print(f"{len(chosen)} traces: {out / 'label.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
