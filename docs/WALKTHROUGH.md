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

## Phase 2: does meaning help keywords?

**What exists.** Three embedding models over the full corpus, exact dense search, two ways to merge
rankings, and paired comparisons between systems.

**How the vectors are made** (`scripts/build_dense.py`, `index/vectors.py`):
1. Read passages in file order, 20,000 at a time, and embed them on the GPU.
2. Check that every vector is finite and of length 1, then save the group and rename it into place.
3. After an interruption, skip saved groups. Stop if the commit, model, libraries or corpus changed.
4. When every passage is counted, write the metadata and give the index its final name.

The job runs from its own git worktree, so editing code elsewhere doesn't affect it:
```bash
git worktree add --detach .claude/worktrees/embed-job HEAD
cd .claude/worktrees/embed-job && uv sync --extra bench
export PREFLIGHT_DATA_DIR=<main checkout>/data PREFLIGHT_INDEX_DIR=<main checkout>/indexes
caffeinate -is uv run python -m scripts.build_dense --model arctic-embed-l-v2.0 --corpus stella
```

**How a hybrid search works**
1. BM25 and dense search each return 1,000 passages.
2. Dense search (`index/dense.py`) compares the query with every passage in single precision, keeps those
   that could make the top 1,000, and scores them again in double precision.
3. `retrieve/fusion.py` rescales each list to 0..1 and adds them with weights. RRF uses positions instead.

**The parts worth understanding**
- **Query prefixes.** Arctic models expect a short prefix on queries only. Leaving it out raises no error
  and lowers accuracy, so it lives in the model registry (`index/embed.py`).
- **Reproduce first.** Two models have published scores. Matching them shows that the prefix, pooling,
  precision and search are right before anything is built on top.
- **The plan came first.** With 66 setups to try, one will look good by luck. Tuning uses dev, and only five
  comparisons were allowed on test (`scripts/hybrid_tables.py`).

**What happened.** The hybrid won on dev and roughly tied with BM25 on test.

## Phase 3: a slower, closer second look

**What exists.** A cross-encoder reranker that runs on this Mac, a latency script, and an LLM client that
can't spend more than a cap. Query rewriting and LLM reranking use that client.

**How a reranked search works**
1. The first stage (BM25 or the hybrid) finds candidates as before.
2. `index/store.py` looks up the text of the top 50 or 100. Search indexes hold only IDs and numbers.
3. A cross-encoder (`retrieve/rerank.py`) reads the query together with each passage and scores the pair.
4. That score and the first stage's are each rescaled to 0..1 and averaged with a weight.

**The parts worth understanding**
- **Why not rerank everything?** A dense model reads each passage once, ahead of time. A cross-encoder has to
  read it again for every query, so it can only afford the best few.
- **Why keep the first stage's score?** BM25 is very strong here. Throwing its opinion away is one of the
  settings we try (weight 1.0), not something we assume.
- **Batches follow the first stage's order.** Padding shifts scores slightly, so with fixed batches the top 50
  score the same whether 50 or 100 passages are read.
- **The spending cap** (`llm/budget.py`). Before a call, the most it could cost is reserved in a ledger. The
  real cost replaces it afterwards. A crash, timeout or server error leaves the reservation, because the call may have
  been billed. A call that costs more than its reservation stops the run.
- **The LLM cache** (`llm/cache.py`). Models don't repeat themselves exactly. Saved answers make a rerun free
  and identical.

**What happened**
- **Reranking is the first step that beats plain BM25 on test.** Most of the gain is on paraphrased queries.
- **The default is BM25 plus the medium cross-encoder.** Dev chose it, and test agrees that the hybrid adds
  nothing reliable on top.
- **It costs about a second per search on this Mac,** nearly all of it in the cross-encoder. The hybrid takes
  several times as long, because dense search reads every vector from disk.
- **An LLM didn't beat it.** Haiku ranked worse than the local model. Rewriting the question first helps plain keyword search
  a little, but adds nothing reliable once the local model is there.

**The two LLM steps**
- **Rewriting** (`retrieve/rewrite.py`) asks for one better search query. BM25 searches with both, and `rewrite_share` in the
  fusion settings says how much the rewrite counts. If the reply can't be used, the original counts in full.
- **LLM reranking** (`retrieve/listwise.py`) shows the model 20 passages at a time and gets an order back. It starts at the
  bottom of the list, and the windows overlap, so a good passage can climb. Missing or invented numbers are repaired.
- **Saved replies** (`llm/record.py`). Each run saves the replies it used, stored by a fingerprint of the request. A rerun
  uses those and needs no sign-in. Without `--confirm-spend`, a script only counts the missing calls and prints the price.

## Phase 4: documents a rocket team can search

**What exists.** Public NASA reports and standards, cut into passages, behind a small search API and a website.
It all runs on your own computer.

**From NASA to a search result**
1. `scripts/fetch_ntrs.py` and `fetch_standards.py` download slowly and keep every file.
2. `data/ntrs.py` decides from each record how much we may use: full text, abstract only, or nothing.
3. `data/parse.py` turns PDF pages into clean lines, without repeated headers or words split by hyphens.
4. `data/chunk.py` cuts the lines into passages that end with a sentence and remember their page or clause.
5. `scripts/build_product.py` builds three indexes together: words, passage text, and the catalog of sources.
6. `api/service.py` runs the same search as the benchmark's default, then groups passages by document.
7. The website (`web/`) shows each passage with its page in the margin, because that is what you cite.

