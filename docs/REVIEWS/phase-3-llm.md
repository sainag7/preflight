# Phase 3 review: the LLM steps

Independent review by a separate AI agent that wrote none of the code, on a clean clone of `bf03b47`. It could not call a model
or spend anything. The reranking runs on dev were still going, so it did not see their scores.

**Verdict:** the tuning result is sound and reproduces exactly. Two bugs had to be fixed before any larger paid run. Neither
affected a finished run: no reply was cut off or malformed.

The numbers on this page come from one-off checks and are not backed by a file in `results/`.

## What it reproduced
With its own fusion and scoring code, all 20 tuning settings matched to six decimals. All 600 saved replies belong to dev
questions, and no test question was found among them. The plan was committed before the first reply.

## Findings

| # | Finding | Must fix? | Status |
|---|---|---|---|
| 1 | A cut-off reply was paid for again each time it was needed, and the reported cost showed it once | Yes | Fixed: one run sends a request once, also when threads ask at the same moment |
| 2 | A malformed reply stopped the run and was lost, though the plan says it changes nothing | Yes | Fixed |
| 3 | A replay could use another run's reply to the same request | Should | Fixed: conflicting files are refused |
| 4 | A run whose LLM step failed completely looked like a normal result | Should | Fixed: failures are counted, and a run with mostly unusable replies isn't saved |
| 5 | The gain from rewriting was shown without a baseline or an interval. It is not reliable | Should | Fixed: `docs/RESULTS.md` shows both |
| 6 | Several pages still said that nothing had run | Should | Fixed |
| 7 | The price estimate guessed the size of a token wrongly | No | Fixed with real usage |
| 8 | Passages that the LLM never read got a score from it | No | Fixed. No order changed |

15 of its 28 deliberate breaks passed every test. Tests now cover the 11 that could change a score or a bill, and two of the
other four.

## After the review
The rest of the runs on dev and all runs on test came later, so the reviewer didn't see them. We checked the test runs ourselves:
- `rewrite_bm25` and `listwise_bm25` were repeated from the saved replies with a cap of $0. Every score matched byte for byte.
- A separate script, using none of the project's scoring or statistics code, gave the same scores and the same verdicts.

## Not fixed
- After a crash, the price shown is too high, because it doesn't count replies that are already in the local cache.
- For the two systems with a local reranker, showing the price takes minutes, because that reranker has to run first.

## Not checked
How good the stand-in answers are, how long LLM calls take, and today's prices.
