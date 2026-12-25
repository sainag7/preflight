# Progress

| Phase | Status |
|---|---|
| 0. Scaffold + recon | **Waiting for Sai's approval** |
| 1. Baseline | Not started |
| 2 to 8 | Not started |

## Phase 0
- [x] Private repo, `uv` project, pre-commit with secret scan, CI
- [x] Contracts, config-driven pipeline, fixture corpus, manifest
- [x] Stack check: Java 21, Pyserini and PyTorch work together; FAISS removed (D-006)
- [x] STELLA downloaded and profiled
- [x] Recon report
- [ ] Embedding throughput measured
- [ ] Independent review, and its must-fix findings closed
- [ ] **Sai approves:** LLIS terms, LLM budget cap, where heavy compute runs

## Can start now, by Sai
- Collect about 50 real CAT-45 questions **before** seeing any system output. Include 10 to 15 that
  NASA documents probably can't answer.
- Email the LLIS contact on the data.gov record about reuse, if you want LLIS in.

## Next: Phase 1
Three parallel workstreams: STELLA loader, evaluation harness, BM25. The gate is D-002.