**The parts worth understanding**
- **Rights are decided per document, and doubt counts against us.** A paper can be on NASA's public server and
  still belong to a publisher. So the PDF itself is checked for a copyright notice too.
- **Clause numbers must count upward.** In a standard, "4.2" could be a clause, a list item or a table row. The code
  looks for the longest run that rises through the document (`data/sections.py`).
- **Three indexes, or none.** They are swapped in together, and the server refuses to start if they come from
  different builds. Otherwise a passage could show under the wrong title.
- **One search at a time.** The rest wait in a short queue. When it is full, people are told to try again.
- **No typed numbers.** `scripts/render_web.py` writes the Benchmarks and About numbers from `results/`, and a test
  fails if they drift apart.

**What we don't know.** How good the results are for real questions. STELLA's scores are about STELLA. That needs
CAT-45's own questions, collected before anyone sees the app's answers.

## Phase 5: written answers you can check

**What exists.** Code that writes a short answer from the passages search found, checks each sentence, and saves
everything for study. It has answered 100 stand-in questions and 30 from CAT-45 members for real.

**From a question to an answer**
1. `api/service.py` searches as usual and keeps the best 8 passages.
2. `generate/abstain.py` looks at the reader model's best score. If it is too low, we say that we found no source, and
   no model is asked.
3. `generate/answer.py` sends the question and the numbered passages to the writer. It must answer from them, or say
   that it can't. Our code turns its numbers into passages.
4. `generate/verify.py` asks a second model about each sentence, showing only the passages that sentence cites.
5. `generate/answerer.py` runs those steps and saves a trace (`trace/`).
6. The website shows the sentences with their sources, then adds the verdicts when they arrive.

**The parts worth understanding**
- **Three states, not two.** A sentence is supported, unsupported or unverified. If a check fails, the sentence is
  marked "Not checked". It never passes by default.
- **An error is not a "no".** A timeout and "the sources don't cover this" both leave you without an answer, but only
  the second says anything about the sources.
- **The threshold rule came before the scores.** `EVAL.md` fixed how to choose it, and was committed first.
- **Cost before spending.** `scripts/write_answers.py` prints what a batch would cost and stops. It needs
  `--confirm-spend` to go on, and the cap from Phase 3 applies either way.
- **Labels stay independent.** `scripts/export_traces.py` makes an offline page for reading and labeling answers. It
  leaves out the checker's verdicts, so they can't sway the person labeling.

**What we don't know.** Whether the answers help a team in a real design review. So far one person, Sai, has judged them. Sai's labels say that most stand-in results failed, usually because there was no
answer (`docs/RESULTS.md`). CAT-45's own 30 questions have been answered and labeled, and the judge failed its test on them (`docs/RESULTS.md`).

## Phase 6: checking the checker, and fixing the biggest failure

**What exists.** A plan, a second search for refused questions, and a judge. Both have run on the stand-in questions and on CAT-45's. The app uses neither. The judge failed its test, so it stays out (D-053).

**The parts worth understanding**
- **Second search** (`generate/second_try.py`). Only for questions without an answer. A model rewords the question, we search again, and
  the same cut-off and writer decide. If a rewording, a search or an answer fails, the first result stands.
- **The judge** (`eval/judge.py`). It reads a question and its answer, and says pass or fail. It isn't told Sai's labels or the citation
  checker's verdicts.
- **TPR and TNR.** Of the answers Sai failed, how many does the judge fail? Of those Sai passed, how many does it pass? One number would
  hide a judge that passes everything.
- **Dev and test.** The judge's prompt may be changed while looking at the first 44 labels. Its real score comes from answers that nobody
  had labeled by then, once.
- **Labeling twice** (`scripts/label_tables.py`). If the same person gave different verdicts on a second look, no judge could match them. So
  we measure that first. Kappa removes the agreement that luck alone would give.
- **The floor** (`scripts/support_floor.py`). Tests fail if too few sentences in the saved stand-in answers are called supported, or if those answers
  were made with older settings or prompts. It guards against getting worse. It doesn't show that the answers are good.

## Phase 7: putting it online

**What exists.** Everything a public site needs, tested on this computer. It isn't online yet.

**From the browser to the search**
1. The website runs on Vercel. `web/lib/forward.ts` passes a few named requests on, and adds the key and the visitor's address.
2. The search server runs on Modal (`deploy/modal_app.py`). Modal turns away anyone without the key.
3. `api/limits.py` counts searches for each address, in memory. Then the search runs as before, one at a time.
4. `trace/pilot.py` saves the question and what it found. Feedback is tied to that by its ID.

**The parts worth understanding**
- **Why the website needs the key.** Limits count by address, and the website is what reports it. If anyone could call the server, they could
  make up a new address each time.
- **Why the question stands after the #.** Browsers never send that part of an address, so the question doesn't land in web logs.
- **Why each start writes its own file.** An old server may still be finishing while a new one starts. In one shared file on a network disk, one
  could overwrite the other. Reading goes over all files.
- **Sleeping saves money.** The server stops after five idle minutes. Clicking in the search box wakes it, so it has a head start while you type.

**What we don't know.** How long the server takes to wake, whether its chip ranks exactly like the Mac's, and whether a team finds any of this useful.
