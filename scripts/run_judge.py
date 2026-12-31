"""Ask the judge about answers that Sai has labeled, and count how often the two agree.

    uv run --extra llm python -m scripts.run_judge --version v1 --split dev

Prints the price and stops. Add --confirm-spend to go on. "test" is for answers nobody had labeled
when the prompt was fixed, and it runs once (EVAL.md). Name its files with --labels. Answers that
the prompt was built on are left out, because a repeat in a later file is still not new.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from preflight.eval.judge import MODEL, PROMPTS, agreement, judge
from preflight.llm.budget import Budget
from preflight.llm.cache import DiskCache
from preflight.llm.client import AnthropicClient
from preflight.llm.estimate import DryRun
from preflight.manifest import RunStart
from preflight.paths import DATA_DIR, REPO_ROOT, TRACES
from preflight.trace.store import TraceStore
from scripts.export_traces import said
from scripts.failure_tables import LABELS, read_labels
from scripts.llm_replies import print_price
from scripts.phase6_tables import chosen_judge

OUT_DIR = REPO_ROOT / "results" / "judge"
AT_ONCE = 8


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=sorted(PROMPTS), required=True)
    parser.add_argument("--split", choices=["dev", "test"], required=True)
    parser.add_argument("--labels", type=Path, nargs="+", help="for test only")
    parser.add_argument("--confirm-spend", action="store_true")
    args = parser.parse_args(argv)
    start = RunStart.capture()
    if start.git_dirty and args.confirm_spend:
        parser.error("uncommitted changes: commit first, or the verdicts can't be traced to code")
    if (args.split == "dev") == bool(args.labels):
        parser.error(f"dev is always {LABELS.name}, and test needs --labels")
    if args.split == "test":
        if earlier := sorted(OUT_DIR.glob("*-test.json")):
            parser.error(f"the test set was used already: {earlier[0].name}")
        if args.version != (chosen := chosen_judge()["version"]):
            parser.error(f"the rule chose {chosen}, so only that prompt is tested")

    files = args.labels or [LABELS]
    labels = [label for file in files for label in read_labels(file)]
    traces = {t.trace_id: t for t in TraceStore(TRACES)}
    if missing := [x["trace_id"] for x in labels if x["trace_id"] not in traces]:
        parser.error(f"{len(missing)} labeled answers are not in {TRACES}")
    # Refusals have no answer to judge. Code counts those.
    rows = [(x, t) for x in labels if (t := traces[x["trace_id"]]).outcome == "answered"]
    if args.split == "test":
        # By text, because a saved reply gives an old answer a new trace.
        seen = {said(traces[x["trace_id"]]) for x in read_labels(LABELS)}
        old = len(rows)
        rows = [(x, t) for x, t in rows if said(t) not in seen]
        print(f"{old - len(rows)} answers left out, because the prompts were built on them")
    if not rows or len({said(t) for _, t in rows}) != len(rows):
        parser.error("there are no answers to judge, or one of them is there twice")

    dry = DryRun(DiskCache(DATA_DIR / "llm" / "cache"))
    client = AnthropicClient.from_env() if args.confirm_spend else dry
    with ThreadPoolExecutor(AT_ONCE) as pool:
        verdicts = list(
            pool.map(
                lambda row: judge(
                    client,
                    args.version,
                    row[1].query,
                    [s.text for s in row[1].answer.sentences] if row[1].answer else [],
                ),
                rows,
            )
        )
    if not args.confirm_spend:
        print(f"{len(rows)} written answers with a label")
        print_price(dry)
        return 0
    result = agreement(
        (x["verdict"] == "pass", v.passes) for (x, _), v in zip(rows, verdicts, strict=True)
    )
    out = {
        "provenance": {
            "git_sha": start.git_sha,
            "git_dirty": start.git_dirty,
            "started_at": start.started_at.isoformat(),
        },
        "split": args.split,
        "labels": ", ".join(file.name for file in files),
        "version": args.version,
        "model": MODEL.model_dump(),
        "agreement": result,
        "rows": [
            {"question_id": x["question_id"], "trace_id": x["trace_id"], "sai": x["verdict"]}
            | v.model_dump()
            for (x, _), v in zip(rows, verdicts, strict=True)
        ],
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{start.started_at:%Y%m%dT%H%M%SZ}-{args.version}-{args.split}.json"
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result, indent=2))
    print(f"${Budget.from_env().spent():.2f} spent in all so far\n{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
