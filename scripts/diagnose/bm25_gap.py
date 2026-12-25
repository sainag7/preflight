"""Why is our BM25 so far above the published one? Try simpler BM25 setups and compare.

    uv run --extra bench python -m scripts.diagnose.bm25_gap

The paper names no BM25 implementation. Each variant changes how text is split into words,
under three common parameter pairs, and is compared with all ten published qtype x intent
cells. One matching average could be luck; ten matching cells would not be.

This uses every query, test included, so it must never be used to choose a configuration.
The baseline is configs/bm25_default.yaml, fixed before any of this was run.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

from preflight.data.stella import iter_passages, load_qrels, load_queries
from preflight.eval.harness import evaluate
from preflight.index import bm25
from preflight.manifest import RunStart
from preflight.paths import INDEX_DIR, REPO_ROOT
from preflight.schemas import Candidate, RetrievalResult
from scripts.diagnose import okapi

OUT = REPO_ROOT / "results" / "diagnostics" / "bm25_gap.json"
PUBLISHED = REPO_ROOT / "results" / "published" / "stella_table6.json"
# Defaults of Pyserini, of Lucene, and of the rank_bm25 package.
PARAMS = [(0.9, 0.4), (1.2, 0.75), (1.5, 0.75)]
BASELINE = "English analyzer (our baseline)"
INTENTS = {
    "Anom": "Anomaly / Risk",
    "Comp": "Comparison / Trade-off",
    "Def": "Definition / Principle",
    "Num": "Numerical / Specification",
    "Proc": "Procedure / Operation",
}
# The short English list used by Lucene and by the bm25s library.
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "if",
        "in",
        "into",
        "is",
        "it",
        "no",
        "not",
        "of",
        "on",
        "or",
        "such",
        "that",
        "the",
        "their",
        "then",
        "there",
        "these",
        "they",
        "this",
        "to",
        "was",
        "will",
        "with",
    ]
)


def _words(text: str) -> list[str]:
    return re.findall(r"\b\w\w+\b", text.lower())


VARIANTS: dict[str, Callable[[str], list[str]]] = {
    "split on spaces, case kept": str.split,
    "split on spaces, lowercased": lambda t: t.lower().split(),
    "words, lowercased": _words,
    "words, lowercased, stopwords removed": lambda t: [w for w in _words(t) if w not in STOPWORDS],
}


def build_pretokenized(tokenize: Callable[[str], list[str]], root: Path) -> Path:
    """Index text we split ourselves; Lucene then only splits on the spaces we insert."""
    passages = (
        # Never empty, or Lucene would skip the passage and shrink the corpus.
        p.model_copy(update={"text": " ".join(tokenize(p.text)) or "\u2205"})
        for p in iter_passages()
    )
    n, _ = bm25.write_shards(passages, root / "shards")
    cmd = [sys.executable, "-c", bm25.INDEXER, "-collection", "JsonCollection"]
    cmd += ["-generator", "DefaultLuceneDocumentGenerator", "-pretokenized"]
    cmd += ["-input", str(root / "shards"), "-index", str(root / bm25.LUCENE_DIR)]
    cmd += ["-threads", "8", "-memoryBuffer", str(bm25.INDEXER_MEMORY_MB)]
    subprocess.run(cmd, check=True, capture_output=True)
    shutil.rmtree(root / "shards")
    # Same corpus, so the real index's description applies and its count check still runs.
    shutil.copy(INDEX_DIR / "bm25-stella" / bm25.META_FILE, root / bm25.META_FILE)
    if n != bm25.BM25Retriever(root).meta.dataset.n_passages:
        raise ValueError("the variant index is incomplete")
    return root


def cells(index: Path, k1: float, b: float, tokenize: Callable[[str], list[str]] | None) -> dict:
    """nDCG@10 overall and for each qtype x intent, in the paper's layout."""
    retriever = bm25.BM25Retriever(index, k1=k1, b=b)
    queries = load_queries()
    searched = queries
    if tokenize:
        whitespace = bm25._java("org.apache.lucene.analysis.core.WhitespaceAnalyzer")
        retriever._analyzer = whitespace()
        searched = [
            q.model_copy(update={"text": " ".join(tokenize(q.text)) or "\u2205"}) for q in queries
        ]
    return score(retriever.search_batch(searched, 100))


