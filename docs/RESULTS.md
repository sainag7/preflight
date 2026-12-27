# Results

**So far:** plain BM25 is still our best-supported system. Adding a dense model gave no reliable gain on
the test queries.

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

## What the baseline means for the project
- Plain BM25, set up normally, scores above every model in the paper's Table 6 overall. The best of
  them, Nemotron, still leads on paraphrased Comparison and Numerical queries. The high
  score says as much about STELLA as about BM25: its queries reuse many of the passages' words.
- There is little left to gain on keyword-style (TCQ) queries. The room is in paraphrased (TAQ) ones.
- Adding a weaker dense model could lower the score. Phase 2 has to test that, not assume a gain.

## Dense search and fusion

The question was whether combining BM25 with a dense model beats BM25 alone. The setup checks, tuning
rules and test comparisons were written in `EVAL.md` before any full-corpus dense score existed.

**Setup check.** Two of our three models have published STELLA scores, and we reproduce both. nDCG@10 on
all 1,000 queries:
<!-- generated:dense-setup -->
| Model | Queries | Published | Ours | Difference | Within 0.02? |
|---|---|---|---|---|---|
| Arctic-L v2.0 | All | 0.672 | 0.672 | -0.000 | yes |
| | TCQ | 0.785 | 0.785 | +0.000 | |
| | TAQ | 0.558 | 0.559 | +0.001 | |
| BGE-M3 | All | 0.628 | 0.630 | +0.002 | yes |
| | TCQ | 0.764 | 0.766 | +0.002 | |
| | TAQ | 0.492 | 0.493 | +0.001 | |
<!-- /generated:dense-setup -->

**Tuning, on dev only.** nDCG@10 by weight given to the dense model. 0.0 is BM25 alone, 1.0 is dense alone,
and bold is the choice:
<!-- generated:fusion-tuning -->
| Embedder and method | 0.0 | 0.1 | 0.2 | 0.3 | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 1.0 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Arctic-L v2.0, rrf | 0.867 | **0.868** | 0.855 | 0.845 | 0.836 | 0.833 | 0.812 | 0.794 | 0.777 | 0.754 | 0.712 |
| Arctic-L v2.0, normalized_avg | 0.867 | 0.872 | 0.875 | 0.884 | **0.894** | 0.875 | 0.857 | 0.830 | 0.800 | 0.746 | 0.712 |
| Arctic-M v1.5, rrf | **0.867** | 0.865 | 0.859 | 0.848 | 0.838 | 0.827 | 0.808 | 0.790 | 0.779 | 0.761 | 0.714 |
| Arctic-M v1.5, normalized_avg | 0.867 | 0.868 | 0.872 | 0.875 | **0.876** | 0.874 | 0.856 | 0.825 | 0.789 | 0.751 | 0.714 |
| BGE-M3, rrf | **0.867** | 0.862 | 0.851 | 0.834 | 0.824 | 0.812 | 0.785 | 0.765 | 0.744 | 0.707 | 0.653 |
| BGE-M3, normalized_avg | 0.867 | 0.872 | 0.872 | **0.875** | 0.871 | 0.859 | 0.838 | 0.796 | 0.746 | 0.707 | 0.653 |
<!-- /generated:fusion-tuning -->

Normalized averaging with Arctic-L did best, so that is "the hybrid". The tuned RRF rows give the dense
model little or no weight.

**Order of events.** As planned, Arctic-L and BGE-M3 were scored alone on all 1,000 queries, test included,
before tuning. No hybrid touched test until its config was committed, and tuning read dev only.

**Test queries:**
<!-- generated:ladder-test -->
| System | nDCG@10 | TCQ | TAQ | Recall@100 | MRR@10 |
|---|---|---|---|---|---|
| BM25 | 0.846 [0.821, 0.871] | 0.921 | 0.772 | 0.976 | 0.819 |
| Arctic-L v2.0 | 0.655 [0.623, 0.685] | 0.774 | 0.536 | 0.906 | 0.606 |
| Arctic-M v1.5 | 0.660 [0.629, 0.695] | 0.763 | 0.557 | 0.906 | 0.617 |
| BGE-M3 | 0.620 [0.587, 0.653] | 0.759 | 0.480 | 0.869 | 0.573 |
| BM25 + dense, RRF, equal weights | 0.786 [0.758, 0.811] | 0.864 | 0.708 | 0.984 | 0.745 |
| BM25 + dense, RRF, tuned | 0.838 [0.813, 0.861] | 0.909 | 0.767 | 0.977 | 0.805 |
| BM25 + dense, normalized average, tuned | 0.851 [0.828, 0.872] | 0.918 | 0.784 | 0.987 | 0.820 |
<!-- /generated:ladder-test -->

