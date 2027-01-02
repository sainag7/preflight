# Phase 7 review: the code, before going online

Independent review by a separate AI agent that wrote none of the code, on a clean clone of `d156ce1`. Nothing was deployed or spent.

**Verdict:** not ready to go public, because of findings 1 to 3. They are fixed now. The reviewer found no way for a visitor to get the key,
choose their own address or read someone else's question.

The numbers on this page come from one-off checks and are not backed by a file in `results/`.

## Findings

| # | Finding | Must fix? | Status |
|---|---|---|---|
| 1 | After leaving a search for another page, Back changed the address but not the page | Yes | Fixed and tried in a browser from both links. Going back also no longer searches again |
| 2 | One damaged file from an earlier server broke feedback and counts for everyone | Yes | Fixed: it is left out, and `/stats` says how many were |
| 3 | `/health`, `/stats` and `/doc` had no limit, and opening the page woke the server | Before launch | Fixed. Someone can still keep the server awake on purpose (D-058) |
| 4 | An address could be kept longer than the promised hour | Should | Fixed: every request now clears old ones |
| 5 | The deploy guide missed a step, skipped the comparison, and its download worked only once | Should | Fixed. The comparison now exists, but hasn't run |
| 6 | "The server was asleep" was shown when it was only busy | Should | Fixed |
| 7 | The website's proxy let `..` through by itself. Next.js stopped every live attempt | Should | Fixed: only single, listed words pass |
| 8 | The proxy read a body of any size | Should | Fixed: 64 kB at most |
| 9 | A redirect to another host would have received the key | No | Fixed: redirects are refused |
| 10 | A very low limit could have crashed the clean-up of addresses | No | Fixed |
| 11 | Errors for feedback talked about searching, and the keyboard lost its place | No | Fixed |
| 12 | `/health` named the wrong settings on the hosted server | No | Fixed |
| 13 | Some wording in D-055 and D-056 | No | Fixed |
| 14 | The server's image held 2 GB of unused model copies | No | Fixed |

## Deliberate breaks
21 of the reviewer's 31 passed every test, among them switching off the server's lock. Tests were added. We then repeated 23 breaks, and 22 are
caught. The last one changes nothing: it concerns someone who has exactly 0 seconds left to wait. Our first repeat wrongly showed all 23 as caught,
because the copy we broke failed its tests even without a break.

## Not fixed
- Requests that are refused as badly formed don't count towards the limit. They cost almost nothing.
- While the server is being replaced, feedback on a search from the old one can be refused. The page says that it wasn't saved.

## Not checked
Anything on Modal or Vercel themselves: whether the server builds and starts there, its speed and rankings, and how saving works on its disk.