def okapi_cells(name: str, epsilon: float = okapi.EPSILON) -> dict:
    """The same measurement with rank_bm25's own formula instead of Lucene's."""
    passages = ((p.passage_id, p.text) for p in iter_passages())
    found = okapi.top_k(passages, [q.text for q in load_queries()], VARIANTS[name], 100, epsilon)
    return score([[Candidate(passage_id=p, score=s) for p, s in hits] for hits in found])


def score(found: list[list[Candidate]]) -> dict:
    queries = load_queries()
    results = [
        RetrievalResult(query_id=q.query_id, candidates=c, timings_ms={}, config_id="diagnostic")
        for q, c in zip(queries, found, strict=True)
    ]
    metrics = evaluate(results, queries, load_qrels()).metrics
    return {
        "overall": metrics.get("ndcg_at_10").value,
        **{
            t: {s: metrics.get("ndcg_at_10", t, name).value for s, name in INTENTS.items()}
            | {"Avg": metrics.get("ndcg_at_10", t).value}
            for t in ("TCQ", "TAQ")
        },
    }


def compare(ours: dict, published: dict) -> dict:
    diffs = [ours[t][s] - published[t][s] for t in ("TCQ", "TAQ") for s in INTENTS]
    return {
        "overall_diff": ours["overall"] - published["overall"],
        "mean_abs_cell_diff": sum(map(abs, diffs)) / len(diffs),
        "max_abs_cell_diff": max(map(abs, diffs)),
    }


def provenance(start: RunStart) -> dict:
    """These are not benchmark runs and have no manifest, but should still be traceable."""
    return {
        "git_sha": start.git_sha,
        "git_dirty": start.git_dirty,
        "started_at": start.started_at.isoformat(),
    }


def main() -> None:
    start = RunStart.capture()
    published = json.loads(PUBLISHED.read_text())["models"]["BM25"]
    rows = []

    def record(engine: str, variant: str, k1: float, b: float, ours: dict) -> None:
        gap = compare(ours, published)
        rows.append(
            {"engine": engine, "variant": variant, "k1": k1, "b": b}
            | {"ndcg_at_10": ours, "vs_published": gap}
        )
        print(
            f"{engine:9} {variant:37} k1={k1} b={b:<5} overall {ours['overall']:.3f}  "
            f"TCQ {ours['TCQ']['Avg']:.3f}  TAQ {ours['TAQ']['Avg']:.3f}  "
            f"cells off by {gap['mean_abs_cell_diff']:.3f}",
            flush=True,
        )

    for k1, b in PARAMS:
        ours = cells(INDEX_DIR / "bm25-stella", k1, b, None)
        record("lucene", BASELINE, k1, b, ours)
    for name, tokenize in VARIANTS.items():
        with tempfile.TemporaryDirectory(dir=INDEX_DIR, prefix=".variant-") as tmp:
            index = build_pretokenized(tokenize, Path(tmp))
            for k1, b in PARAMS:
                record("lucene", name, k1, b, cells(index, k1, b, tokenize))
    # One process per variant: each needs a few GB, returned when it ends.
    with ProcessPoolExecutor(2, get_context("spawn"), max_tasks_per_child=1) as pool:
        jobs = [("rank_bm25", name, okapi.EPSILON) for name in VARIANTS]
        # Remove the quirk alone, to see how much of the difference it accounts for.
        jobs.append(("rank_bm25 without its quirk", "split on spaces, lowercased", 0.0))
        measured = pool.map(okapi_cells, [j[1] for j in jobs], [j[2] for j in jobs])
        for (engine, name, _), ours in zip(jobs, measured, strict=True):
            record(engine, name, okapi.K1, okapi.B, ours)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    out = {"provenance": provenance(start), "published": published, "rows": rows}
    OUT.write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
