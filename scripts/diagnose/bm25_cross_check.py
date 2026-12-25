"""Recompute the headline BM25 score without using any of our own search or scoring code.

    uv run --extra bench python -m scripts.diagnose.bm25_cross_check

Reads the raw files with json, searches with Anserini's own searcher and scores with
trec_eval. It shares our Lucene index, so it checks searching and scoring, not indexing. A
small difference is expected, because Anserini and trec_eval each order ties in their own way.
"""

from __future__ import annotations

import json
from collections import defaultdict

import pytrec_eval

from preflight.index.bm25 import LUCENE_DIR, _java
from preflight.manifest import RunStart
from preflight.paths import INDEX_DIR, REPO_ROOT, STELLA_DIR
from scripts.diagnose.bm25_gap import provenance

OUT = REPO_ROOT / "results" / "diagnostics" / "bm25_cross_check.json"


def main() -> None:
    start = RunStart.capture()
    queries = [json.loads(line) for line in (STELLA_DIR / "queries_en.jsonl").open()]
    qrels: dict[str, dict[str, int]] = defaultdict(dict)
    for line in (STELLA_DIR / "qrels" / "test.tsv").read_text().splitlines()[1:]:
        query_id, passage_id, relevance = line.split("\t")
        qrels[query_id][passage_id] = int(relevance)

    searcher = _java("io.anserini.search.SimpleSearcher")(
        str(INDEX_DIR / "bm25-stella" / LUCENE_DIR)
    )
    searcher.set_bm25(0.9, 0.4)
    run = {q["_id"]: {h.docid: h.score for h in searcher.search(q["text"], 100)} for q in queries}
    scorer = pytrec_eval.RelevanceEvaluator(dict(qrels), {"ndcg_cut.10", "recall.100"})
    rows = scorer.evaluate(run).values()
    out = {
        "provenance": provenance(start),
        "queries": len(rows),
        "ndcg_at_10": sum(r["ndcg_cut_10"] for r in rows) / len(rows),
        "recall_at_100": sum(r["recall_100"] for r in rows) / len(rows),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print(out)


if __name__ == "__main__":
    main()
