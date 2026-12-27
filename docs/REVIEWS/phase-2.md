# Phase 2 review

Independent review by a separate AI agent that wrote none of the code, on a clean clone of `7a1c9ed`.

**Verdict:** the results hold. No headline number moved, and no leakage or tuning on test was found. The
problems were in the write-up and the tests.

## What the reviewer reproduced
- Lint, format, types and all tests passed.
- Rerunning the hybrid and tuned RRF on test, and Arctic-L on all queries, gave **byte-identical** files.
  Tuning gave the same 66 scores.
- They embedded 524 passages per model without our code, spread over every saved group. The lowest cosine
  similarity to a stored vector was 0.9999. All passage IDs are in corpus order.
- With their own search and fusion code, all seven systems got the same test nDCG@10 to four decimals. BM25 used
  our Lucene index, so this doesn't recheck indexing; Phase 1 did.
- With their own statistics code, all five planned comparisons had the same verdict.
- The 0.02 setup check would have caught a missing query prefix on Arctic-L: it scores 0.643 without one.

The numbers on this page are the reviewer's own and are not backed by a file in `results/`.

## Findings

| # | Finding | Must fix? | Status |
|---|---|---|---|
| 1 | We said half-precision length errors were fixed. Stored vectors still have them, up to 0.00025. Normalizing at search time moves no headline score by more than 0.0004 | Yes | Text corrected (D-016). Search left as it was, because test results were already known |
| 2 | Our explanation of why RRF lost didn't match the data | Yes | Rewritten; the lead recounted it and agrees |
| 3 | The RRF constant was not in the config or the manifest | Yes | Fixed: now required (D-020), RRF runs repeated |
| 4 | 29 of 54 deliberate code breaks passed every test; seven kinds mattered | First three | Tests added for all seven kinds |
| 5 | The dev gain shrank mostly from sampling, and only about a third from choosing the best setup | No | Reworded |
| 6 | Missing disclosures and small wording errors | No | Corrected in `EVAL.md`, `RESULTS.md` and others |
| 7 | A caveat in the ladder tables could never appear | No | Replaced by a line that always shows on dev |

## After the review
The fixes were tested by the lead and **not** seen again by the reviewer.

## Not covered
Re-embedding the full corpus, the paper's own table, and latency.
