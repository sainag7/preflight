# AI assistance

This project is built with Claude Code. Sai sets direction, approves each phase, writes the human
labels and reviews the work.

| Phase | AI-written | How it was checked |
|---|---|---|
| 0 | Scaffold, contracts, tests, recon scripts, docs | Automated tests and CI; library checks against NumPy; an independent AI review (`docs/REVIEWS/`); approved by Sai |
| 1 | Loader, split, metrics, statistics, BM25, the evaluation script, the gap investigation, docs. Three AI agents worked in parallel and a fourth merged their work | Automated tests; metrics checked against trec_eval; BM25 checked against Anserini; an independent AI review with a full rerun; Sai's approval pending |
