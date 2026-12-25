# Results

Tables are generated from `results/` by `python -m scripts.render_results`; a test checks that they
match. Brackets are 95% intervals from resampling source documents (D-004).

## BM25 baseline

Pyserini's English analyzer with its default settings (k1 0.9, b 0.4). Nothing was tuned.

**All 1,000 queries,** for comparison with the paper:
<!-- generated:bm25-full -->
| Queries | n | nDCG@10 | Recall@100 | MRR@10 |
|---|---|---|---|---|
| **All** | 1000 | 0.853 [0.831, 0.872] | 0.975 [0.964, 0.984] | 0.827 [0.804, 0.850] |
| TCQ | 500 | 0.932 [0.916, 0.948] | 0.998 [0.994, 1.000] | 0.913 [0.893, 0.933] |
| TAQ | 500 | 0.773 [0.736, 0.806] | 0.952 [0.933, 0.970] | 0.742 [0.703, 0.779] |
| Anomaly / Risk | 200 | 0.890 [0.853, 0.925] | 0.975 [0.949, 0.995] | 0.873 [0.831, 0.911] |
| Comparison / Trade-off | 200 | 0.857 [0.800, 0.914] | 0.980 [0.961, 1.000] | 0.829 [0.763, 0.895] |
| Definition / Principle | 200 | 0.799 [0.748, 0.847] | 0.955 [0.920, 0.981] | 0.767 [0.713, 0.821] |
| Numerical / Specification | 200 | 0.822 [0.776, 0.866] | 0.975 [0.954, 0.990] | 0.793 [0.743, 0.839] |
| Procedure / Operation | 200 | 0.894 [0.858, 0.929] | 0.990 [0.973, 1.000] | 0.875 [0.835, 0.914] |

Run `20261225T215554Z-bm25_default-full-be5921`, commit `7d1e426`.
<!-- /generated:bm25-full -->

**Test queries,** for comparison with our own later systems:
<!-- generated:bm25-test -->
| Queries | n | nDCG@10 | Recall@100 | MRR@10 |
|---|---|---|---|---|
| **All** | 700 | 0.846 [0.821, 0.871] | 0.976 [0.963, 0.987] | 0.819 [0.790, 0.847] |
| TCQ | 350 | 0.921 [0.899, 0.941] | 0.997 [0.991, 1.000] | 0.899 [0.874, 0.925] |
| TAQ | 350 | 0.772 [0.731, 0.813] | 0.954 [0.931, 0.975] | 0.739 [0.694, 0.784] |
| Anomaly / Risk | 140 | 0.906 [0.857, 0.943] | 0.979 [0.951, 1.000] | 0.891 [0.839, 0.932] |
| Comparison / Trade-off | 140 | 0.840 [0.769, 0.922] | 0.986 [0.965, 1.000] | 0.805 [0.722, 0.901] |
| Definition / Principle | 140 | 0.766 [0.707, 0.824] | 0.936 [0.890, 0.977] | 0.730 [0.669, 0.794] |
| Numerical / Specification | 140 | 0.824 [0.772, 0.872] | 0.986 [0.964, 1.000] | 0.795 [0.737, 0.849] |
| Procedure / Operation | 140 | 0.896 [0.853, 0.933] | 0.993 [0.977, 1.000] | 0.874 [0.826, 0.917] |

Run `20261225T215600Z-bm25_default-test-be5921`, commit `7d1e426`.
<!-- /generated:bm25-test -->

## Why it doesn't match the published BM25

The gate (D-002) asked for an overall nDCG@10 within 0.02 of the published score. We are far above
it, in every category. A surprisingly good baseline is usually a bug, so we checked it first.

**Our number is real.** We recomputed it from the raw files with Anserini's own searcher and
trec_eval's scorer (`scripts/diagnose/bm25_cross_check.py`). This shares our Lucene index, so it checks
searching and scoring, not indexing:
<!-- generated:bm25-check -->
| Path | nDCG@10 | Recall@100 |
|---|---|---|
| Our code | 0.8526 | 0.9750 |
| Separate path | 0.8524 | 0.9750 |
<!-- /generated:bm25-check -->

The reviewer covered indexing with a separate BM25 that uses neither Lucene nor our code, and found a
similar score (`docs/REVIEWS/phase-1.md`).

**The published one can be reproduced.** The paper names no BM25 software. We compared these setups, ours included:

