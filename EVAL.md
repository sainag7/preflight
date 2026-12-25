# Evaluation protocol

No results yet. This is fixed before the first run.

## Splits
STELLA ships only a test set, so we split it. Queries are grouped by **source document**,
stratified by intent, with a fixed seed: about 30% dev, 70% test. The split file is committed, and
its hash is in the manifest of every dev, test or tuned run. Every tuning choice uses dev only.

- **Test:** the primary comparison between our own configurations.
- **All 1,000 queries:** for comparison with the paper. Results tables must print
  `RunManifest.caveat`, which marks tuned configurations as tuned on part of these queries.

## Metrics
- **Primary:** nDCG@10. **Secondary:** Recall@100, MRR@10. Each overall, by TCQ/TAQ, and by intent.
- 95% bootstrap intervals and paired permutation tests, both resampling source documents.
- Per-stage p50 and p95 latency, index size, and LLM cost per 1,000 queries.

## What counts as a reportable number
`RunManifest.is_reportable` must be true: full corpus, the test or full split, and code that was
committed before the run started and did not change until it ended.
The 200k-distractor development corpus is for iteration only.

## Known limitations
- Queries are LLM-written, so they may not match how students ask. CAT-45 questions are reported
  separately and never mixed in.
- Latency comes from `Pipeline.run`, one query at a time. `run_batch` reports no timings.
- One relevant passage per query. Unlabeled passages that also answer it count as misses.
