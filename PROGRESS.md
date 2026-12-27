# Progress

| Phase | Status |
|---|---|
| 0. Scaffold + recon | Done, approved by Sai |
| 1. Baseline | Done, approved by Sai |
| 2. Dense search + fusion | **Waiting for Sai's approval** |
| 3 to 8 | Not started |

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
- [x] Sai approved the phase

## Phase 2
- [x] Resumable embedding job; all 2,405,044 passages embedded with three models on Sai's Mac
- [x] Exact dense search, two fusion methods, paired comparisons
- [x] Evaluation plan committed before any full-corpus dense score (D-015)
- [x] Published Arctic-L and BGE-M3 scores reproduced
- [x] Fusion tuned on dev; five planned test comparisons run. No reliable gain over BM25
      (`docs/RESULTS.md`)
- [x] Independent review: every headline number reproduced with separate code; findings closed
      (`docs/REVIEWS/phase-2.md`)
- [ ] **Sai approves**

## Decisions waiting for Sai
- **Before Phase 3:** a cap on LLM spending.
- **Before Phase 4:** LLIS reuse terms. No scraping until then.

## Next: Phase 3
First, measure single-query latency: the reviewer saw a hybrid query take many seconds on a busy Mac.
Query rewriting, reranking, latency and cost. BM25 and the hybrid both go in as starting points, and dev
decides between them (D-018).
