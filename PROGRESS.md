# Progress

| Phase | Status |
|---|---|
| 0. Scaffold + recon | Done, approved by Sai |
| 1. Baseline | Done, approved by Sai |
| 2. Dense search + fusion | Done, approved by Sai |
| 3. Rewriting + reranking | Local parts done, approved by Sai. LLM parts not started: the budget is $0 |
| 4. Product + search app | In progress. LLIS is left out for now, by Sai's choice |
| 5 to 8 | Not started |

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
- [x] Sai approved the phase

## Phase 3
- [x] Plan, tuning rules and test comparisons committed before any reranker score (`EVAL.md`)
- [x] Three local cross-encoders tuned on dev, from BM25 and from the hybrid
- [x] Five planned test comparisons: reranking clearly beats plain BM25 (`docs/RESULTS.md`)
- [x] Default system chosen on dev: BM25 plus the medium cross-encoder (D-022)
- [x] Latency per stage, disk and cost measured
- [x] LLM client with a spending cap, a ledger and a cache. Never called for real
- [x] Independent review: results reproduced with separate code; findings closed (`docs/REVIEWS/phase-3.md`)
- [ ] **Query rewriting (rung 3): not done.** Needs an LLM budget
- [ ] **LLM reranking (rung 5): not done.** Needs an LLM budget
- [x] Sai approved the local parts

## Phase 4
- [x] NTRS records and reports for two subjects, used only as far as each record allows (D-026, D-028)
- [x] Eight NASA standards, checked against pinned files
- [x] PDF reading, passages with a page or clause, and the product index build
- [x] Search API: `/search`, `/review`, `/doc/{id}`, `/health`
- [x] Web app: search, design review, benchmarks and about pages. Local only
- [ ] **LLIS: not collected, by Sai's choice.** So the LLIS test set and its scores are not done
- [x] Independent review; all findings closed (`docs/REVIEWS/phase-4.md`)
- [x] **Sai approves** (2026-12-29)

## Decisions waiting for Sai
- **To finish Phase 3:** an LLM budget above $0 and an API sign-in, or a decision to leave the LLM parts out.
- **LLIS:** reuse terms. No scraping until then.
- **Two standards:** NASA-STD-8739.1 and 8739.4 have no release statement in the PDF, so only their scope is
  indexed (D-028). Sai can loosen that rule.
- **AIAA papers that say "No copyright is asserted":** abstract only for now, because they reserve other rights
  (D-028).

## Next: Phase 5
Written answers with citations, and traces for Sai to label. It starts only when Sai says so, and needs an
LLM budget.
