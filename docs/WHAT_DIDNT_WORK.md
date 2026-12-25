# What didn't work

## Phase 0
- **FAISS and PyTorch in one process (macOS).** PyTorch first: crash in `libomp`. FAISS first: my
  first check passed, but adding PyTorch CPU work deadlocked it. The first check was too weak.
- **A failed run that looked finished.** The first embedding timing died because the model weights
  had not downloaded. A `grep` in the pipeline hid the exit code. Nothing was recorded from it.
