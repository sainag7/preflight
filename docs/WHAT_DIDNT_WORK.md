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
