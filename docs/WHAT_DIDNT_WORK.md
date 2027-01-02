# What didn't work

## Phase 0
- **FAISS and PyTorch in one process (macOS).** PyTorch first: crash in `libomp`. FAISS first: the
  first check passed, but adding PyTorch CPU work deadlocked it. The first check was too weak.
- **A timing sample in file order.** The corpus is grouped by subject, so "later chunks are slower"
  would have mixed heat with subject. The review caught it; the sample is now shuffled.
- **The first manifest design trusted its caller.** It accepted a small corpus labeled as full, and
  read git after the run. The review reproduced both.
- **A failed run that looked finished.** The first embedding timing died because the model weights
  had not downloaded. A `grep` in the pipeline hid the exit code. Nothing was recorded from it.

## Phase 1
- **Matching the published BM25.** We missed the gate by a wide margin, upward. See `docs/RESULTS.md`.
- **The first explanation was incomplete.** Splitting on spaces alone brought the average close to the
  paper's, but the ten category scores didn't match. Stopping at the average would have been wrong.
- **Pyserini's own searcher and command line.** They alter tied scores and download a file on import.
- **Split v1.** Two reports appear in STELLA under two IDs, with one copy in dev and the other in test.
  Splitting by document ID wasn't enough. The review caught it, and v2 fixes it.
- **Trusting an index because the code was clean.** The review built one containing the queries; it scored
  1.0 and counted as reportable. Indexes now carry a fingerprint of their text.
- **A test that quietly read the real corpus.** It replaced the loader in a way that stopped working when
  an import moved. It failed instead of passing, and now replaces the loader directly.

## Phase 2
- **Fusion.** The hybrid looked better than BM25 on dev. On test the gain nearly vanished and is not
  reliable. See `docs/RESULTS.md`.
- **RRF.** With two of the three models, tuning gave the dense side no weight at all. With equal weights
  it scored below BM25 alone.
- **Fixing vector lengths.** Half precision leaves them slightly off. We normalized again in single
  precision, then stored the result in half precision, which brought part of the error back. We first
  wrote that this was fixed; the review measured it and it wasn't. The effect on scores is negligible.
- **Our first explanation of why RRF lost.** We said it overturns BM25's confident answers. The review
  counted, and that almost never happens.
- **A hidden setting.** The RRF constant was only a default in the code. It is now in the config.
- **Running tests during the embedding job.** The Mac was already short of memory, and two parts of the job
  took up to twice as long.
- **A batch of runs that never started.** The script wasn't executable, and the wrapper still reported
  success. The missing runs gave it away, and the wrapper now passes failures on.

## Phase 3
- **The biggest reranker.** It scored below the medium one from both starting points on dev.
- **The hybrid, again.** With a reranker on top, dense search still added nothing reliable, and it is the
  slowest part of a search.
- **Dev scores were flattering again.** All three reranked systems scored lower on test than on dev, and so did
  plain BM25, which has no tuned settings. So part of the drop is just harder queries.
- **Memory-mapped vectors.** One dense query took many seconds, mostly waiting for the disk (D-024). We
  did not save those timings.
- **Tests that missed real breaks.** We broke the new code on purpose in 26 ways, and 10 passed every test.
  Among them were the ledger's lock and the reranker's pinned version. Tests now catch all ten.
- **The first spending guard.** We said its total could never be too low. The review showed that it could:
  server errors and unreadable replies were recorded as free. It had never made a real call. Fixed.
- **Query rewriting on top of the local reranker.** It won on dev by our rule, but test showed no reliable gain. It does help
  plain BM25 a little (`docs/RESULTS.md`). On dev, a made-up passage (`hyde`) did no better than
  a reworded question.
- **LLM reranking.** On dev and test, Haiku lost clearly to the free local reranker, and reordering the local reranker's top 20 made
  the results worse. Part of that may be the benchmark, which accepts only one passage per query.
- **Paying twice for one reply.** The review found that a cut-off reply would have been bought again for every setting we
  tried, with only the first one in the reported cost. It never happened in a real run. Fixed.
