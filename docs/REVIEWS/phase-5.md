# Phase 5 review

Independent review by a separate AI agent that wrote none of the code, on a clean clone of `2b6920c`. It used fake
replies only. No model was called and nothing was spent.

**Verdict:** the core is sound. The reviewer found no way past the spending cap, and no way for a failed or invented
check to show as supported. But the cost shown before a run was too low, labels could be lost, and the tests missed important
breaks. All findings that needed a fix are fixed, except the parts listed below.

The numbers on this page come from one-off checks and are not backed by a file in `results/`.

## Findings

| # | Finding | Must fix? | Status |
|---|---|---|---|
| 1 | "At most $X" was not the most: nothing limited the number of sentences | Yes | Fixed: 6 sentences at most, enforced in code. A test compares the estimate with what the budget guard sets aside. Repeated calls are not included, and the script says so |
| 2 | In "drop" mode, unsupported sentences vanished before grounding was measured, so every answer looked perfect | Yes | Fixed: dropping only changes what readers see. Traces keep every sentence |
| 3 | The labeling page left out notes without a verdict | Yes | Fixed, and it counts them |
| 4 | No test protected the last steps of a verdict | Yes | Tests added |
| 5 | A burst could pass the limit of 4 answers, and answers were still paid for after the reader left | Should | Fixed. A check that has already started still finishes |
| 6 | "Try again" returned the same cut-off reply from the cache | Should | Fixed: unfinished replies aren't saved |
| 7 | With a budget but no sign-in, each click used up part of the cap | Should | Fixed: answers stay off until there is a sign-in |
| 8 | A title without text could make the search look confident | Should | Fixed. The stand-in counts did not change |
| 9 | Exporting again after adding questions dropped finished labels | Should | Fixed: the choice is stable, and earlier labels are still downloaded |
| 10 | Traces didn't say which code or settings made them, or how long each step took | Should | Fixed. Feedback comes with the pilot |
| 11 | Source numbers inside a sentence pointed to the wrong source | Should | Fixed: they are removed |
| 12 | The threshold in the config was not tied to its measurement | Should | Fixed: a test compares them |
| 13 | Small: wording that overstated the check, a locked trace file held up searches, a search-only server failed to start in a worktree, unchecked answers were offered for labeling, a malformed check ended the stream, keyboard focus was lost, and the cost of failed calls was not reported | No | Fixed |

## Checked again after the fixes
- 31 deliberate breaks, including the reviewer's misses that still apply: all caught, and an unchanged copy passed.
- The page and the labeling page, in a browser, with scripted replies and the real search index.
- A dry run of the batch script on the stand-ins refused as many questions as the threshold measurement did.

## Not fixed
- Traces are never deleted, at roughly 12 KB per search. That is fine for one team, and is due for a decision before the pilot.
- Two identical questions sent at the same moment are probably both paid for.
- Stopping the server lets answers in progress finish, which is at most four.

## Not checked
- **The real API.** The first paid run should be a single question, to see that both models accept our settings.
- Whether a real model follows the rules in the prompts, or resists instructions hidden in a document.
- The labeling page in Firefox or Safari, and either page with a screen reader.