<!-- generated:bm25-gap -->
| Setup | k1 / b | Overall | TCQ | TAQ | Mean cell gap | Largest |
|---|---|---|---|---|---|---|
| **Published** | not stated | 0.659 | 0.773 | 0.545 | | |
| lucene: English analyzer (our baseline) | 0.9 / 0.4 | 0.853 | 0.932 | 0.773 | 0.194 | 0.302 |
| lucene: English analyzer (our baseline) | 1.2 / 0.75 | 0.842 | 0.920 | 0.765 | 0.183 | 0.277 |
| lucene: English analyzer (our baseline) | 1.5 / 0.75 | 0.834 | 0.913 | 0.755 | 0.175 | 0.260 |
| lucene: split on spaces, case kept | 0.9 / 0.4 | 0.650 | 0.728 | 0.573 | 0.041 | 0.087 |
| lucene: split on spaces, case kept | 1.2 / 0.75 | 0.651 | 0.727 | 0.575 | 0.045 | 0.083 |
| lucene: split on spaces, case kept | 1.5 / 0.75 | 0.642 | 0.722 | 0.563 | 0.044 | 0.092 |
| lucene: split on spaces, lowercased | 0.9 / 0.4 | 0.724 | 0.831 | 0.617 | 0.066 | 0.141 |
| lucene: split on spaces, lowercased | 1.2 / 0.75 | 0.724 | 0.829 | 0.620 | 0.065 | 0.144 |
| lucene: split on spaces, lowercased | 1.5 / 0.75 | 0.716 | 0.824 | 0.608 | 0.058 | 0.132 |
| lucene: words, lowercased | 0.9 / 0.4 | 0.856 | 0.932 | 0.779 | 0.197 | 0.286 |
| lucene: words, lowercased | 1.2 / 0.75 | 0.850 | 0.928 | 0.773 | 0.191 | 0.284 |
| lucene: words, lowercased | 1.5 / 0.75 | 0.843 | 0.925 | 0.761 | 0.184 | 0.273 |
| lucene: words, lowercased, stopwords removed | 0.9 / 0.4 | 0.851 | 0.929 | 0.773 | 0.192 | 0.291 |
| lucene: words, lowercased, stopwords removed | 1.2 / 0.75 | 0.844 | 0.919 | 0.769 | 0.185 | 0.265 |
| lucene: words, lowercased, stopwords removed | 1.5 / 0.75 | 0.833 | 0.914 | 0.751 | 0.174 | 0.251 |
| rank_bm25: split on spaces, case kept | 1.5 / 0.75 | 0.596 | 0.688 | 0.504 | 0.064 | 0.123 |
| rank_bm25: split on spaces, lowercased | 1.5 / 0.75 | 0.662 | 0.778 | 0.546 | 0.006 | 0.014 |
| rank_bm25: words, lowercased | 1.5 / 0.75 | 0.812 | 0.897 | 0.727 | 0.153 | 0.211 |
| rank_bm25: words, lowercased, stopwords removed | 1.5 / 0.75 | 0.832 | 0.913 | 0.751 | 0.173 | 0.251 |
| rank_bm25 without its quirk: split on spaces, lowercased | 1.5 / 0.75 | 0.717 | 0.827 | 0.606 | 0.060 | 0.150 |
<!-- /generated:bm25-gap -->

"Mean cell gap" is the average distance from the ten published query-type and intent scores. One
setup is close on all ten at once:

<!-- generated:bm25-cells -->
| Cell | Published | Closest setup | Difference | Our baseline |
|---|---|---|---|---|
| TCQ, Anomaly / Risk | 0.871 | 0.875 | +0.004 | 0.963 |
| TCQ, Comparison / Trade-off | 0.858 | 0.855 | -0.003 | 0.935 |
| TCQ, Definition / Principle | 0.572 | 0.586 | +0.014 | 0.874 |
| TCQ, Numerical / Specification | 0.677 | 0.681 | +0.004 | 0.933 |
| TCQ, Procedure / Operation | 0.886 | 0.892 | +0.006 | 0.956 |
| TAQ, Anomaly / Risk | 0.616 | 0.620 | +0.004 | 0.818 |
| TAQ, Comparison / Trade-off | 0.609 | 0.601 | -0.008 | 0.779 |
| TAQ, Definition / Principle | 0.458 | 0.463 | +0.005 | 0.725 |
| TAQ, Numerical / Specification | 0.434 | 0.432 | -0.002 | 0.710 |
| TAQ, Procedure / Operation | 0.609 | 0.615 | +0.006 | 0.832 |

Closest setup: rank_bm25, split on spaces, lowercased.
<!-- /generated:bm25-cells -->

Two things hold that setup back:
1. **Splitting only on spaces.** `(STMD)` and `STMD,` become different words from `STMD`, so queries
   miss the technical terms that BM25 depends on.
2. **A quirk of the `rank_bm25` package.** Words in more than half of the passages should count for
   almost nothing. The package gives them a sizeable weight instead (`scripts/diagnose/okapi.py`).
   Removing only this quirk (last row of the setups table) brings the score level with Lucene's on
   the same words.

**What this shows, and what it doesn't**
- It strongly suggests that our corpus, labels and metric match the paper's.
- It is consistent with the paper having used `rank_bm25` this way. Only the author can confirm it.
- The comparison used all queries, test included. It explains the gap and must never be used to pick
  a setup. Our baseline was committed before any run and has not changed, even though one variant
  scored slightly higher.

## What it means for the project
- Plain BM25, set up normally, scores above every model in the paper's Table 6 overall. The best of
  them, Nemotron, still leads on paraphrased Comparison and Numerical queries. The high
  score says as much about STELLA as about BM25: its queries reuse many of the passages' words.
- There is little left to gain on keyword-style (TCQ) queries. The room is in paraphrased (TAQ) ones.
- Adding a weaker dense model could lower the score. Phase 2 has to test that, not assume a gain.
