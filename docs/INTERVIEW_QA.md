# Interview questions

## Phase 0

**1. STELLA only has a test set. How do you avoid tuning on it?**
I split it once, with a fixed seed, into about 30% dev and 70% test. Every choice is made on dev.
The split is by source document, because several query passages come from the same report. The run
manifest can't even record "tuned on test".

**2. Why resample documents in the bootstrap instead of queries?**
Each passage has two queries, and some documents have several passages, so those scores move
together. Treating them as independent overstates how much data I have and makes the intervals too
narrow.

**3. What does nDCG@10 mean when each query has one relevant passage?**
It depends only on that passage's rank: `1 / log2(rank + 1)`, or zero past rank 10. It behaves like
MRR with a gentler penalty. The weakness is that a good but unlabeled passage counts as wrong.

**4. Why not use LangChain, or FAISS for exact search?**
The project is about the retrieval decisions a framework hides. Exact search is a matrix product, so
FAISS adds no accuracy. On my Mac it also conflicted with PyTorch's OpenMP runtime: one import order
crashed and the other deadlocked. An approximate index is a separate, later question.

**5. How does someone know a number in your README is real?**
Each comes from a committed run with a manifest: git commit, config hash, dataset revision, split
hash and model revisions. Only runs from a clean commit on the full corpus count as reportable.
