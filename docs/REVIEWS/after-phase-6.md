# Review of the work after Phase 6

Independent review by a separate AI agent that wrote none of the code, on a clean clone of `1a2619e`. It covers CAT-45's questions, Sai's labels
for them, the judge's test, the floor's new scope and the approval of Phases 5 and 6 (D-051 to D-055). Nothing was spent.

**Verdict:** the numbers and the order of events hold up. The plan came before the runs, the labels before the judge, and the judge ran once on
the right 27 answers. But one paragraph about flagged sentences was kinder than its evidence.

The numbers on this page come from one-off checks and are not backed by a file in `results/`.

## Findings

| # | Finding | Status |
|---|---|---|
| 1 | `docs/RESULTS.md` said that no flagged sentence is contradicted, without saying that the checker calls one partly contradicted. Its reasons for the flags were wrong too | Fixed, after reading all 11 reasons again |
| 2 | D-051 and D-052 said more than the answers given to the reviewer | They match the full text of the options that Sai chose, which the reviewer hadn't seen. Both now say that it was a chosen answer |
| 3 | `EVAL.md` said that all went as planned. The labels were made outside the page that hides the checker's verdicts | Fixed. Whether Sai saw them isn't known |
| 4 | D-054 didn't say that it undid part of an earlier review's fix, or that a test was reversed | Fixed: recorded as an exception to our rule |
| 5 | Stale text in the walkthrough and the interview notes | Fixed |
| 6 | Nothing tested the logic of the CAT-45 tables. A wrong count would have been published with all tests passing | Fixed with made-up data that has known answers |
| 7 | `--round` was ignored next to `--new-from`, and the example could have mixed in stand-ins | Fixed |
| 8 | The mismatch in the epoxy note resembles the ones in D-050 | Linked in D-052 |
| 9 | 6 of 31 deliberate breaks passed every test | Tests added for five. The sixth changes a cost by less than a cent, and the spending ledger isn't published, so a test can't check it |

## Not checked
Whether Sai's verdicts are right, which notes D-052 compared, the labeling page in a browser, current prices, and whether the members agreed to
have their questions published.
