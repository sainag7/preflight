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
