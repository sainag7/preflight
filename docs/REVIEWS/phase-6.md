# Phase 6 review

Independent review by a separate AI agent that wrote none of the code, on a clean clone of `7b25a45`. No model was called and nothing was spent.

**Verdict:** every Phase 6 number was right. The reviewer recomputed them with separate code and compared them with the traces, the saved
replies and the real search. The plan was committed before anything ran. But D-050 said something false about Sai's labels, the judge's
one-time test could have been used up on the wrong answers, and the check on supported sentences could pass on a failed run.

The numbers on this page come from one-off checks and are not backed by a file in `results/`.

## Findings

| # | Finding | Must fix? | Status |
|---|---|---|---|
| 1 | D-050 said that Sai's second labels weren't saved in the page's order. They were. The question we asked Sai said it too | Yes | Fixed, with the correction written out in D-050, and Sai told |
| 2 | The judge's test accepted answers its prompts were built on, a renamed copy of the old labels, and any prompt. It runs only once, so one mistake would have used it up | Yes | Fixed: known answers are left out by their text, and only the chosen prompt is tested. An old test had relied on the hole, so it was rewritten |
| 3 | The floor passed when 98 of 100 questions had failed, and many good answers to other questions could hide a bad result | Should | Fixed: every question needs a finished result from committed code, and other questions are checked apart |
| 4 | The floor didn't notice changed search settings | Should | Fixed for the settings. A new version of the collection isn't noticed (D-049) |
| 5 | The judge's test was put off, and the plan didn't say so | Should | Fixed in `EVAL.md` |
| 6 | Stale or too strong wording in four documents | Should | Fixed |
| 7 | One failed search in the second try lost the results file of a paid batch | Should | Fixed: that question keeps its first result |
| 8 | A reply from the judge without a decision stopped the run | Should | Fixed: it counts as no verdict. A failed call still stops the run on purpose, because the test runs once. Replies already paid for are kept |
| 9 | A note saved without a verdict would have counted as a fail | Should | Fixed: such a file is refused. No label was affected |
| 10 | 16 of 59 deliberate breaks passed every test | Should | Tests added for 15. The last one can't change a result |
| 11 | The table of passing answers didn't point to D-050 | No | Fixed |

## Checked again after the fixes
- 29 deliberate breaks, including the 15: all caught, and an unchanged copy passed.
- Dry runs of the judge's test. With Sai's second labels it leaves out the 14 repeats and keeps the nine new answers. The renamed copy is refused.

## Not fixed
- **The judge has no score on unseen labels,** so Phase 6 isn't finished. It needs CAT-45's questions.
- If a model declines during the second try, that replaces "no source found". We keep this, because a source was found. It hasn't happened yet.
- The labeling page's source code holds question IDs that show whether the author meant us to cover a question. The page doesn't show them.

## Not checked
- Anything that needs a paid call, such as whether new replies would score the same.
- Whether Sai's verdicts are right, or how the notes were entered.
- Whether an answer with hidden instructions could sway the judge.
- The labeling page in a browser, the website, and current prices.

## After this review
CAT-45's questions, the judge's test and the floor's new scope came later (D-051 to D-054), and this review doesn't cover them. Sai approved
the phase on 2027-01-02, knowing that.