**The five planned comparisons,** on test, with Holm's correction for making five:
<!-- generated:comparisons -->
| Comparison | Difference in nDCG@10 | p | p, corrected | Verdict |
|---|---|---|---|---|
| Arctic-L v2.0 vs BM25 | -0.191 [-0.226, -0.162] | 0.0001 | 0.0005 | worse |
| Arctic-M v1.5 vs BM25 | -0.186 [-0.220, -0.154] | 0.0001 | 0.0005 | worse |
| BGE-M3 vs BM25 | -0.227 [-0.263, -0.194] | 0.0001 | 0.0005 | worse |
| BM25 + dense, normalized average, tuned vs BM25 | +0.005 [-0.010, +0.019] | 0.5180 | 0.5180 | no reliable difference |
| BM25 + dense, normalized average, tuned vs BM25 + dense, RRF, tuned | +0.013 [+0.004, +0.022] | 0.0083 | 0.0166 | better |
<!-- /generated:comparisons -->

**What this shows**
- **Fusion does not reliably beat BM25 here.** Most of the gain seen on dev did not carry over to test.
  Choosing the best of 66 setups favors lucky ones, and 300 queries are a small sample. The review estimates
  that sampling explains more of the drop than choosing does.
- **Each dense model alone is clearly worse than BM25.**
- **The method matters.** Normalized averaging beat tuned RRF. Checked afterwards: most of its advantage comes
  from queries BM25 got wrong, where it moves more right answers to first place. A likely reason is that RRF
  uses only positions. It can't tell a clear BM25 win from a narrow one, so tuning gave the dense model
  little say.
- As observations only, without a planned test: RRF with equal weights, a common default, scored below
  BM25 alone. The hybrid found slightly more of the relevant passages in its top 100, which could help a
  reranker.

**What it doesn't show.** STELLA's queries share many words with their passages, which favors BM25. Dense
search may matter more for questions written by people. The interval also leaves room for a small gain
or a small loss.

**Dev queries:**
<!-- generated:ladder-dev -->
| System | nDCG@10 | TCQ | TAQ | Recall@100 | MRR@10 |
|---|---|---|---|---|---|
| BM25 | 0.867 [0.836, 0.900] | 0.959 | 0.776 | 0.973 | 0.847 |
| Arctic-L v2.0 | 0.712 [0.662, 0.759] | 0.811 | 0.613 | 0.953 | 0.673 |
| Arctic-M v1.5 | 0.714 [0.668, 0.763] | 0.809 | 0.620 | 0.943 | 0.675 |
| BGE-M3 | 0.653 [0.602, 0.704] | 0.782 | 0.525 | 0.910 | 0.612 |
| BM25 + dense, RRF, equal weights | 0.833 [0.794, 0.869] | 0.909 | 0.756 | 0.987 | 0.796 |
| BM25 + dense, RRF, tuned | 0.868 [0.839, 0.899] | 0.955 | 0.781 | 0.977 | 0.844 |
| BM25 + dense, normalized average, tuned | 0.894 [0.863, 0.924] | 0.949 | 0.839 | 0.983 | 0.872 |

Settings were chosen on these queries, so the hybrid scores are flattering.
<!-- /generated:ladder-dev -->

**The hybrid on all 1,000 queries,** for comparison with the paper only:
<!-- generated:hybrid-full -->
| Queries | n | nDCG@10 | Recall@100 | MRR@10 |
|---|---|---|---|---|
| **All** | 1000 | 0.864 [0.844, 0.881] | 0.986 [0.978, 0.993] | 0.836 [0.812, 0.855] |
| TCQ | 500 | 0.927 [0.912, 0.943] | 1.000 [1.000, 1.000] | 0.906 [0.885, 0.926] |
| TAQ | 500 | 0.801 [0.772, 0.830] | 0.972 [0.957, 0.986] | 0.766 [0.734, 0.799] |
| Anomaly / Risk | 200 | 0.928 [0.895, 0.956] | 0.990 [0.974, 1.000] | 0.913 [0.875, 0.946] |
| Comparison / Trade-off | 200 | 0.881 [0.842, 0.924] | 0.990 [0.977, 1.000] | 0.856 [0.811, 0.905] |
| Definition / Principle | 200 | 0.773 [0.722, 0.819] | 0.970 [0.944, 0.990] | 0.726 [0.670, 0.779] |
| Numerical / Specification | 200 | 0.832 [0.789, 0.874] | 0.990 [0.974, 1.000] | 0.801 [0.748, 0.848] |
| Procedure / Operation | 200 | 0.905 [0.868, 0.938] | 0.990 [0.973, 1.000] | 0.884 [0.840, 0.923] |

Run `20261227T035619Z-hybrid_normalized_avg-full-33a09a`, commit `83c1648`. **Caveat:** tuned on the dev part (about 30%) of these queries.
<!-- /generated:hybrid-full -->
