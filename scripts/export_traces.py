"""Make a page for labeling answers by hand, and the same traces as JSONL.

    uv run python -m scripts.export_traces --written-by people

Open data/traces/label.html in a browser. It works offline and saves a labels file, which goes in
labels/human/. The page leaves out what the checking model said: seeing its verdict first would
pull your labels towards it, and those labels are what we will judge it by.

`--written-by people --round cat45` makes label_cat45.html and traces_cat45.jsonl instead. The
browser keeps each round apart, so the new labels file doesn't repeat labels already handed in.

`--new-from results/answers/A.json B.json` makes data/traces/label_again.html for the second round
(EVAL.md): 20 results from the first round, mixed with the written answers in those files that
nobody has labeled. The page doesn't say which are which, or show any earlier label.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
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


def choose_new(traces: Iterable[Trace], wanted: set[str], labeled: set[str]) -> list[Trace]:
    """The written answers among `wanted` whose text wasn't labeled before, in a random order that
    stays the same. A saved reply gives an old answer a new trace, so IDs alone can't tell.
    """
    found = [t for t in traces if t.outcome == "answered"]
    seen = {said(t) for t in found if t.trace_id in labeled}
    new = {said(t): t for t in found if t.trace_id in wanted and said(t) not in seen}
    order = sorted(new, key=lambda text: hashlib.sha256("\n".join(text).encode()).digest())
    return [new[text] for text in order]


def second_round(traces: Sequence[Trace], results: Sequence[Path]) -> list[Trace]:
    labeled = labeled_traces()
    sets = (load_questions(f) for f in sorted(EVALSETS.glob("standin_*.jsonl")))
    covered = {q.question_id for qs in sets for q in qs if q.expected == "covered"}
    first = choose([t for t in traces if t.trace_id in labeled], None, len(labeled))
    wanted = {row["trace_id"] for f in results for row in json.loads(f.read_text())["rows"]}
    both = [*choose_again(first, covered), *choose_new(traces, wanted, labeled)]
    return sorted(both, key=lambda t: hashlib.sha256(f"mixed {t.trace_id}".encode()).digest())


def labeled_traces() -> set[str]:
    return {json.loads(line)["trace_id"] for line in LABELS.read_text().splitlines()}


def said(trace: Trace) -> tuple[str, ...]:
    """The question and the answer. The same words are the same result, whatever the trace ID."""
    return (trace.query, *(s.text for s in (trace.answer.sentences if trace.answer else [])))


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
    parser.add_argument("--round", default="label", help="a name for another set of questions")
    parser.add_argument("--new-from", type=Path, nargs="+", metavar="RESULTS")
    args = parser.parse_args(argv)
    # "again" is the second round's. Letters and digits only, because it names files.
    if args.round == "again" or not re.fullmatch("[a-z0-9]+", args.round):
        parser.error("--round takes lowercase letters and digits, and not 'again'")
    if args.new_from and args.round != "label":
        parser.error("--new-from names its own round, so leave out --round")
    traces: Iterable[Trace] = TraceStore(args.traces)
    out = args.traces.parent
    if args.new_from:
        rows = second_round(list(traces), args.new_from)
        file = out / "label_again.html"
        file.write_text(page([to_label(t) for t in rows], "again"), encoding="utf-8")
        print(f"{len(rows)} results to label: {file}")
        return 0
    chosen = choose(traces, args.written_by, args.n)
    if not chosen:
        print("There are no answers to label yet.", file=sys.stderr)
        return 1
    lines = [t.model_dump_json() + "\n" for t in chosen]
    end = "" if args.round == "label" else f"_{args.round}"
    (out / f"traces{end}.jsonl").write_text("".join(lines), encoding="utf-8")
    file = out / f"label{end}.html"
    file.write_text(page([to_label(t) for t in chosen], args.round), encoding="utf-8")
    print(f"{len(chosen)} traces: {file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
