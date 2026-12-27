# Phase 3 review

Independent review by a separate AI agent that wrote none of the code, on a clean clone of `448da7a`.

**Verdict:** the search results hold. No headline number moved, and no leakage or tuning on test was found. The
spending guard for LLM calls had real faults, and one run was not disclosed. No LLM call has ever been made.

## What the reviewer reproduced
- Lint, format, types and all tests passed.
- **The default system on test:** rerunning it gave **byte-identical** files.
- **Their own reranking code,** without ours: the same top 10 on all 80 sampled test queries. It used BM25
  candidates from our index.
- **Their own statistics code:** the same scores, the same three tuning choices, the same five verdicts and the
  same default system.
- **The largest reranker is set up correctly,** so its lower score is real. Swapping its two inputs on purpose
  made it much worse.
- Cutting long passages never affected a relevant one with any of the three models.
- 100,570 stored passages match STELLA's text exactly.
- **Order of events:** the plan and the configs were committed before the runs that used them.

The numbers on this page are the reviewer's own and are not backed by a file in `results/`.

## Findings

| # | Finding | Must fix? | Status |
|---|---|---|---|
| 1 | The spending total could be too low: server errors and unreadable replies counted as free | Yes | Fixed. Only clear refusals are free, and every retry reserves its own money |
| 2 | A not-a-number amount or a negative answer length got past the cap | Yes | Fixed: both are refused |
| 3 | The reranked hybrid's run on all queries was committed but not mentioned | Yes | Disclosed in `RESULTS.md` |
| 4 | US-only routing and prompt-cache writes cost more than we counted | Before spending | Fixed: global routing is requested, cache writes count double |
| 5 | A call costing more than its reservation went unnoticed | Before spending | Fixed: it is recorded and stops the run |
| 6 | A second clone would start an empty ledger | No | Documented (D-025) |
| 7 | Differences between two dense timings are noise | Add a note | Note added |
| 8 | Some timing claims had no saved evidence, and one comment cited the wrong page | Citation | Citation fixed, claims marked as informal |
| 9 | "Both" should have said "all three" | No | Corrected |
| 10 | 19 of 46 deliberate code breaks passed every test; some were harmless | No | Tests added for the ones that matter, except those below |

**Left as they are:** no test notices if the latency script times test queries instead of dev ones, which
would not affect any choice, or if a ledger line is not flushed at once, because closing the file does that.

## After the review
The fixes were tested by the lead and **not** seen again by the reviewer.

## Not covered
Real API behavior, rerunning the reranked hybrid on test, repeating the full tuning, and indexing, which earlier
phases reviewed.
