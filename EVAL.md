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

## What counts as a reportable number
`RunManifest.is_reportable` must be true: full corpus, the test or full split, an index of STELLA's exact
text built from committed code, and code that did not change between the start and end of the run.
The 200k-distractor development corpus is for iteration only.

## Running it
```bash
uv run --extra bench python -m scripts.build_bm25 --corpus stella
uv run --extra bench python -m scripts.run_eval --config configs/bm25_default.yaml --split full --tuned-on none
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
