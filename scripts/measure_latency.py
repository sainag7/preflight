"""Time one config, one query at a time, as a user would experience it.

    uv run --extra bench python -m scripts.measure_latency --config configs/bm25_default.yaml

Uses dev queries only. Run it with nothing else busy: it measures the machine too.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from preflight.config import PipelineConfig
from preflight.data.stella import load_queries
from preflight.eval.splits import load_split
from preflight.manifest import RunStart, describe_hardware
from preflight.paths import REPO_ROOT, SPLITS_DIR
from preflight.retrieve.factory import build_pipeline
from preflight.retrieve.pipeline import Pipeline
from preflight.schemas import Query
from scripts.tune_fusion import dev_only

OUT_DIR = REPO_ROOT / "results" / "latency"
QUERIES = 100
# The first queries load code and fill caches, which happens once and not per search.
WARM_UP = 5


def summarize(timings: Sequence[dict[str, float]]) -> dict[str, dict[str, float]]:
    """p50 and p95 in milliseconds for each stage. The stages' p95s don't add up to the total's."""
    return {
        stage: {
            "p50": round(float(np.percentile([t[stage] for t in timings], 50)), 1),
            "p95": round(float(np.percentile([t[stage] for t in timings], 95)), 1),
        }
        for stage in timings[0]
    }


def time_queries(pipeline: Pipeline, queries: Sequence[Query]) -> list[dict[str, float]]:
    """Each query's stage timings, run one at a time, without the warm-up queries."""
    return [pipeline.run(q).timings_ms for q in queries][WARM_UP:]


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args(argv)
    start = RunStart.capture()
    if start.git_dirty:
        sys.exit("uncommitted changes: commit first")
    config = PipelineConfig.from_yaml(args.config)
    dev = dev_only(load_queries(), load_split(SPLITS_DIR / "stella_split_v2.json"))
    # A fixed random sample, so every config answers the same queries in the same order.
    sample = random.Random(0).sample(dev, QUERIES + WARM_UP)
    pipeline, metas = build_pipeline(config)
    timings = time_queries(pipeline, sample)
    out = {
        "provenance": {
            "git_sha": start.git_sha,
            "git_dirty": start.git_dirty,
            "started_at": start.started_at.isoformat(),
        },
        "config_id": config.id,
        "config_hash": config.config_hash,
        "hardware": describe_hardware(),
        "queries": len(timings),
        "warm_up": WARM_UP,
        "stages_ms": summarize(timings),
        "disk_bytes": sum(m.size_bytes for m in metas.values()),
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{config.id}.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out["stages_ms"]))


if __name__ == "__main__":
    main()
