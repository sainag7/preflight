# Phase 4 review

Independent review by a separate AI agent that wrote none of the code, on a clean clone of `f9328ab`. About a
fifth of the reports had been downloaded by then.

**Verdict:** the search app works, and every benchmark number on it matches the evidence. But the copyright check
let papers through, and some citations named the wrong page. Both are fixed. Nothing had been published.

## What the reviewer checked and found sound
- **The rights rule:** separate code over all 5,456 records found none that we use more of than the rule allows.
  Every PDF link belongs to its own record.
- **Standards:** the same six PDFs carry the release statement. No wrong clause number was found.
- **`benchmarks.json`:** all 41 numbers matched, with the ranges checked by their own bootstrap.
- **The API** recovers after errors, uses its database from one thread and refuses to start when loading fails.
- **The website:** no way found to inject content, no NASA logo, the disclaimer is there, and text contrast is good.

The numbers on this page are the reviewer's and mine from one-off checks, and are not backed by a file in `results/`.

## Findings

| # | Finding | Must fix? | Status |
|---|---|---|---|
| 1 | Papers with a publisher's notice passed our check when the year was missing or the scan was damaged | Yes | Fixed: wider wording, tested on the real examples |
| 2 | "No copyright is asserted" was accepted as a government work, though those papers reserve other rights | Yes | Fixed the strict way: abstract only. **Sai can loosen it** (D-028) |
| 3 | The README's download command left out the PDFs, and the build didn't notice | Yes | Fixed, and an unfinished download now stops the build |
| 4 | Some passages cited a page they weren't on | Should | Fixed: every word keeps its page, and a passage over two pages names both |
| 5 | The page is the PDF's count, not the printed number | Should | Labeled "PDF p.", and explained on the About page |
| 6 | Release forms and staff contact details were searchable | Should | Forms are skipped; emails and phone numbers in reports are masked |
| 7 | One standard's footer sat inside its passages | Should | Fixed |
| 8 | Different papers with the same title were treated as one | Should | Fixed: they must share an author. The best abstract is kept |
| 9 | Eleven deliberate breaks passed every test, and the scripts had no tests | Should | Tests added |
| 10 | Small: abandoned reviews kept running, health checks waited in the queue, half an emoji crashed a search, heading order, overstated wording | No | Fixed |

## Checked again after the fixes
- Every one of 1,246 standards passages was on its cited page, by a separate check on the raw page text. So were all but
  28 of 15,210 report passages. The leftovers I looked at were text inside figures. On the final collection: all 1,240
  standards passages checked, and all but 70 of 50,593 report passages.
- 17 deliberate breaks: 14 were caught at first, and all 17 after three more tests.

- **All 3,176 downloaded reports, with a deliberately broad search for rights wording.** It found two more kinds that
  the check missed: one report limited to government agencies, and preprints that ask not to be reproduced without
  permission. NASA's records call all of them public. Both kinds are now blocked.

## Not checked
- The reviewer did not run the real ranking or use the app in a browser. The author did.
- How well search answers real questions. That needs CAT-45's own questions.
- The legal meaning of AIAA's notice. We took the strict reading.
- Two reports mention limits in passing: 20190001451 and 20030065949. **Sai may want to read them.**
