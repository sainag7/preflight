# AI assistance

This project is built with Claude Code. Sai sets direction, approves each phase, writes the human
labels and reviews the work.

| Phase | AI-written | How it was checked |
|---|---|---|
| 0 | Scaffold, contracts, tests, recon scripts, docs | Automated tests and CI; library checks against NumPy; an independent AI review (`docs/REVIEWS/`); approved by Sai |
| 1 | Loader, split, metrics, statistics, BM25, the evaluation script, the gap investigation, docs. Three AI agents worked in parallel and a fourth merged their work | Automated tests; metrics checked against trec_eval; BM25 checked against Anserini; an independent AI review with a full rerun; approved by Sai |
| 2 | Embedding job, dense search, fusion, tuning, comparisons, docs | Automated tests; two published scores reproduced; an independent AI review with separate search, fusion and statistics code; approved by Sai |
| 3 | Reranking, passage store, latency script, LLM client and spending cap, tuning, comparisons, docs. Later: query rewriting and LLM reranking | Automated tests; deliberate code breaks; an independent AI review with separate scoring and statistics code; approved by Sai. The LLM steps: a second AI review that reproduced the tuning; approved by Sai |
| 4 | NTRS and standards collection, PDF reading, passages, search API, web app, docs | Automated tests; passages and searches read by the AI, not scored; the app tried in a browser on desktop and phone sizes; an independent AI review; approved by Sai |
| 5 | Answer writing and checking code, prompts, traces, labeling page, 100 stand-in questions, docs. The app's answers are written and checked by Claude models | Automated tests with fake replies; the page tried in a browser with scripted answers; the stand-in answers read by the AI, not labeled; an independent AI review; approved by Sai |
| 6 | Second search, judge and its prompts, relabel page, support floor, tables, docs. An AI also reworded 29 questions by hand for the diagnosis. Claude models rewrite, answer and judge | Automated tests with fake replies; deliberate code breaks; an independent AI review that recomputed every number with separate code; labels as described in D-045, D-050 and D-052; approved by Sai. Answers to CAT-45's questions and the judge's test came after that review, and a second AI review covered them |
| 7 | Feedback, limits, saved questions, the website's proxy, deploy setup, docs | Automated tests; the app tried in a browser on desktop and phone sizes; an independent AI review. Not online yet |