- **Tests that missed real breaks, again.** 15 of the reviewer's 28 deliberate breaks passed every test. Tests now cover
  the ones that could change a score or a bill.

## Phase 4
- **Section labels for reports.** Headings in reports follow no common style. We missed many, so passages from the
  middle of a report were labeled "Introduction". Reports now show only the page.
- **Text from old scans.** In a trial build, some passages had lost their spaces ("thecrushloadcanbe"). They matched
  nothing useful and could not be read, so they are dropped.
- **Our first rule for clause numbers.** A numbered list inside an appendix looked more like clauses than the real
  appendices did. Headings of appendices now count for more.
- **An example question about parachutes.** The best match was about gas valves, because the two subjects we collected
  hardly cover parachutes. The search always returns its closest passages, even when none answers the question.
- **Downloading one PDF at a time.** Large scans held up the rest. Transfers now overlap, still at one request a second.
- **LLIS** was not collected, so the planned test on its lessons does not exist.
- **Our first copyright check.** It looked for "copyright" next to a year. The review found papers it missed: notices
  without a year, damaged by scanning, or saying "no copyright is asserted" while reserving other rights. Nothing had
  been published. The new check errs towards using less.
- **Page numbers for text without full stops.** Long tables of words were cut into parts that all cited the first
  page. Every word now keeps its own page.
- **Dropping repeats by title alone.** Different papers called the same thing were treated as one.
- **Tests that missed real breaks, again.** The review broke the new code on purpose, and eleven breaks passed
  every test. The download and build scripts had no tests at all. Both are fixed.
- **A dozen student-style questions, read by eye.** This is not a measurement. Questions about bolt margins, cold O-rings
  and motor pressure swings found useful passages near the top. Others did not: "fin flutter" returned a passage on
  radiator fins third, and a question about crimping wires put a rule on beryllium first. The crimping standard itself
  could only offer its scope, because its PDF has no release statement (D-028). The example questions on the
  home page were picked from the ones that worked.

## Phase 5
- **Casual questions often got no source.** In the second set of stand-ins, many on-topic questions were refused
  (`docs/RESULTS.md`). The threshold came from STELLA's formal wording, which may be why. We haven't tested that.
- **Most results failed Sai's labels.** The most common reason was no answer at all. Of the written answers that failed, most
  had every sentence called supported, so the checking model alone can't find these failures (`docs/RESULTS.md`).
- **The first cost estimate was too low.** It assumed at most six sentences, but nothing enforced that. A long answer
  could have cost several times what the script promised, though never more than the cap.
- **Dropping unsupported sentences flattered the score.** They were removed before grounding was measured, so every
  answer would have looked perfect. The review caught it before any answer was written.
- **The threshold for "no source found" is narrow.** Off-topic stand-in questions often scored just below it. Two got
  through (`results/tuning/abstain.json`).
- **Tests that missed real breaks, for the third time.** 22 of the reviewer's 61 deliberate breaks passed every test.
  One of them set the threshold from the test questions. Tests now cover them.

## Phase 6
- **The judge is far stricter than Sai.** It catches nearly all of Sai's fails, but it also fails about a third of the answers Sai passed.
- **The judge failed its test.** On new answers it failed nearly everything, also most of what Sai passed (`docs/RESULTS.md`). The dev score had
  looked usable. We don't use it (D-053).
- **Two more prompts didn't help.** One passed nearly everything. The other did about as well as the first.
- **Most of CAT-45's questions got no useful answer,** even with the second search.
- **Most refused questions still get no answer.** A second search answers about a third of those on our subjects. The automatic rewording
  piles up terms, and some sources are probably missing from the collection.
- **The new answers have weaker support.** The checking model calls a smaller share of their sentences supported than before.
- **Answers to CAT-45's questions fall below the support floor.** The stand-ins were above it, so they may have
  made the system look better than it is on real questions (`docs/RESULTS.md`). The check failed on them, and
  Sai then chose to hold only the stand-ins to the floor (D-054).
- **Three notes in the second round of labels don't match the page.** They miss text that the page shows, and we don't know why (D-050).
- **STELLA's questions can't test the judge.** Almost none have a source in our collection, so they would only be refused.
