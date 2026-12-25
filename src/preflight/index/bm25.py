"""BM25 over Lucene: build an index with Pyserini's indexer, search it deterministically.

We use Pyserini for its indexer, analyzer and query builder, so this is the standard
baseline, but not its searcher class. In version 2.5.0 `LuceneSearcher` does order ties by
document ID, but it then alters the scores (Anserini's `ScoreTiesAdjusterReranker`): it rounds
them to four decimals and subtracts 0.000001, 0.000002, ... from hits within 0.0001 of the one
before. Real ties come back as unequal scores, and a passage's score depends on how many
near-ties rank above it. So we ask Lucene's own `IndexSearcher` for the unmodified scores and
order ties ourselves (`exact_top_k`).

Queries are plain text. Anserini's `BagOfWordsQueryGenerator` runs them through the same
analyzer as the passages and ORs the resulting words. Lucene's query-syntax parser is never
involved, so `AND`, quotes, `:` and `/` are not operators. The analyzer still decides what a
word is: it splits "a/b" but keeps "foo:bar" whole, in passages and queries alike.

Pyserini and Java are an optional extra, so they are imported only when needed.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from preflight.index.java import ensure_java21
from preflight.manifest import describe_hardware, git_state
from preflight.schemas import Candidate, DatasetRef, IndexMeta, Passage, Query

IMPL = "pyserini_bm25"
META_FILE = "index_meta.json"
LUCENE_DIR = "lucene"
DEFAULT_K1, DEFAULT_B = 0.9, 0.4
ANALYZER = "Anserini DefaultEnglishAnalyzer (Porter stemming, Lucene English stopwords)"

# What `python -m pyserini.index.lucene` runs. That command can't be used directly: importing
# the `pyserini.index.lucene` or `pyserini.search.lucene` package downloads a list of prebuilt
# indexes from GitHub, so it fails offline and would put the network in our tests.
INDEXER = """
import sys
from pyserini.pyclass import autoclass
autoclass("io.anserini.index.IndexCollection").main(sys.argv[1:])
"""

# The indexer gives each thread whole files, so there must be many more files than threads.
SHARD_LINES = 50_000
# Anserini's default buffer is 4 GB, too much on an 18 GB laptop. It affects speed only.
INDEXER_MEMORY_MB = 1024
# Hits requested beyond k. Most ties at the boundary are short, so one search is enough.
TIE_MARGIN = 100

Hit = tuple[str, float]


def build_index(
    passages: Iterable[Passage], index_dir: Path, dataset: DatasetRef, threads: int = 8
) -> IndexMeta:
    """Index every passage, or raise and leave nothing at `index_dir`.

    The work happens in a hidden sibling directory that is renamed at the end. A rename within
    one disk either happens or doesn't, so an interrupted build can't pass for a finished one.
    """
    if index_dir.exists():
        raise FileExistsError(f"{index_dir} already exists")
    ensure_java21()
    index_dir.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{index_dir.name}.building-", dir=index_dir.parent))
    try:
        started = time.perf_counter()
        git_sha, git_dirty = git_state()
        shards, built = work / "shards", work / "index"
        built.mkdir()
        written, text_sha256 = write_shards(passages, shards)
        # Checked before the slow part, and separately, to tell a loader fault from Lucene's.
        check_count("the passage stream", written, dataset.n_passages)
        log = _run_indexer(shards, built / LUCENE_DIR, threads)
        seconds = time.perf_counter() - started

        reader = _open_reader(built / LUCENE_DIR)
        try:
            check_count("the Lucene index", reader.numDocs(), dataset.n_passages)
        except ValueError as error:
            error.add_note(f"The indexer said:\n{log}")
            raise
        finally:
            reader.close()

        meta = IndexMeta(
            dataset=dataset,
            impl=IMPL,
            impl_version=version("pyserini"),
            # k1 and b are applied at query time, so one index serves any values of them.
            params={
                "analyzer": ANALYZER,
                "default_k1": DEFAULT_K1,
                "default_b": DEFAULT_B,
                "threads": threads,
            },
            hardware=describe_hardware(),
            built_at=datetime.now(UTC),
            build_seconds=seconds,
            git_sha=git_sha,
            git_dirty=git_dirty,
            text_sha256=text_sha256,
            size_bytes=sum(f.stat().st_size for f in (built / LUCENE_DIR).iterdir()),
        )
        (built / META_FILE).write_text(meta.model_dump_json(indent=2) + "\n")
        built.rename(index_dir)
        return meta
    finally:
        shutil.rmtree(work, ignore_errors=True)


def write_shards(passages: Iterable[Passage], out_dir: Path) -> tuple[int, str]:
    """Stream passages to JSONL files for the indexer. Returns how many, and their SHA-256."""
    out_dir.mkdir()
    digest = hashlib.sha256()
    n = 0
    out = None
    try:
        for passage in passages:
            if n % SHARD_LINES == 0:
                if out:
                    out.close()
                out = (out_dir / f"{n // SHARD_LINES:05d}.jsonl").open("w", encoding="utf-8")
            assert out is not None
            row = json.dumps({"id": passage.passage_id, "contents": passage.text}) + "\n"
            out.write(row)
            digest.update(row.encode())
            n += 1
    finally:
        if out:
            out.close()
    return n, digest.hexdigest()


def check_count(what: str, found: int, expected: int) -> None:
    """Anserini skips empty or unreadable documents with only a log line, and a smaller corpus
    is an easier one: missing passages would raise the scores.
    """
    if found != expected:
        raise ValueError(f"{what} has {found:,} passages, expected {expected:,}")


def _run_indexer(shards: Path, lucene_dir: Path, threads: int) -> str:
    """Index in a separate process, which frees its Java heap afterwards. Returns the log."""
    # No -storeRaw, -storeContents or -storeDocvectors: we need only IDs and scores.
    cmd = [sys.executable, "-c", INDEXER, "-collection", "JsonCollection"]
    cmd += ["-generator", "DefaultLuceneDocumentGenerator"]
    cmd += ["-input", str(shards), "-index", str(lucene_dir)]
    cmd += ["-threads", str(threads), "-memoryBuffer", str(INDEXER_MEMORY_MB)]
    done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log = done.stdout[-4000:]
    # Bad arguments make it print a message, build nothing and still exit with 0.
    if done.returncode != 0 or not lucene_dir.is_dir():
        raise RuntimeError(f"the indexer failed with exit code {done.returncode}:\n{log}")
    return log


def _java(name: str) -> Any:
    """A Java class. Imported late: loading `pyserini.pyclass` starts the JVM."""
    ensure_java21()
    return importlib.import_module("pyserini.pyclass").autoclass(name)


def _open_reader(lucene_dir: Path) -> Any:
    path = _java("java.io.File")(str(lucene_dir)).toPath()
    directory = _java("org.apache.lucene.store.FSDirectory").open(path)
    return _java("org.apache.lucene.index.DirectoryReader").open(directory)


def exact_top_k(fetch: Callable[[int], list[Hit]], k: int) -> list[Hit]:
    """The k best hits by (-score, passage_id), whatever order Lucene stored them in.

    `fetch(n)` returns the n best hits by score. Lucene breaks ties by internal document
    number, which depends on how indexing threads interleaved. Sorting its top k is not
    enough: if ranks k and k+1 tie, which of them was returned is already arbitrary. So we
    fetch past k until the last score is strictly below the kth, which means the whole tied
    group is in hand, and only then sort and cut.
    """
    if k <= 0:
        raise ValueError(f"k must be positive, got {k}")
    n = k + TIE_MARGIN
    hits = fetch(n)
    while len(hits) >= n and hits[-1][1] == hits[k - 1][1]:
        n *= 4
        hits = fetch(n)
    return sorted(hits, key=lambda hit: (-hit[1], hit[0]))[:k]


class BM25Retriever:
    """Implements `Retriever`. `threads` is used by `search_batch` only, so the latency of
    `search` is that of one query on one thread.
    """

    def __init__(
        self, index_dir: Path, k1: float = DEFAULT_K1, b: float = DEFAULT_B, threads: int = 8
    ) -> None:
        self.meta = IndexMeta.model_validate_json((index_dir / META_FILE).read_text())
        self._threads = threads
        reader = _open_reader(index_dir / LUCENE_DIR)
        check_count("the Lucene index", reader.numDocs(), self.meta.dataset.n_passages)
        # pyjnius picks the wrong one of two similar constructors unless told which.
        self._searcher = _java("org.apache.lucene.search.IndexSearcher")(
            reader, signature="(Lorg/apache/lucene/index/IndexReader;)V"
        )
        similarity = _java("org.apache.lucene.search.similarities.BM25Similarity")
        self._searcher.setSimilarity(similarity(float(k1), float(b)))
        self._analyzer = importlib.import_module("pyserini.analysis").get_lucene_analyzer()
        self._query_builder = _java("io.anserini.search.query.BagOfWordsQueryGenerator")()
        self._scored_docs = _java("io.anserini.search.ScoredDocs")

    def search(self, query: Query, k: int) -> list[Candidate]:
        # A query with only stopwords has no clauses, and Lucene then matches nothing.
        lucene_query = self._query_builder.buildQuery("contents", self._analyzer, query.text)

        def fetch(n: int) -> list[Hit]:
            top = self._searcher.search(lucene_query, n)
            # Looks up all IDs inside Java. One call per hit from Python would be far slower.
            docs = self._scored_docs.fromTopDocs(top, self._searcher)
            return list(zip(docs.docids, docs.scores, strict=True))

        return [
            Candidate(passage_id=pid, score=score, stage_scores={"bm25": score})
            for pid, score in exact_top_k(fetch, k)
        ]

    def search_batch(self, queries: Sequence[Query], k: int) -> list[list[Candidate]]:
        """Runs `search` on each query, so the lists are identical by construction. `map`
        returns them by position, so repeated query IDs are not a problem.
        """
        jnius = importlib.import_module("jnius")

        def run(query: Query) -> list[Candidate]:
            try:
                return self.search(query, k)
            finally:
                # Java keeps a record of every thread that called it, even after the thread
                # ends, so without this each batch would leak a pool's worth of them.
                jnius.detach()

        with ThreadPoolExecutor(self._threads) as pool:
            return list(pool.map(run, queries))
