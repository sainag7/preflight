# Phase 1 review

Independent review by a separate AI agent that wrote none of the code, on a clean clone of `a30af75`.

**Verdict:** the headline is real and reproduced exactly. No inflation found. Three findings had to be
fixed before closing.

## What the reviewer reproduced
- Lint, format, types and tests passed, with and without the `bench` extra.
- They rebuilt the full index twice, with 8 and with 3 threads. Metrics and per-query files for the full
  and test runs were **byte-identical** to the committed ones both times.
- They wrote a BM25 from the raw files with no Lucene, no stemming and none of our code. It scored 0.868
  with ties in our favor and 0.858 with ties against us, so 0.853 is not inflated by the index.
- No missing, empty or repeated passages, and no IDs in passage or query text.
- The `rank_bm25` explanation reran exactly. In simulation, the 95% intervals covered 94.3%, and the
  permutation test gave 4.5% false positives at 0.05.

The numbers on this page are the reviewer's own and are not backed by a file in `results/`.

## Findings

| # | Finding | Must fix? | Status |
|---|---|---|---|
| 1 | An index didn't record what built it. One with the queries hidden in the passages scored 1.0 and was "reportable" | Yes | Fixed: commit and text fingerprint in `IndexMeta`, copied to the manifest (D-014) |
| 2 | Two reports are in STELLA twice, with a copy on each side of the split. 4 of 700 test queries | Yes | Fixed: copies count as one document, split v2 (D-013) |
| 3 | Overclaims: the cross-check shares our index; Nemotron wins two TAQ categories; `EVAL.md` was edited after the first run | Yes | Reworded |
| 4 | Diagnostic results didn't record their commit | No | Fixed: provenance saved in each file |
| 5 | Five deliberate code breaks were not caught by any test | No | Fixed: a test for each |
| 6 | `EVAL.md` promised latency and index size that weren't reported | No | Index size is in the manifest; latency is Phase 3 |

## After the review
The baseline was rerun after the fixes. All 1,000 rankings are unchanged, and 4 queries moved to a
different document group. The fixes were tested by the lead and **not** seen again by the reviewer.

## Not covered
Rerunning the other gap setups, checking Table 6 and `rank_bm25` against their sources (no web access),
and Phase 0 claims.
