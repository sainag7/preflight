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

## Phase 2

**1. You spent 30 hours embedding and got no reliable gain. Was it wasted?**
No. The question was whether dense search helps on this benchmark, and now there is an answer with an
interval. Many projects add a vector database without measuring it. A setup error is unlikely: the same
code reproduces two published scores, and a reviewer got the same hybrid score with separate search and
fusion code.

**2. Why did the hybrid win on dev but not on test?**
Two reasons. I kept the best of 66 setups, so part of its lead was luck. And 300 queries are a small sample,
so scores differ between sets anyway; that is probably the larger part. A held-out test set guards against
both.

**3. Why did normalized averaging beat RRF?**
My first guess was that RRF overturns BM25's confident answers. The data said no: that almost never
happens. Most of the difference is on queries BM25 got wrong. RRF only sees positions, so protecting BM25 meant
giving the dense model very little weight, and then it could rarely help. Scores show when BM25's lead is
narrow. That is my best explanation, found after the test, not a planned result.

**4. Why correct for five comparisons?**
Each test has a chance of a false alarm, and five tests have five chances. Holm's method raises the
p-values to account for that. The five were written down before the results, so I couldn't pick the
flattering ones.

**5. How do you search 2.4 million vectors without a vector database?**
Exact search is one matrix product, done in blocks read from disk. It avoids approximation error in the
benchmark. For a live app I would test an approximate index and report how much accuracy it loses.

## Phase 3

**1. Why does a cross-encoder help when a dense model didn't?**
A dense model turns the query and the passage into vectors separately, so it can't compare their words. A
cross-encoder reads both together. That is far slower, so I only use it on the top 100 that BM25 finds.

**2. Why is your default BM25 plus a reranker, and not the hybrid?**
I wrote the rule first: move to a more complex system only if it is reliably better on dev. The reranked
hybrid wasn't. Test showed the same, and the hybrid takes several times as long.

**3. The reranker reads only 100 passages. What if the answer isn't among them?**
Then reranking can't help. BM25's recall at 100 is the ceiling. It is high on this benchmark, but STELLA's
queries share words with their passages. I will check it again on real student questions.

**4. Why mix the reranker's score with BM25's?**
On dev, mixing scored higher than the reranker alone. On test the two were about equal, so I don't claim
that mixing matters.

**5. Why did the biggest model lose?**
I don't know. Size isn't the only difference: the models were trained on different data. I measured it on dev
instead of assuming that bigger is better.

**6. What is missing from this phase?**
How long the two LLM steps take, and whether a larger model would rank better. Also, on dev, rewriting before the local
reranker passed our rule, but test didn't confirm it. I report both and don't add it to the app.

**7. Why would a language model rank worse than a small local model?**
I can't say for sure. The local model was trained for ranking. Also, STELLA counts one passage as right, and the LLM often
picked another passage from the same report. I tried one small model with one prompt, so I don't claim that LLMs can't rerank.

## Phase 4

**1. How do you know you may use these documents?**
Each record says whether it is public, export controlled and copyrighted. I use the full text only when every
field is clear, and a missing field counts as a no. A paper that prints a copyright notice loses its full
text even if the record says it's fine. Otherwise I index the title and abstract, and link to NASA.

**2. How good is search on this collection?**
I only know part of it. The benchmark tells me the method works on similar text. CAT-45 members wrote 30 questions before they
saw any results, and most got no useful written answer. I haven't measured whether the right document was among the search results.

**3. Why passages of 120 words?**
I measured the ranking on STELLA's short passages, so I kept close to that length. Cutting at sentence ends keeps
each passage readable. I haven't tuned the length, because I have no labeled questions here.

**4. What happens when many people search at once?**
Searches run one at a time, because they share one GPU. Up to 20 wait, and after that the server says
it's busy. That is enough for one team. More users would need more machines or a smaller reranker.

**5. What was hardest about the PDFs?**
Old scans. Some have no text, and some lost the spaces between words, which breaks both search and reading.
I drop those passages and fall back to the abstract. Better text recognition would recover some of them.

## Phase 5

**1. How do you stop the model from making things up?**
I don't assume that I can. The writer sees only the passages search found, and must name a source for each sentence.
My code drops sources that don't exist, and a second model checks each sentence against what it cites. Anything that
fails is shown with a warning. The checker can be wrong too, and I haven't compared it with human labels yet. My labels
say whether an answer helped, which is another question.

**2. When does it refuse to answer?**
In two places. If the best passage scores too low, no model is asked. If the writer finds no answer in the passages, it
says so. I set the score limit from benchmark questions, using a rule I committed before seeing any score.

**3. What is wrong with that limit?**
The benchmark has no unanswerable questions, so it only tells me how often I refuse by mistake. It can't tell me how
many bad questions get through. For that I need real questions that NASA's documents don't cover.

**4. What is your grounding rate?**
It's in `docs/RESULTS.md`. On the rocket team's own questions it came out under the floor I had set, and lower than on practice questions that an AI
wrote. A model judges it, and nobody has compared that model with human labels, so I call it a rough signal.

**5. Why not stream the answer word by word?**
Each sentence is tied to its sources, and I only have those once the reply is complete. I show the answer when it is
written and the checks when they finish.
