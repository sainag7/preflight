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
