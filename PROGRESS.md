# Progress

| Phase | Status |
|---|---|
| 0. Scaffold + recon | Done, approved by Sai |
| 1. Baseline | **Waiting for Sai's approval** |
| 2 to 8 | Not started |

## Phase 0
- [x] Private repo, `uv` project, pre-commit with secret scan, CI
- [x] Contracts, config-driven pipeline, fixture corpus, manifest
- [x] Stack check: Java 21, Pyserini and PyTorch work together; FAISS removed (D-006)
- [x] STELLA downloaded and profiled
- [x] Recon report
- [x] Embedding throughput measured
- [x] Independent review, and its must-fix findings closed
- [x] Sai approved the phase

## Can start now, by Sai
- Collect about 50 real CAT-45 questions **before** seeing any system output. Include 10 to 15 that
  NASA documents probably can't answer.
- Email the LLIS contact on the data.gov record about reuse, if you want LLIS in.

## Phase 1
- [x] STELLA loader and verified download
- [x] Dev/test split by document, committed: 300 dev and 700 test queries
- [x] Metrics, intervals and paired tests, checked against trec_eval
- [x] BM25 over all 2,405,044 passages
- [x] Baseline runs committed; gate missed upward and explained (D-010, `docs/RESULTS.md`)
- [x] Independent review and rerun from a clean checkout; all six findings closed
      (`docs/REVIEWS/phase-1.md`)
- [ ] **Sai approves**

## Decisions waiting for Sai
- **Before Phase 2:** where the full-corpus embedding runs.
- **Before Phase 3:** a cap on LLM spending.
- **Before Phase 4:** LLIS reuse terms. No scraping until then.

## Next: Phase 2
Dense retrieval and fusion. First check: reproduce the published Arctic-L score.
