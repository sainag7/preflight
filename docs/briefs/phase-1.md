# Phase 1 brief

Goal: a trustworthy BM25 baseline on the full STELLA corpus. Three workstreams build in parallel
against the interfaces below. The Lead merges, connects them and runs the evaluation.

## Rules for every workstream
- Read `CLAUDE.md`, `DECISIONS.md`, `EVAL.md`, `src/preflight/{schemas,interfaces,config,manifest,paths}.py`,
  `src/preflight/retrieve/{pipeline,checks}.py` and `tests/` first.
- Edit only the files you own. If a contract is wrong, say so in your report; don't change it.
- No new dependencies. No network and no real corpus in tests; use `tests/fixtures/stella_mini`.
- Docstrings explain why. Keep modules small and plain: Sai must be able to explain every line.
- Done means `ruff check`, `ruff format --check`, `pyright` and `pytest` all pass.
- Commit to your own branch. Don't push, merge or switch branches. No AI attribution lines.
- **Do not compute any retrieval metric on real STELLA queries.** The Lead does that once.
- Report: what you built, decisions you made, anything surprising, open issues.

## Data workstream
Owns `src/preflight/data/stella.py`, `scripts/download_stella.py`, `tests/unit/test_stella.py`,
`docs/DATA.md`.

```python
def iter_passages(root: Path = STELLA_DIR) -> Iterator[Passage]            # streams; never loads 2.4M at once
def load_queries(root: Path = STELLA_DIR) -> list[Query]                   # file order
def load_qrels(root: Path = STELLA_DIR) -> list[Qrel]
def iter_dev_corpus(root: Path = STELLA_DIR, n_distractors: int = 200_000, seed: int = 0) -> Iterator[Passage]
def dataset_ref(corpus: Corpus, n_passages: int) -> DatasetRef             # "stella" or "stella_dev_corpus"
```
- `Passage`: `passage_id` = `_id` verbatim; `doc_id` = `_id` without `_N.txt`; `ordinal` = N.
- `Query`: `group_id` = the relevant passage ID; `source_doc_id` = its `doc_id`; `intent`, `qtype` from metadata.
- Raise on malformed or duplicate data; never skip a row quietly.
- The dev corpus is every passage in the qrels plus a seeded sample of the others, in file order.
- The download script pins `STELLA_REVISION`, verifies the corpus SHA-256 in `docs/DATA.md`, and does
  nothing if verified files are already there.

## Eval workstream
Owns `src/preflight/eval/{splits,metrics,stats,harness}.py`, `scripts/make_split.py`,
`tests/unit/test_{splits,metrics,stats,harness}.py`.

```python
# splits.py
def make_split(queries: Sequence[Query], dev_fraction: float = 0.3, seed: int = 0) -> Split
def load_split(path: Path) -> Split          # Split: version, seed, dev and test query IDs; .hash is stable
# metrics.py: scored by rank position, not by score
def ndcg_at_k(ranked_ids, relevant: Mapping[str, int], k) -> float   # also recall_at_k, mrr_at_k
# stats.py: both resample clusters (source documents), never single queries (D-004)
def bootstrap_ci(values, clusters, n_resamples=1000, seed=0, level=0.95) -> tuple[float, float]
def paired_permutation_test(a, b, clusters, n_permutations=10_000, seed=0) -> float
# harness.py
def evaluate(results: Sequence[RetrievalResult], queries, qrels) -> Evaluation
def write_run(manifest, evaluation, runs_dir) -> Path   # manifest.json, metrics.json, per_query.jsonl
```
- The split is by `source_doc_id`, stratified by intent, about 30% dev (D-003). TCQ and TAQ of one passage
  stay together. One document has 14 query passages, so check that the balance is still reasonable.
- Report nDCG@10, Recall@100 and MRR@10: overall, by qtype, by intent, and by qtype x intent, each with
  its query count, document count and interval.
- `per_query.jsonl` holds what a later paired test needs: IDs, qtype, intent, source document, rank of the
  relevant passage (null if not retrieved), each metric, and the top 10 passage IDs.
- `evaluate` raises if a query has no result, a result has no query, or there are duplicates. A missing
  query must never quietly raise an average.
- Cross-check the metrics against `pytrec_eval` on random rankings, with ties. trec_eval ignores list order
  and breaks score ties its own way, so give it scores derived from rank, and say why in the test.
- Test the statistics against cases with known answers: identical systems, an obvious difference, and
  duplicated clusters that must not narrow the interval.

## Retrieval workstream
Owns `src/preflight/index/bm25.py`, `scripts/build_bm25.py`, `tests/unit/test_bm25.py`,
`tests/integration/test_bm25_lucene.py`.

```python
def build_index(passages: Iterable[Passage], index_dir: Path, dataset: DatasetRef, threads: int = 8) -> IndexMeta
class BM25Retriever:                          # implements Retriever
    def __init__(self, index_dir: Path, k1: float = 0.9, b: float = 0.4, threads: int = 8) -> None
    meta: IndexMeta
```
- Pyserini and Java are optional extras: import them lazily, after `ensure_java21()`.
- Build into a temporary sibling directory and rename at the end, so an interrupted build can't be used.
- After building, and again on opening, compare Lucene's own document count with `dataset.n_passages` and
  raise on a mismatch.
- Results follow the ranking contract: descending score, ties by `passage_id`. Lucene breaks ties by internal
  order, which depends on indexing threads. Handle ties at the `k` boundary too, so the same query always
  gives the same list however the index was built. Fewer than `k` hits, or none, is valid.
- Queries are plain text, not Lucene syntax: `AND`, quotes, `:` and `/` must be safe.
- `scripts/build_bm25.py --corpus {stella,stella_dev_corpus}` uses the Data functions above, which are written
  in parallel, so test with the fixture and leave the full build to the Lead.
- `test_bm25_lucene.py` uses `pytest.importorskip("pyserini")`. Logic that doesn't need Java goes in the unit tests.
