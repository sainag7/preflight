# Walkthrough

## Phase 0: contracts before code

**What exists.** Shared types, stage interfaces, a config format, a pipeline that connects stages,
and a manifest that records each run. There is no real retriever yet; tests use small fakes.

**How a query flows** (`src/preflight/retrieve/pipeline.py`):
1. The optional rewriter turns one query into several. Each remembers its parent.
2. Every retriever searches with every version, giving named lists: `bm25`, `bm25@rw1`, and so on.
3. The fuser merges the lists into one.
4. The optional reranker reorders the top results using the user's original words.
5. Out comes a `RetrievalResult` with candidates, a score per stage, and a time per stage.

**Why it looks like this**
- **Interfaces are Protocols.** A stage only needs the right methods, so people can build in
  parallel, and a ten-line fake can stand in for a model.
- **One YAML file is one ablation rung.** The full config and its hash go into the manifest, so a
  number can be traced to exactly what produced it.
- **The pipeline refuses mismatches.** If the config says "rerank" and no reranker is given, it
  stops. Otherwise results would carry the wrong label.
- **Every ranked list is checked.** A duplicate or misordered hit doesn't crash; it just makes
  nDCG wrong. The review found this gap, and `retrieve/checks.py` closes it.
- **Git is read before the run, not after.** Otherwise a commit made mid-run would get credit for
  results it didn't produce.
- **Rules live in types where possible.** "Tuned on test" isn't a legal value, and a sentence with
  no citation can't be marked supported.

**What recon changed.** The published table was fine and the blueprint misread it. Query passages
share documents, so the split and statistics use documents. FAISS and PyTorch can't share a process
on this Mac, so exact search won't use FAISS.

## Phase 1: a baseline you can trust

**What exists.** A STELLA loader, a dev/test split, metrics with intervals, a BM25 index, and one
command that connects them and saves a traceable run.

**How a number is made** (`scripts/run_eval.py`):
1. Refuse to start if there is uncommitted code, or if the label files aren't the pinned ones.
2. Load the queries and keep those in the chosen split.
3. Build the pipeline from the YAML config (`retrieve/factory.py`).
4. BM25 returns up to 1,000 passages per query (`index/bm25.py`).
5. `eval/harness.py` finds the rank of the relevant passage and computes the metrics and intervals.
6. Save `manifest.json`, `metrics.json` and `per_query.jsonl` together, or nothing at all.

**The parts worth understanding**
- **The split** (`eval/splits.py`) visits documents from largest to smallest and puts each on the side
  that keeps every intent nearest 30% dev. Order comes from a hash, so file order doesn't matter. Two
  reports that STELLA holds under two IDs count as one document each.
- **Ties** (`exact_top_k`). Many passages have identical text, so their scores tie. If ranks 1,000 and
  1,001 tie, Lucene picks one arbitrarily. We fetch until the tie ends, sort by ID, then cut.
- **The fingerprint.** The index stores a SHA-256 of everything that went in. Only STELLA's exact text can
  back a headline number.
- **Counting** happens three times: passages read, passages indexed, passages in the opened index. A
  smaller corpus is easier, so losing passages would quietly raise the score.
- **The bootstrap** (`eval/stats.py`) draws whole documents, because queries about one document
  succeed or fail together.

**What happened.** The baseline came out far above the paper's. `docs/RESULTS.md` has the
investigation: check our number a second way, then find a setup that reproduces theirs.
