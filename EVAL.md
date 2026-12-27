# Evaluation protocol

The metrics, statistics and reporting rules were fixed before the first run. The exact split sizes,
commands and some limitations were added afterwards. Results are in `docs/RESULTS.md`.

## Splits
STELLA ships only a test set, so we split it. Queries are grouped by **source document**
(two reports that STELLA holds twice count once each, D-013),
stratified by intent, with a fixed seed: 300 dev and 700 test queries, 30% of every intent in dev.
The file is `data/splits/stella_split_v2.json`, and its hash is in the manifest of every dev, test or tuned run. Every tuning choice uses dev only.

- **Test:** the primary comparison between our own configurations.
- **All 1,000 queries:** for comparison with the paper. Results tables must print
  `RunManifest.caveat`, which marks tuned configurations as tuned on part of these queries.

## Metrics
- **Primary:** nDCG@10. **Secondary:** Recall@100, MRR@10. Each overall, by TCQ/TAQ, and by intent.
- 95% bootstrap intervals and paired permutation tests, both resampling source documents.
- Index size is in each manifest. Per-stage p50 and p95 latency and LLM cost per 1,000 queries are
  measured in Phase 3.

## Phase 2 plan, written before any full-corpus dense score existed
The rules below have not changed since. Two notes were added after the review. A quick setup check on dev
queries and a few thousand passages (`scripts/diagnose/embedding_check.py`) ran before the plan was
written. Tuning started alongside the BGE-M3 setup check instead of after it; the check passed.

**Setup checks,** on all 1,000 queries: Arctic-L within 0.02 of its published nDCG@10 (0.672) and BGE-M3
within 0.02 of its own (0.628). If one misses, explain it before using that model.

**Tuning,** on dev only (`scripts/tune_fusion.py`). For each of the three embedders and both fusion methods,
try a dense weight of 0.0 to 1.0 in steps of 0.1. Each retriever returns 1,000 passages, and the RRF constant
stays at its usual 60. Highest dev nDCG@10 wins; ties go to the weight nearest one half. The best
of the six is "the hybrid". Weight 0 means fusion doesn't help, and that would be the result.

**Test comparisons,** nDCG@10 on the 700 test queries, five in total with Holm's correction:
1. to 3. each embedder alone against BM25
4. **the hybrid against BM25** (the main question)
5. the hybrid against the other fusion method, tuned the same way with the same embedder

We say one system is better only if the corrected p-value is below 0.05. Results by query type, other
metrics and an even-weight RRF hybrid are shown for context, without claims.

## What counts as a reportable number
`RunManifest.is_reportable` must be true: full corpus, the test or full split, an index of STELLA's exact
text built from committed code, and code that did not change between the start and end of the run.
The 200k-distractor development corpus is for iteration only.

## Running it
```bash
uv run --extra bench python -m scripts.build_bm25 --corpus stella
uv run --extra bench python -m scripts.run_eval --config configs/bm25_default.yaml --split full --tuned-on none
uv run --extra bench python -m scripts.build_dense --model arctic-embed-l-v2.0 --corpus stella  # hours
uv run --extra bench python -m scripts.tune_fusion
uv run --extra bench python -m scripts.run_eval --config configs/hybrid_normalized_avg.yaml --split test --tuned-on dev
uv run python -m scripts.render_results
```

## Known limitations
- The split balances intent, not subject. Life and social sciences appear only in test.
- One document supplies 28 of the 700 test queries. The intervals allow for this.
- STELLA's queries were written by an LLM that saw the passage, so they share its words. That favors
  keyword search.
- Queries are LLM-written, so they may not match how students ask. CAT-45 questions are reported
  separately and never mixed in.
- Latency comes from `Pipeline.run`, one query at a time. `run_batch` reports no timings.
- One relevant passage per query. Unlabeled passages that also answer it count as misses.
