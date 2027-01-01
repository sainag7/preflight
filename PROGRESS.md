# Progress

| Phase | Status |
|---|---|
| 0. Scaffold + recon | Done, approved by Sai |
| 1. Baseline | Done, approved by Sai |
| 2. Dense search + fusion | Done, approved by Sai |
| 3. Rewriting + reranking | Done, approved by Sai |
| 4. Product + search app | Done, approved by Sai. LLIS is left out for now, by Sai's choice |
| 5. Answers + traces | Code done, merge approved by Sai. Stand-in answers written. Labels and failure types done. Not finished: CAT-45's questions are answered, not labeled |
| 6. Judge + fix | Started |
| 7 to 8 | Not started |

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
- [x] LLM client with a spending cap, a ledger and a cache
- [x] Independent review: results reproduced with separate code; findings closed (`docs/REVIEWS/phase-3.md`)
- [x] Plan for the LLM steps committed before any reply existed (`EVAL.md`)
- [x] Query rewriting (rung 3) tuned on dev: a small gain before the local reranker, none that is reliable alone
- [x] LLM reranking (rung 5) on dev: worse than the local reranker
- [x] Independent review of the LLM steps; findings closed (`docs/REVIEWS/phase-3-llm.md`)
- [x] Sai agreed to the paid test runs (2026-12-30)
- [x] Four planned test comparisons: rewriting helps plain BM25 a little and adds nothing reliable to the local reranker. LLM
  reranking is worse than the local reranker
- [x] Sai approved the local parts
- [x] **Sai approves the finished phase** (2026-12-30)

## Phase 4
- [x] NTRS records and reports for two subjects, used only as far as each record allows (D-026, D-028)
- [x] Eight NASA standards, checked against pinned files
- [x] PDF reading, passages with a page or clause, and the product index build
- [x] Search API: `/search`, `/review`, `/doc/{id}`, `/health`
- [x] Web app: search, design review, benchmarks and about pages. Local only
- [ ] **LLIS: not collected, by Sai's choice.** So the LLIS test set and its scores are not done
- [x] Independent review; all findings closed (`docs/REVIEWS/phase-4.md`)
- [x] **Sai approves** (2026-12-29)

## Phase 5
- [x] Rule for declining to answer, committed before any score was seen (`EVAL.md`), then measured
- [x] Answer writer, citation check and six separate outcomes
- [x] Traces in SQLite, export to JSONL, and an offline labeling page
- [x] `/answer` in the API and the answer panel on the website. Hidden without a budget or a sign-in
- [x] Batch script that prints the cost first and spends only when told to
- [x] Independent review; findings closed, with what was left listed (`docs/REVIEWS/phase-5.md`)
- [x] Real answers to 100 stand-in questions, all written by an AI, checked by a second model (`docs/RESULTS.md`)
- [x] Labeling page with all 100, without the checker's verdicts
- [x] **CAT-45's questions.** 30 from members (D-051). The plan asked for about 50, so Sai decides if 30 are enough
- [x] **Grounding rate on real questions.** Measured, and under the 85% floor (`docs/RESULTS.md`)
- [ ] Sai labels the results for CAT-45's 30 questions
- [x] 100 results labeled by Sai (2026-12-30, D-045)
- [x] Five failure types from Sai's notes, with counts, approved by Sai (2026-12-30)
- [x] Sai approved merging the code (2026-12-29)
- [ ] Sai approves the finished phase

## Phase 6
- [x] Plan committed before any judge ran or any fix was tried (`EVAL.md`)
- [x] Page for the second round of labels: 20 results, without the first verdicts
- [x] Cause of the missing answers on our subjects looked into, without paid calls (`docs/RESULTS.md`)
- [x] Second search run on all 100 stand-ins: more on-topic answers, no more off-topic ones (`docs/RESULTS.md`)
- [x] Judge: three prompts scored on Sai's first labels, and the first one chosen by the rule (D-048)
- [x] The nine new answers mixed into the page with the 20 repeats
- [x] Sai labeled the 20 results again (2026-12-31). The two rounds agree well (`docs/RESULTS.md`, D-050)
- [x] Sai labeled the nine new answers. More on-topic questions now get an answer that passes (`docs/RESULTS.md`)
- [ ] The judge's test, once Sai has labeled the answers to CAT-45's questions
- [x] A floor for supported sentences, 85%, set by Sai, and the CI check (D-049)
- [x] Independent review: every number reproduced with separate code. The findings that needed a fix are fixed (`docs/REVIEWS/phase-6.md`)
- [ ] Sai approves the finished phase

## Decisions waiting for Sai
- **Rewriting in the app:** off, and stays off unless Sai says otherwise. The test runs showed no reliable gain over what the app does now, and every search would go to an outside service.
- **The support floor:** answers to CAT-45's questions are under 85%, so the tests fail and the branch with them isn't merged.
- **To finish Phase 5:** whether CAT-45's 30 questions are enough, or about 20 more are needed (D-051).
- **Second search in the app:** off. It helped on the stand-ins (`docs/RESULTS.md`), but adds cost and a wait for refused questions.
- **LLIS:** reuse terms. No scraping until then.
- **Two standards:** NASA-STD-8739.1 and 8739.4 have no release statement in the PDF, so only their scope is
  indexed (D-028). Sai can loosen that rule.
- **AIAA papers that say "No copyright is asserted":** abstract only for now, because they reserve other rights
  (D-028).

## Next
Sai labels the results for CAT-45's questions. Then the judge's one test, Sai's choice about the support floor, and Sai's approval of both phases.
