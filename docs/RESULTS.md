# Results

**So far:** BM25 followed by a local cross-encoder is our default system. The reranker gives a clear gain on
the test queries. Adding a dense model gives none we can rely on, with or without the reranker.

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

## Reranking, latency and cost

The question was whether a cross-encoder, which reads the query and a passage together, improves the order.
Everything here runs locally. The rules and test comparisons were written in `EVAL.md` before any reranker
score existed. The steps that use an LLM have [their own section](#query-rewriting-and-llm-reranking).

**Tuning, on dev only.** nDCG@10 by the cross-encoder's share of the final score. Bold marks the choice for
each starting point. The last number in a row's name is how many passages the model reads:
<!-- generated:rerank-tuning -->
| Start, model, passages read | 0.1 | 0.2 | 0.3 | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 1.0 |
|---|---|---|---|---|---|---|---|---|---|---|
| BM25, minilm-l6, 50 | 0.869 | 0.870 | 0.868 | 0.873 | 0.878 | 0.882 | 0.881 | 0.880 | 0.870 | 0.857 |
| BM25, minilm-l6, 100 | 0.869 | 0.868 | 0.868 | 0.873 | 0.881 | 0.887 | 0.886 | 0.887 | 0.875 | 0.862 |
| Hybrid, minilm-l6, 50 | 0.894 | 0.893 | 0.894 | 0.898 | 0.896 | 0.899 | 0.889 | 0.885 | 0.878 | 0.866 |
| Hybrid, minilm-l6, 100 | 0.894 | 0.895 | 0.894 | 0.896 | 0.898 | 0.898 | 0.892 | 0.885 | 0.876 | 0.865 |
| BM25, gte-modernbert, 50 | 0.870 | 0.876 | 0.880 | 0.887 | 0.901 | 0.912 | 0.920 | 0.926 | 0.926 | 0.919 |
| BM25, gte-modernbert, 100 | 0.871 | 0.876 | 0.880 | 0.888 | 0.897 | 0.912 | 0.924 | **0.935** | 0.935 | 0.924 |
| Hybrid, gte-modernbert, 50 | 0.901 | 0.903 | 0.912 | 0.919 | 0.929 | 0.936 | 0.939 | 0.943 | **0.944** | 0.929 |
| Hybrid, gte-modernbert, 100 | 0.901 | 0.904 | 0.910 | 0.923 | 0.931 | 0.937 | 0.938 | 0.944 | 0.944 | 0.930 |
| BM25, bge-v2-m3, 50 | 0.873 | 0.878 | 0.882 | 0.884 | 0.889 | 0.894 | 0.896 | 0.895 | 0.882 | 0.869 |
| BM25, bge-v2-m3, 100 | 0.874 | 0.878 | 0.883 | 0.885 | 0.896 | 0.901 | 0.904 | 0.903 | 0.888 | 0.868 |
| Hybrid, bge-v2-m3, 50 | 0.900 | 0.904 | 0.912 | 0.919 | 0.920 | 0.924 | 0.919 | 0.912 | 0.902 | 0.874 |
| Hybrid, bge-v2-m3, 100 | 0.899 | 0.905 | 0.911 | 0.918 | 0.922 | 0.924 | 0.921 | 0.912 | 0.901 | 0.869 |
<!-- /generated:rerank-tuning -->

The medium-sized model (gte-modernbert) did best from both starting points. The largest one (bge-v2-m3)
scored lower.

**The default system,** chosen on dev by the rule in `EVAL.md`:
<!-- generated:rerank-default -->
| Step, on dev | Difference in nDCG@10 | p | Result |
|---|---|---|---|
| BM25, reranked vs BM25 | +0.068 [+0.044, +0.092] | 0.0001 | move to BM25, reranked |
| Hybrid vs BM25, reranked | -0.041 [-0.059, -0.024] | 0.0001 | keep BM25, reranked |
| Hybrid, reranked vs BM25, reranked | +0.009 [-0.005, +0.024] | 0.2821 | keep BM25, reranked |

**Default system: BM25, reranked** (`configs/rerank_bm25.yaml`).
<!-- /generated:rerank-default -->

**Test queries:**
<!-- generated:rerank-test -->
| System | nDCG@10 | TCQ | TAQ | Recall@100 | MRR@10 |
|---|---|---|---|---|---|
| BM25 | 0.846 [0.821, 0.871] | 0.921 | 0.772 | 0.976 | 0.819 |
| BM25, reranked | 0.912 [0.892, 0.930] | 0.948 | 0.876 | 0.976 | 0.895 |
| Hybrid | 0.851 [0.828, 0.872] | 0.918 | 0.784 | 0.987 | 0.820 |
| Hybrid, reranked | 0.909 [0.887, 0.926] | 0.945 | 0.872 | n/a | 0.889 |
| Cross-encoder's own order | 0.908 [0.886, 0.927] | 0.946 | 0.870 | n/a | 0.889 |
<!-- /generated:rerank-test -->

"n/a" means the system returns only 50 passages.

**The five planned comparisons,** on test, with Holm's correction for making five:
<!-- generated:rerank-comparisons -->
| Comparison | Difference in nDCG@10 | p | p, corrected | Verdict |
|---|---|---|---|---|
| BM25, reranked vs BM25 | +0.066 [+0.048, +0.084] | 0.0001 | 0.0005 | better |
| Hybrid, reranked vs Hybrid | +0.058 [+0.043, +0.074] | 0.0001 | 0.0005 | better |
| Hybrid, reranked vs BM25 | +0.062 [+0.043, +0.081] | 0.0001 | 0.0005 | better |
| Hybrid, reranked vs BM25, reranked | -0.003 [-0.011, +0.004] | 0.3559 | 0.3559 | no reliable difference |
| Cross-encoder's own order vs BM25 | +0.062 [+0.041, +0.082] | 0.0001 | 0.0005 | better |
<!-- /generated:rerank-comparisons -->

**Speed and cost:**
<!-- generated:rerank-latency -->
| System | Total p50 | Total p95 | BM25 p50 | Dense p50 | Rerank p50 | Disk | LLM cost per 1,000 queries |
|---|---|---|---|---|---|---|---|
| BM25 | 0.02 s | 0.03 s | 0.02 s |  |  | 0.3 GB | $0.00 |
| BM25, reranked | 1.11 s | 1.18 s | 0.01 s |  | 1.09 s | 1.5 GB | $0.00 |
| Hybrid | 3.51 s | 4.76 s | 0.07 s | 3.41 s |  | 5.2 GB | $0.00 |
| Hybrid, reranked | 3.91 s | 5.37 s | 0.08 s | 3.07 s | 0.72 s | 6.5 GB | $0.00 |
| Cross-encoder's own order | 4.44 s | 5.91 s | 0.08 s | 3.63 s | 0.73 s | 6.5 GB | $0.00 |

100 dev queries, one at a time, on: Apple M3 Pro, 11 cores, 18 GB, Darwin 27.3.0.
<!-- /generated:rerank-latency -->

- Disk covers the search indexes and the passage text, not the models' weights.
- Dense search is slow because it reads every stored vector from disk for each query. An approximate index
  should be much faster, but we have not measured one.
- Dense times vary between runs, depending on how much memory is free. The last two rows do the same work, so
  the difference between them is noise.
- BM25 takes longer inside the hybrid. A likely cause is that the dense vectors push its index out of memory.

**What this shows**
- **Reranking clearly helps.** It is the first step that beats plain BM25 on test. Most of the gain is on
  paraphrased (TAQ) queries, where BM25 was weakest.
- **Dense search isn't worth it here once there is a reranker.** It showed no reliable gain, and it takes
  several times as long and more disk. The interval still allows a small gain or loss.
- **The dev rule and the test agree** on the default. Test played no part in choosing it.
- As an observation only: ignoring the first stage's score did about as well on test as mixing it in. On dev,
  mixing looked better.

**What it doesn't show.** STELLA has one labeled passage per query, and its queries were written by an LLM
from that passage. A cross-encoder may gain less on questions written by people. One Mac's timings don't
predict a server's.

**Dev queries:**
<!-- generated:rerank-dev -->
| System | nDCG@10 | TCQ | TAQ | Recall@100 | MRR@10 |
|---|---|---|---|---|---|
| BM25 | 0.867 [0.836, 0.900] | 0.959 | 0.776 | 0.973 | 0.847 |
| BM25, reranked | 0.935 [0.913, 0.958] | 0.969 | 0.901 | 0.973 | 0.923 |
| Hybrid | 0.894 [0.863, 0.924] | 0.949 | 0.839 | 0.983 | 0.872 |
| Hybrid, reranked | 0.944 [0.922, 0.965] | 0.974 | 0.914 | n/a | 0.932 |
| Cross-encoder's own order | 0.929 [0.905, 0.952] | 0.966 | 0.892 | n/a | 0.912 |

Settings were chosen on these queries, so tuned scores are flattering.
<!-- /generated:rerank-dev -->

**The default system on all 1,000 queries,** for comparison with the paper only. This run was added after the
test results were known, so that the default has a number to compare:
<!-- generated:rerank-full -->
| Queries | n | nDCG@10 | Recall@100 | MRR@10 |
|---|---|---|---|---|
| **All** | 1000 | 0.919 [0.904, 0.933] | 0.975 [0.964, 0.984] | 0.903 [0.887, 0.919] |
| TCQ | 500 | 0.954 [0.941, 0.966] | 0.998 [0.994, 1.000] | 0.941 [0.925, 0.957] |
| TAQ | 500 | 0.884 [0.860, 0.907] | 0.952 [0.933, 0.970] | 0.865 [0.839, 0.891] |
| Anomaly / Risk | 200 | 0.947 [0.917, 0.971] | 0.975 [0.949, 0.995] | 0.938 [0.904, 0.966] |
| Comparison / Trade-off | 200 | 0.941 [0.913, 0.969] | 0.980 [0.961, 1.000] | 0.928 [0.895, 0.961] |
| Definition / Principle | 200 | 0.857 [0.813, 0.894] | 0.955 [0.920, 0.981] | 0.831 [0.782, 0.872] |
| Numerical / Specification | 200 | 0.908 [0.873, 0.941] | 0.975 [0.954, 0.990] | 0.890 [0.847, 0.927] |
| Procedure / Operation | 200 | 0.943 [0.916, 0.966] | 0.990 [0.973, 1.000] | 0.928 [0.896, 0.956] |

Run `20261227T105452Z-rerank_bm25-full-05f08e`, commit `13292dc`. **Caveat:** tuned on the dev part (about 30%) of these queries.
<!-- /generated:rerank-full -->

We had already run the reranked hybrid on all 1,000 queries, because we expected it to be the main system. It
scores about the same, and the run changed no choice:
<!-- generated:rerank-hybrid-full -->
nDCG@10 0.919 [0.904, 0.934], run `20261227T101915Z-rerank_hybrid-full-0583d5`.
<!-- /generated:rerank-hybrid-full -->

## Query rewriting and LLM reranking
Can an LLM do better than the local system? Claude Haiku 5.5 was used for both steps. The prompts, the settings to try and the
rules were written in `EVAL.md` before any reply existed. Dev
results come first, then the four planned test comparisons.

**Tuning the rewrites, on dev.** nDCG@10 by the rewrite's share of the search. Bold is the choice, by the rule that
prefers a small share when scores are close:
<!-- generated:llm-rewrite-tuning -->
| Method | 0.1 | 0.2 | 0.3 | 0.4 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 1.0 |
|---|---|---|---|---|---|---|---|---|---|---|
| terms | 0.868 | **0.870** | 0.874 | 0.867 | 0.865 | 0.850 | 0.828 | 0.802 | 0.772 | 0.741 |
| hyde | 0.867 | 0.864 | 0.866 | 0.862 | 0.846 | 0.820 | 0.783 | 0.741 | 0.699 | 0.663 |

600 rewrites, 1 unusable, $0.07 in all.
<!-- /generated:llm-rewrite-tuning -->

**All systems on dev:**
<!-- generated:llm-dev -->
| System | nDCG@10 | TCQ | TAQ | Recall@100 | LLM cost per 1,000 queries |
|---|---|---|---|---|---|
| BM25 | 0.867 [0.836, 0.900] | 0.959 | 0.776 | 0.973 | $0.00 |
| BM25, rewritten | 0.870 [0.839, 0.902] | 0.949 | 0.791 | 0.977 | $0.09 |
| BM25, reranked by the LLM | 0.882 [0.853, 0.910] | 0.912 | 0.853 | 0.973 | $3.60 |
| BM25, reranked locally | 0.935 [0.913, 0.958] | 0.969 | 0.901 | 0.973 | $0.00 |
| BM25, rewritten, reranked locally | 0.942 [0.921, 0.963] | 0.973 | 0.910 | 0.977 | $0.09 |
| BM25, reranked locally, then by the LLM | 0.867 [0.833, 0.898] | 0.892 | 0.843 | 0.973 | $0.39 |
<!-- /generated:llm-dev -->

Settings were chosen on these queries, so tuned scores are flattering.

**How sure we can be about the differences.** These are on dev, with no correction for making several comparisons, so they
are for orientation:
<!-- generated:llm-dev-comparisons -->
| Comparison, on dev | Difference in nDCG@10 | p |
|---|---|---|
| BM25, rewritten vs BM25 | +0.003 [-0.008, +0.013] | 0.5801 |
| BM25, rewritten vs BM25, TAQ queries only | +0.015 [+0.002, +0.028] | 0.0257 |
| BM25, reranked by the LLM vs BM25 | +0.015 [-0.017, +0.047] | 0.3522 |
| BM25, reranked by the LLM vs BM25, reranked locally | -0.053 [-0.076, -0.030] | 0.0001 |
<!-- /generated:llm-dev-comparisons -->

**The best benchmark system,** by the rule in `EVAL.md`:
<!-- generated:llm-default -->
| Step, on dev | Difference in nDCG@10 | p | Result |
|---|---|---|---|
| BM25, rewritten, reranked locally vs BM25, reranked locally | +0.006 [+0.001, +0.013] | 0.0312 | move to BM25, rewritten, reranked locally |
| BM25, reranked locally, then by the LLM vs BM25, rewritten, reranked locally | -0.074 [-0.105, -0.048] | 0.0001 | keep BM25, rewritten, reranked locally |

**Default system: BM25, rewritten, reranked locally** (`configs/rewrite_rerank.yaml`).
<!-- /generated:llm-default -->

This doesn't change the app, which still searches without an LLM. Rewriting would send every search to an outside service, so
that is Sai's decision. The test results below give little reason to add it.

**Replies that didn't work as asked,** on dev. A repaired order had repeated, invented or left out a number:
<!-- generated:llm-replies -->
| System | Calls | Unusable replies | Orders we had to repair |
|---|---|---|---|
| BM25, reranked by the LLM | 2700 | 0 | 37 |
| BM25, reranked locally, then by the LLM | 300 | 0 | 3 |
<!-- /generated:llm-replies -->

**Test scores,** 700 queries. Each system ran once, after Sai agreed to the cost:
<!-- generated:llm-test -->
| System | nDCG@10 | TCQ | TAQ | Recall@100 | LLM cost per 1,000 queries |
|---|---|---|---|---|---|
| BM25 | 0.846 [0.821, 0.871] | 0.921 | 0.772 | 0.976 | $0.00 |
| BM25, rewritten | 0.858 [0.834, 0.881] | 0.927 | 0.789 | 0.983 | $0.09 |
| BM25, reranked by the LLM | 0.834 [0.810, 0.855] | 0.859 | 0.809 | 0.976 | $3.59 |
| BM25, reranked locally | 0.912 [0.892, 0.930] | 0.948 | 0.876 | 0.976 | $0.00 |
| BM25, rewritten, reranked locally | 0.914 [0.895, 0.931] | 0.951 | 0.878 | 0.983 | $0.09 |
| BM25, reranked locally, then by the LLM | 0.839 [0.817, 0.861] | 0.871 | 0.806 | 0.976 | $0.39 |
<!-- /generated:llm-test -->

**The four planned comparisons,** on test, with Holm's correction:
<!-- generated:llm-comparisons -->
| Comparison | Difference in nDCG@10 | p | p, corrected | Verdict |
|---|---|---|---|---|
| BM25, rewritten vs BM25 | +0.012 [+0.005, +0.019] | 0.0003 | 0.0006 | better |
| BM25, rewritten, reranked locally vs BM25, reranked locally | +0.002 [-0.001, +0.006] | 0.2275 | 0.2275 | no reliable difference |
| BM25, reranked by the LLM vs BM25, reranked locally | -0.078 [-0.099, -0.058] | 0.0001 | 0.0004 | worse |
| BM25, reranked locally, then by the LLM vs BM25, reranked locally | -0.073 [-0.092, -0.054] | 0.0001 | 0.0004 | worse |

BM25, rewritten vs BM25, TAQ queries only: +0.018 [+0.007, +0.029], p = 0.0024. This one isn't corrected.
<!-- /generated:llm-comparisons -->

**Replies that didn't work as asked,** on test:
<!-- generated:llm-replies-test -->
| System | Calls | Unusable replies | Orders we had to repair |
|---|---|---|---|
| BM25, reranked by the LLM | 6300 | 9 | 128 |
| BM25, reranked locally, then by the LLM | 700 | 0 | 13 |
<!-- /generated:llm-replies-test -->

**What this shows**
- **Rewriting helps plain keyword search a little.** The gain is reliable on test. It wasn't on dev, which has fewer queries.
- **Rewriting adds nothing reliable once there is a local reranker.** The small gain on dev, which made it the best system by our
  rule, was not confirmed on test. The rule is applied on dev only, so the choice above stays as it is.
- **The local reranker clearly beats Haiku,** and it is free. Letting Haiku reorder the local reranker's top 20 made the
  results worse.

**What it doesn't show**
- **That Haiku ranks badly for a reader.** STELLA counts one passage per query as right. In a one-off look at queries where
  Haiku's first choice after the local reranker was wrong, it was often another passage from the same report. A person might
  accept some of those, and nobody has checked.
- **What a larger model or more effort would do.** We tried one model, one prompt per step and low effort.
- **How long it takes.** We didn't measure the delay that a call adds to a search.

## Written answers
**The first real answers,** to the 40 stand-in questions that an AI wrote for testing the software:
<!-- generated:answers-standins -->
| Outcome | Questions |
|---|---|
| Answered | 20 |
| The writer said the passages don't answer it | 5 |
| No source found, so no model was asked | 15 |

The 20 answers have 79 sentences. The checking model called 68 of them supported (86%), and in 45% of the answers every sentence was. Support was judged by a language model that has not been compared with human labels. Treat the shares as a rough signal, not a measurement.

Written by `claude-sonnet-5-6`, checked by `claude-haiku-5-5`, $0.27 in all, commit `6ffaa68`.
<!-- /generated:answers-standins -->

**60 more stand-ins,** written by an AI the way a student might type. They have the same limits as the first 40:
<!-- generated:answers-standins-2 -->
| Outcome | Questions |
|---|---|
| The writer said the passages don't answer it | 11 |
| Answered | 24 |
| No source found, so no model was asked | 25 |

The 24 answers have 95 sentences. The checking model called 89 of them supported (94%), and in 75% of the answers every sentence was. Support was judged by a language model that has not been compared with human labels. Treat the shares as a rough signal, not a measurement.

Written by `claude-sonnet-5-6`, checked by `claude-haiku-5-5`, $0.39 in all, commit `0eeb463`.
<!-- /generated:answers-standins-2 -->

By what the author of the questions expected, which is a guess and not a label:
<!-- generated:answers-standins-2-groups -->
| Outcome | Stand-ins on our subjects | Stand-ins on other subjects |
|---|---|---|
| Answered | 23 | 1 |
| The writer said the passages don't answer it | 10 | 1 |
| No source found, so no model was asked | 14 | 11 |
<!-- /generated:answers-standins-2-groups -->

- **More on-topic questions got no source than in the first set.** Search may miss sources when a question is worded
  casually, or the collection may not cover those topics. Phase 6 looked into it, below.
- **Supported doesn't mean useful.** Some answers only describe what one NASA project did, and the checker still calls
  each sentence supported. It checks sources, not whether the question was answered.

**CAT-45's own questions.** Members wrote 30, before seeing any answer (D-051). They are the ones that count:
<!-- generated:cat45 -->
| Of 30 questions | One search | With a second search |
|---|---|---|
| Answered | 12 | 18 |
| The writer said the passages don't answer it | 8 | 1 |
| No source found, so no model was asked | 10 | 11 |
| Sentences the checking model called supported | 34 of 42, 81.0% [67%, 90%] | 57 of 68, 83.8% [73%, 91%] |

The floor for the stand-ins is 85% (D-049). Both runs cost $0.31 together, commits `57ec58f` and `bc8a83a`.
<!-- /generated:cat45 -->

- **Too few sentences are called supported.** Both shares are under 85%. The stand-ins must stay above that, and
  Sai chose not to hold these questions to it, only to report them (D-054).
- **Why 11 sentences were flagged.** In about half, the checker missed a detail in the cited passage, such as a product's name or whose
  project it was. In one of those the name is in a source that the sentence doesn't cite, which is a real gap. Others explain a term in
  brackets, though most sentences that do so passed. Two say what the passages leave out. The checker disputes both, and says that the one
  on question 023 is partly contradicted. Two AI readings found no clear contradiction. Sai hasn't checked any of this.
- The intervals treat sentences as independent. Sentences in one answer aren't, so the real ones are wider.

**Do the answers help?** Sai labeled all 30 results (D-052). 95% intervals:
<!-- generated:cat45-passes -->
| | One search | With a second search |
|---|---|---|
| Questions with an answer that Sai passed | 5 of 30, 17% [7%, 34%] | 8 of 30, 27% [14%, 44%] |
| Of the written answers alone | 5 of 12, 42% [19%, 68%] | 8 of 18, 44% [25%, 66%] |

Sai passed 0 of the 12 results without an answer. With the second search, 6 of the 8 answers that Sai passed have a sentence that wasn't called supported, and 4 of the 10 that Sai failed.
<!-- /generated:cat45-passes -->

- **Most real questions don't get a useful answer.** Sai also failed every result without an answer. Nobody marked which questions our
  collection should cover, so we can't say how many of those were right to refuse.
- **The second search helps a little.** It adds answers that pass and answers that fail, in about equal numbers.
- **Supported and useful are different things.** An answer with an unsupported sentence was often one that Sai passed.

**What went wrong, by Sai's labels.** Sai marked all 100 results pass or fail, with notes. An AI grouped the notes into types,
and Sai approved them. `EVAL.md` defines the types:
<!-- generated:failures -->
| What went wrong | Results |
|---|---|
| No answer, on a subject we meant to cover | 29 |
| No answer, on a subject we didn't mean to cover | 27 |
| Leaves out a step or explanation the reader needs | 5 |
| Tells what one project did, not what to do | 4 |
| Answers something next to the question | 4 |

Of 100 results, 31 passed and 69 failed. In 13 of the 56 notes on missing answers, the reader wanted a question back or a pointer to where to look.
<!-- /generated:failures -->

- **No answer is the most common failure.** Sai failed every one, also when the subject wasn't one we meant to cover.
  The first kind is the one that better search might fix.
- **Answers that failed were too thin to use.** The notes ask for a method, a missing step or a direct reply. One
  also says that an example in the answer isn't about what was asked, according to its source.

**Does the checking model see these failures?** Mostly not. It checks sources, and Sai judged whether the answer helped:
<!-- generated:failures-support -->
| Written answers | Every sentence called supported | At least one not |
|---|---|---|
| Passed | 19 | 12 |
| Failed | 8 | 5 |
<!-- /generated:failures-support -->

**Read these with care.** The questions are stand-ins written by an AI. Sai says that all verdicts and notes are Sai's own. The page saved
most of them about two seconds apart, and how they were entered isn't recorded (D-045).

**Why on-topic questions get no answer.** An AI put each of the 29 questions into NASA's words after reading them, and we searched again.
No model wrote anything:
<!-- generated:refusals -->
| Refused questions on our subjects | Questions |
|---|---|
| All | 29 |
| Best source scores higher in NASA's words | 25 |
| Scored below the cut-off as asked | 15 |
| Of those, at or above it in NASA's words | 11 |

Cut-off 1.9, commit `8d9749f`.
<!-- /generated:refusals -->

- **Wording is a large part of it.** "Which metals corrode when they touch each other" led to histories of the Kennedy Space Center.
  "Galvanic corrosion of dissimilar metals" led to the section on it in NASA-STD-4003.
- **Some sources are probably missing.** For fin flutter, crimping, O-ring squeeze and heating of a nose cone, the top passages still
  looked off the point. An AI read them, not a person.
- **This is the best case, not a result.** The rewording was done by hand with the failures in view, and a higher score doesn't prove
  that a source answers the question. The next table uses an automatic rewording.

**What a second search changes.** A question without an answer is reworded by a model and searched once more (D-047). The same 100
stand-in questions, before and after:
<!-- generated:second-try -->
| | One search | With a second search |
|---|---|---|
| Stand-ins on our subjects: answered | 42 of 71 (59%) | 51 of 71 (72%) |
| Stand-ins on other subjects: answered | 2 of 29 (7%) | 2 of 29 (7%) |
| Sentences the checking model called supported | 157 of 174 (90%) | 186 of 210 (89%) |

In the 9 new answers alone, 29 of 36 (81%) sentences were called supported. The second try cost $0.22 for 56 refused questions.
<!-- /generated:second-try -->

- **No more off-topic answers.** Some of those questions passed the cut-off the second time, and the writer turned them away.
- **The new answers look weaker.** The checking model calls a smaller share of their sentences supported. There are few of them.
- **An automatic rewording does less than the one by hand.** It piles many terms into one query, and most questions still get no answer.

**Do the new answers help?** Sai labeled them, mixed with 20 results from the first round. Refusals and failed answers both count as not passing,
with 95% intervals for the new answers:
<!-- generated:second-try-passes -->
| Stand-ins on our subjects | One search | With a second search |
|---|---|---|
| Got an answer that Sai passed | 31 of 71 (44%) | 38 of 71 (54%) |

Of the new answers alone, Sai passed 7 of 9, 78% [45%, 94%].
<!-- /generated:second-try-passes -->

- **More questions get an answer that passes.** The fix was built on these questions, so expect less from new ones (`EVAL.md`).
- **Seven of these passes rest on the second round of labels,** and how that was made isn't fully recorded (D-050).
- **Some of it can't be blind.** Three questions were on the page twice, once refused and once answered, which hints at which answer was new.

**Is the answer key steady?** Sai labeled 20 results a second time. Kappa is agreement beyond chance, where 1 is perfect:
<!-- generated:label-rounds -->
| Labeled twice | Same verdict | Cohen's kappa |
|---|---|---|
| All | 19 of 20, 95% [76%, 99%] | 0.90 |
| Written answers only | 13 of 14, 93% [69%, 99%] | 0.85 |

Verdicts that changed: 1 from pass to fail, and 0 from fail to pass.
<!-- /generated:label-rounds -->

- **The rounds agree well, on few results.** The refusals are easy, because an empty answer always fails, so the second row says more.
- **The one changed verdict rests on text that Sai didn't find.** The note says that the sources don't show two numbers. They do, near the
  end of source 1. Two other notes also miss text that the page shows. D-050 says what that means for these labels.

**The judge, on the labels it was built with.** It reads a question and its answer and says pass or fail. Three prompts were tried on the
44 written answers that Sai labeled, with 95% intervals:
<!-- generated:judge-dev -->
| Prompt | TPR: Sai's fails it caught | TNR: Sai's passes it kept | Mean |
|---|---|---|---|
| **v1, chosen** | 12 of 13, 92% [67%, 99%] | 20 of 31, 65% [47%, 79%] | 0.784 |
| v2 | 1 of 13, 8% [1%, 33%] | 31 of 31, 100% [89%, 100%] | 0.538 |
| v3 | 11 of 13, 85% [58%, 96%] | 22 of 31, 71% [53%, 84%] | 0.778 |
<!-- /generated:judge-dev -->

- **These are dev scores,** so they look better than they are. The test is below.
- **It is stricter than Sai.** It fails many answers that Sai found useful, mostly ones built on examples from real projects.
- **Loosening it went too far.** The second prompt passed nearly everything.

**The judge's test.** The chosen prompt, once, on answers that no prompt was built on: CAT-45's and the nine new ones from the second round:
<!-- generated:judge-test -->
| Answers | TPR: Sai's fails it caught | TNR: Sai's passes it kept | Mean |
|---|---|---|---|
| Built on (dev) | 12 of 13, 92% [67%, 99%] | 20 of 31, 65% [47%, 79%] | 0.784 |
| **New (test)** | 12 of 12, 100% [76%, 100%] | 2 of 15, 13% [4%, 38%] | 0.567 |

It failed 25 of the 27 new answers, and 18 of the 18 to CAT-45's questions. A judge that fails everything has a mean of 0.5. Prompt v1, commit `07f2726`.
<!-- /generated:judge-test -->

- **The judge isn't usable.** It catches the bad answers only because it fails nearly all of them. It barely tells Sai's passes from fails.
- We don't use it in the app or for any claim (D-053).
- The test depends on Sai's verdicts, and we couldn't explain everything about how those were recorded (D-050, D-052).

**When we say "no source found".** The rule was fixed in `EVAL.md` before any score was seen. The STELLA rows count
only questions whose right passage was among the top 8, so every refusal there is a mistake:
<!-- generated:abstain -->
| Questions | n | Refused | Share |
|---|---|---|---|
| STELLA dev, used to set the threshold | 292 | 12 | 4.1% |
| STELLA test, measured once | 673 | 26 | 3.9% |
| Stand-ins on our subjects | 24 | 1 | 4.2% |
| Stand-ins on other subjects | 16 | 14 | 87.5% |

Threshold 1.9, commit `553b765`.
<!-- /generated:abstain -->

- **Wrong refusals are about as rare on test as on dev,** as the rule intended.
- **The stand-ins are only a check of the software.** An AI wrote them and decided which ones the collection should
  cover. Nobody has checked that.
- **The threshold is not a safe line.** Many stand-ins on other subjects scored just under it, so slightly different
  questions could get through. The writer can still say that its passages don't answer.
