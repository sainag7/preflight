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

## Phase 1

**1. Your BM25 beats the published BM25 by a wide margin. Why should I believe it?**
I didn't, at first. I recomputed it from the raw files with a different searcher and scorer and got the
same answer. Then I looked for a setup that gives the paper's numbers. The `rank_bm25` package with
text split on spaces matches all ten published category scores closely. So the data and metric agree;
the difference is in how text becomes words.

**2. Why does splitting on spaces hurt so much?**
"(STMD)" and "STMD" become different words, so the query never matches. Technical terms often sit
next to brackets and commas, and they are the rare words BM25 relies on most.

**3. You tried many setups on all the queries. Isn't that tuning on test?**
It would be if I had picked one. My baseline was committed before any run and didn't change, even
though one variant scored slightly higher. The search only explains someone else's number.

**4. Why do ties matter in a search engine?**
Many STELLA passages have identical text, so their scores are equal. Lucene orders ties by internal
position, which depends on how threads interleaved while indexing. Without a fixed rule, rebuilding
the index could change the metric. I break ties by passage ID, including at the cutoff.

**5. If BM25 already beats every published model, what is left to do?**
The paraphrased queries, where BM25 is clearly weaker. And STELLA's queries were written by an LLM that
was reading the passage, so they share its words. Real students won't have the passage in front of
them, which is why I report their questions separately.
