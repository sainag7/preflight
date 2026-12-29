"""Write the web app's numbers from results/, so its pages can't disagree with the evidence.

uv run python -m scripts.render_web
"""

from __future__ import annotations

import json
from typing import Any

from preflight.paths import REPO_ROOT
from preflight.schemas import QueryType
from scripts.build_product import REPORT
from scripts.render_results import saved_run
from scripts.rerank_tables import load_latency

OUT = REPO_ROOT / "web" / "data"
PUBLISHED = REPO_ROOT / "results" / "published" / "stella_table6.json"
SYSTEMS = {
    "bm25_default": "Keyword search",
    "hybrid_normalized_avg": "Keyword and meaning search",
    "rerank_hybrid": "Keyword and meaning search, then the reader model",
    "rerank_bm25": "Keyword search, then the reader model",
}
QUESTIONS: tuple[tuple[str, QueryType | None], ...] = (
    ("all", None),
    ("same_words", "TCQ"),
    ("other_words", "TAQ"),
)
DEFAULT = "rerank_bm25"


def benchmarks() -> dict[str, Any]:
    systems = []
    for config_id, name in SYSTEMS.items():
        run = saved_run(config_id, "test")
        if not run.manifest.is_reportable:
            raise ValueError(f"{run.manifest.run_id} may not back a public number")
        scores = {key: _score(run.metrics.get("ndcg_at_10", qtype)) for key, qtype in QUESTIONS}
        systems.append(
            {
                "name": name,
                "in_app": config_id == DEFAULT,
                "scores": scores,
                "seconds": round(load_latency(config_id)["stages_ms"]["total"]["p50"] / 1000, 2),
                "run_id": run.manifest.run_id,
            }
        )
    test = saved_run(DEFAULT, "test").metrics.get("ndcg_at_10")
    full = saved_run(DEFAULT, "full")
    published = json.loads(PUBLISHED.read_text())
    return {
        "test_queries": test.n_queries,
        "systems": systems,
        "all_queries": {
            "n": full.metrics.get("ndcg_at_10").n_queries,
            "ours": round(full.metrics.get("ndcg_at_10").value, 3),
            "caveat": full.manifest.caveat,
            "best_published": _best(published),
        },
    }


def _score(summary: Any) -> dict[str, float]:
    return {
        "value": round(summary.value, 3),
        "low": round(summary.ci_low, 3),
        "high": round(summary.ci_high, 3),
    }


def _best(published: dict[str, Any]) -> dict[str, Any]:
    name, row = max(published["models"].items(), key=lambda kv: kv[1]["overall"])
    return {"model": name, "score": row["overall"]}


def corpus() -> dict[str, Any]:
    report = json.loads(REPORT.read_text())
    return {
        source: {k: report[source][k] for k in ("documents", "documents_with_full_text")}
        for source in ("ntrs", "standards")
    }


def files() -> dict[str, str]:
    data = {"benchmarks.json": benchmarks(), "corpus.json": corpus()}
    return {name: json.dumps(body, indent=2) + "\n" for name, body in data.items()}


def main() -> None:
    for name, text in files().items():
        (OUT / name).write_text(text)
        print(OUT / name)


if __name__ == "__main__":
    main()
