# Decisions

Newest last. Each entry: what, why, and what it costs. Changing a contract
(`schemas.py`, `interfaces.py`, `config.py`) needs an entry here.

## D-001: The blueprint is kept verbatim; corrections live here
`preflight-blueprint.md` is the approved spec. Where facts differ, this file wins.
- Section 4, question 2: Table 6 is **not** misaligned. BM25's TCQ average is the sixth TCQ
  column, not 0.677 (`docs/RECON.md`, section 2).

## D-002: BM25 reproduction gate, set before running anything
Overall nDCG@10 on all 1,000 queries must land within ±0.02 of the published 0.659, or the gap
is explained with the per-intent numbers. **Why now:** a tolerance chosen after seeing the
result is not a gate. **Cost:** the paper gives no BM25 settings, so we may end up explaining.

## D-003: Split by source document, not by passage
Stratified by intent, about 30% dev and 70% test. **Why:** several query passages share a
document, and splitting by passage could put one document on both sides. This is stricter than
Section 6.1. **Cost:** the split sizes could only be approximate. In the end they are exact.
**Updated by D-013.**

## D-004: Resample documents, not queries
Bootstrap intervals and permutation tests use the source document as the unit. **Why:** the TCQ
and TAQ queries for a passage, and passages from one document, are correlated. Treating them as
independent makes intervals too narrow. **Cost:** wider, less flattering intervals.

## D-005: Contract changes from Section 5
- `Embedder` has `embed_queries` and `embed_passages`. Arctic needs a prefix on queries only,
  and a single `embed` would let us forget it without any error.
- `Retriever.search_batch`: one pass over the vectors can serve many queries.
- `Query` gains `intent`, `source_doc_id`, `parent_query_id`; `Passage` gains `ordinal`, `locator`.
- `LLMResponse` is new. `RunManifest` gains `split_hash`, `tuned_on`, `git_dirty`, `command`.
- `tuned_on` accepts only `none` or `dev`, so tuning on test cannot be recorded.
- `Pipeline.run_batch` ranks many queries at once and reports no timings, because a share of a
  batch's time is not a latency.
- Every stage's output is checked for length, duplicates, order and finite scores
  (`retrieve/checks.py`). A duplicate hit would raise nDCG without any error.
- A manifest records the code as it was when the run **started**, and rejects a config hash,
  corpus or split that contradict each other.
- Config uses a `retrievers` map instead of fixed `bm25` and `dense` keys, so a run can compare
  two dense models without a code change.

## D-006: No FAISS in the benchmark stack
Exact search is a matrix product, done in NumPy or PyTorch over shards that fit in memory.
**Why:** on this Mac, PyTorch and FAISS in one process crash or deadlock depending on import
order (`results/recon/openmp_matrix.json`), and Pyserini's guide warns the usual override can
"silently produce incorrect results".
**Cost:** we write about a page of top-k merging and must test it. FAISS returns in Phase 7 for
the product's approximate index, in its own environment.

## D-007: Embedders for the full corpus
Arctic-Embed-L v2.0 and BGE-M3 both have published STELLA scores, so each is a reproduction
check. The smaller third candidate is **Arctic-Embed-M v1.5**, not M v2.0: the corpus is English,
and M v2.0 needs `trust_remote_code`, which runs Python downloaded with the model.

## D-008: Commit the LLM outputs used in benchmark runs
Rewrites and rerank orders are committed. **Why:** current Claude models have no temperature
setting, so a rerun gives different text. Committed outputs let anyone rebuild the table without
an API key. **Cost:** repo size.

## D-009: At most two LLM judges
**Why:** each needs 100 to 200 of Sai's labels. Two judges with honest intervals beat five with
too few labels. **Cost:** rarer failure modes are counted by hand only.

## D-010: The BM25 gate was missed upward, and the gap is explained
Our untuned baseline scores far above the published one (`docs/RESULTS.md`). Another
searcher and scorer confirm our number, and the reviewer's own BM25 comes close. Also, `rank_bm25` with text split on spaces reproduces all ten published
cells closely. **We keep the standard analyzer as rung 0:** weakening it to match the paper would
make every later improvement look bigger than it is. **Cost:** a much harder baseline to beat.
Reproducing Arctic-L in Phase 2 is a second check that our setup matches the paper's.

## D-011: Pyserini's indexer and analyzer, but not its searcher
Its searcher rounds scores and lowers tied ones, so a score can depend on a passage's neighbours.
We read Lucene's raw scores and break ties by passage ID, which gives the same list however the
index was built. Importing its search or index packages also downloads a file from GitHub, so we
call the Java classes directly. **Cost:** about 60 lines, checked against Anserini's own ranking.

## D-012: Our own metrics, checked against trec_eval
Three short functions score the list in the order a user would see. trec_eval sorts by score again
and breaks ties its own way. A test compares both on random rankings with `pytrec-eval-terrier`, a
maintained build of the `pytrec_eval` named in the blueprint. It is a development dependency only.

## D-013: Two reports appear twice in STELLA; each counts as one document (split v2)
The Phase 1 review found two reports under two IDs each, with one copy in dev and the other in test.
Each pair shares every long passage, and the next closest pair shares under a tenth
(`results/recon/document_copies.json`). The loader now gives both copies the same `source_doc_id`, which
the split and the statistics use. **Split v2 replaces v1**, before anything was tuned on either.

## D-014: An index records what built it
A run's own commit says nothing about an index built earlier. The reviewer put the queries inside the
passages, scored 1.0, and the run still counted as reportable. `IndexMeta` now holds the commit that built
the index and a SHA-256 of its text. Only STELLA's exact text can be called full STELLA, and the
index details are copied into every manifest. **Limit:** someone editing the metadata by hand can still
lie; this guards against mistakes.

## D-015: Phase 2 tuning rules and test comparisons fixed in advance
They are in `EVAL.md`, committed before any full-corpus dense score existed. **Why:** three embedders, two fusion
methods and eleven weights give 66 chances to look good by luck. Choosing on dev and testing five
planned comparisons with a correction keeps the final claim honest. **Cost:** if something
interesting turns up outside the plan, we can only report it as an observation.

## D-016: Passage vectors are stored in half precision and searched exactly
Half precision halves the disk space, and Phase 0 found the vectors equivalent. Search compares
every passage in single precision, then scores the shortlist again in double precision, so one query
gives the same list alone or in a batch.
**Limit:** half precision leaves stored lengths off by up to about 0.00025, even though vectors are
normalized before saving. That can swap passages with nearly equal scores. The Phase 2 review measured the
effect on the scores as negligible, so we did not change the search after seeing test results.

## D-017: Embedding runs from its own worktree and can be resumed
It takes about 30 hours. Vectors are saved every 20,000 passages. A build resumes only if the commit,
model, library versions and corpus are unchanged, so one index can't mix two setups.

## D-018: Both BM25 and the hybrid go into Phase 3
Dev chose the hybrid, and test showed no reliable gain over BM25. Dropping the hybrid because of the test
result would be tuning on test, and calling it better would be false. So Phase 3 tries rewriting and
reranking on both, and dev decides. If the hybrid still adds nothing reliable, the simpler BM25 wins.

## D-019: Dev runs can appear in tables but never back a claim
`is_traceable` means committed code, clean indexes and the full corpus. `is_reportable` also requires the
test or full split.

## D-020: Every setting that affects a result must be in the config
The RRF constant was a default in the code, so changing it would have changed results without changing the
config hash. It is now required in the config. The RRF runs were repeated with it written out.

## D-021: Local cross-encoders for reranking, chosen by a rule written first
Three Apache-2.0 models of different sizes, with pinned revisions, tried on dev only. Among settings within
0.005 of the best, the fastest wins. The rule, five test comparisons and how the default is picked were in
`EVAL.md` before any score existed. **Cost:** the final score mixes two rescaled scores, so its size means
nothing outside one query.

## D-022: The default system is BM25 plus the medium cross-encoder
Dev chose it by the rule (`docs/RESULTS.md`). The hybrid with the same reranker was not reliably better, so
the simpler system wins, as D-018 said. **Cost:** if students' questions share few words with the documents,
BM25 may miss passages that dense search would find. The CAT-45 questions will test that, so the hybrid
stays available as a config.

## D-023: Passage text lives in its own SQLite file
Reranking needs the text of 50 to 100 passages per query. SQLite comes with Python and finds them by ID
without loading the corpus. The file records its commit and text fingerprint like every other index (D-014).

## D-024: Dense search reads whole vector files instead of mapping them
Memory-mapped files were read in small pieces, and a query spent most of its time waiting for the disk.
Reading each file whole was several times faster in a quick check, whose timings we did not save. Rerunning
the hybrid on dev gave a byte-identical file.

## D-025: Paid LLM calls need a cap, and the cap is $0
Sai set $0 for now, so query rewriting and LLM reranking are not done. The client reserves the most a call
could cost before sending it, keeps a ledger between runs, and refuses models without a known price. A
timeout or server error counts as billed, because the docs don't say that it isn't.
**Limits:** the prices are a copy that can go out of date, and a second clone of the repo would start its own
empty ledger. Set a spending limit in the Claude Console too, as a backstop.
`anthropic` is an optional extra, approved by Sai. The client has been tested only against fakes.

## D-026: What the app searches
Sai chose two NTRS subjects for CAT-45: launch vehicles and operations, and propulsion and power. We take
public records from 2000 on, plus the eight standards from the recon. **LLIS stays out for now**, Sai's choice,
because no reuse terms were found. So the LLIS test set and its scores are not done.

## D-027: pypdfium2 reads the PDFs
Sai approved it instead of PyMuPDF, whose AGPL license would reach our own code once the app is deployed.
Docling finds layout better but runs heavy models. **Cost:** we find headings ourselves
(`data/sections.py`), and scanned pages without a text layer are not read.

## D-028: How much of each document we use
The recon rule decides from NASA's record: full text, abstract only, or nothing. Three things are stricter.
- `sensitiveInformation` is a position in the API's own list of values: 2 means NONE. Only that allows full text.
- A paper that prints a copyright notice gives only its abstract, whatever its record says. The exception is a
  statement next to the notice that it is a US government work or not subject to copyright.
- **"No copyright is asserted" does not count as that statement.** AIAA prints it on many papers, then reserves all
  other rights for the copyright owner. **Sai may loosen this**, which would add the full text of those papers.
- A paper that prints a limit on its release gives only its abstract: export control, SBIR rights, "distribution
  authorized to U.S. Government agencies", or "not to be cited or reproduced without permission of the author".
- A standard's PDF must carry the public release statement. NASA-STD-8739.1 and 8739.4 don't, although their pages
  say they are public, so only their published scope is indexed.

Slides, posters and videos give only their abstracts. Release forms bound into a report are skipped, and email
addresses and phone numbers in reports are masked. **Cost:** some usable text is left out.

## D-029: Passages, and what they cite
Passages end at sentence boundaries, up to 120 words, because our ranking was measured on short passages. Standards are
cited by clause and page, reports by page. The page is counted from the start of the PDF, which is where the link
opens, and is labeled "PDF p." because the printed number often differs. Clause numbers must count up through the document, or a list item
could pass for a clause. Checklists that repeat every requirement are skipped.
**Limit:** nobody has labeled questions for this collection, so none of this was tuned or measured on it.

## D-030: The app runs the benchmark's default system unchanged
`configs/product.yaml` differs from `rerank_bm25.yaml` only in its corpus, and a test checks that. STELLA's
scores describe STELLA. How well the app answers students is unknown until CAT-45's questions are used.

## D-031: One search at a time
One thread owns the search engine, because SQLite connections belong to a thread and two searches on one GPU
slow each other down. Others wait in a short queue, and past 20 they are told to try again. Rate limits come
with deployment.

## D-032: Answers are built and tested, but none is written yet
Sai kept the budget at $0 and chose to test with stand-in questions now, and to use CAT-45's real questions later. So no
model has written an answer. There is no grounding rate, nothing to label and no failure taxonomy.
The stand-ins were written by an AI and marked that way. They test the software and say nothing about students.

## D-033: One model writes and a different one checks
`claude-sonnet-5-6` writes and `claude-haiku-5-5` checks, one sentence at a time. A model that checks its own work
shares its own mistakes, so the config refuses to use one model for both. **Sai hasn't confirmed the writer yet.**
The checker sees only the passages a sentence cites, so it can't excuse a wrong citation because another passage
happens to say the same thing.
**Limit:** both come from one company and may share blind spots. Phase 6 compares the checker with Sai's labels.

## D-034: Citations are numbers that our code turns into passages
The writer names its sources by number, and the code maps them to passages and drops numbers that don't exist. The
API has its own citation feature, but it can't be combined with a fixed reply format, which we need to handle each
sentence on its own. A sentence without a real source counts as unsupported, and no model is asked about it.
Unsupported sentences are shown with a warning instead of removed, so that readers see the mistake. `unsupported: drop`
in the config hides them from readers. The trace keeps them either way, or every answer would look fully supported.
An answer has at most 6 sentences, enforced in code, because each one is another paid check.

## D-035: Six outcomes, and errors are not refusals
A question ends as answered, no close source, not covered by the sources, declined by the model, over budget, or
failed. Only the second, third and fourth are decisions not to answer. Mixing in errors would make the abstention numbers wrong.

## D-036: Answers are written only when someone asks
Search is free and an answer isn't, so the website has a button instead of answering every search. The button is hidden
when the server has no budget. The answer appears when it is written, and its verdicts follow. It isn't streamed word
by word, because a sentence can't be shown with its sources until the reply is complete.

## D-037: Every question leaves a trace on this computer
Traces hold the question, what was found, the timings, the answer, the verdicts and the cost. They are in SQLite, in the data folder that git
ignores. They also name the commit that ran. We don't record who asked. The labeling page hides the checker's verdicts, because
Sai's labels are what we will judge the checker by.
**Not built:** feedback buttons, `/stats` and rate limits. They belong with the pilot in Phase 7.

## D-038: Below a reader score of 1.9, we say that we found no source
The rule was committed before any score was seen (`EVAL.md`), and a test keeps the config equal to the measured value
(`docs/RESULTS.md`). It limits wrong refusals and promises nothing about questions that NASA doesn't cover. Ordinary
search shows its closest passages as before and doesn't use the threshold, because many off-topic questions scored
just under it.

## D-039: The LLM cap is $10, and Haiku does the search steps
Sai set $10 for all LLM work together and chose `claude-haiku-5-5` for query rewriting and LLM reranking. This replaces the $0
in D-025. Sonnet 5.6 writes answers and Haiku checks them, as in D-033. Paid runs on the 700 test questions need Sai's yes first.

## D-040: Benchmark replies are saved in the repo by request
D-008 says to commit the replies that a benchmark run used. Each is stored under the fingerprint of its exact request, with the
reply and its cost but not the prompt. A rerun finds them there, so it needs no sign-in and costs nothing, and a changed
prompt can't silently reuse an old reply. The manifest records what the replies cost when they were made.

## D-041: The best benchmark system rewrites questions, and the app doesn't yet
On dev, the rule in `EVAL.md` moved from `rerank_bm25` to `rewrite_rerank`. The gain is small (`docs/RESULTS.md`). `listwise_rerank`
lost. The app keeps `rerank_bm25`, because rewriting would send every search to an outside service, cost money and add a delay we
haven't measured. **Sai decides that after the test comparisons** (D-043).

## D-042: One reply per request, and conflicts stop the run
Within a run, a request is sent once and its reply is used every time, even if it was cut off. If two saved files hold different
replies to one request, loading them fails, so a replay can't quietly use another run's reply. So `rewrite_bm25` and
`rewrite_rerank`, which share their rewrites, must run one after the other. A run in which most replies are unusable isn't
saved, because it would look like a result for the LLM.

## D-043: One paid run of each LLM system on test
Sai agreed on 2026-12-30 to run the LLM steps on the 700 test questions, at about $3. Each system ran once, because a second try
could pick the luckier replies. A test checks that. `rewrite_rerank` stays the best benchmark system, since the rule uses dev only,
but test didn't confirm its gain over `rerank_bm25`. **So we suggest leaving rewriting out of the app. Sai has not decided yet.**

## D-044: The 60 student-style questions are stand-ins, not CAT-45's
Sai supplied 60 "CAT-45 type" questions on 2026-12-30. Claude had written them in a side chat, so they are saved as
`standin_questions_v2.jsonl` with `written_by: ai`, and their results are reported as stand-ins. Sai's labels on the answers are still
human labels, and can be used to find failures and to check the judge. **Limit:** nothing here says how the app serves real students.

## D-045: Where the first 100 labels came from
Sai provided `labels/human/answers-2026-12-30.jsonl` and, when asked, said that they wrote every verdict and note. We asked because 90
of the 99 gaps between saved labels are under 3 seconds, which is too short to type the notes on the page. How they were entered isn't
recorded. The file is kept unchanged, and a test checks that. **Suggested, not decided:** before Phase 6 uses these labels as the
answer key, Sai labels about 20 results again without seeing the first labels, and we report how often the two agree.

## D-046: How Phase 6 counts refusals and uses the labels
Sai started Phase 6 on 2026-12-30 with two choices. Refusing an off-topic question isn't a failure, and Sai labels about 20 results a
second time without seeing the first round. Sai's first labels are not edited: the 27 off-topic refusals are only counted apart. There is
one judge, not two, because the top failure is a missing answer, which code can count. **Limit:** 44 labeled answers are far below the
100 to 200 per judge that the spec asks for, so intervals will be wide.

## D-047: A second search, not a lower cut-off
On-topic questions were often refused because students and NASA use different words. So a question without an answer is reworded by
Haiku 5.5 and searched once more, with the same cut-off and the same check by the writer. **Why not lower the cut-off:** off-topic
questions score in the same range as the refused ones, so more of those would get through too. **Why only after a refusal:** answers that
exist don't change, and those questions cost and wait no more. **Cost:** one more search, one or two more model calls for refused questions,
and more chances to answer something off-topic. That last one is measured. It is off in the app until Sai has seen the result.

## D-048: The judge uses its first prompt, and waits for a real test
Three prompts were tried, the most the plan allowed. The rule fixed beforehand picks the first one. The third is so close that 44 labels
can't tell them apart, but choosing it for looking more balanced would mean changing the rule after seeing the scores. **The test set is
too small so far:** only nine answers are both written and unlabeled. STELLA questions can't fill it, because almost none of them have a
source in our collection. CAT-45's questions can, and they are the ones that count. **Cost:** until then the judge is only a hint about
which answers to read first.

## D-049: Tests fail if under 85% of answer sentences are supported
Sai chose 85% on 2026-12-30, knowing the shares at the time (`docs/RESULTS.md`). It is a little below both, so it catches a real drop and not
a small change. It covers each file in `configs/answers/`, on the latest saved answers to all stand-in questions together. Any other
questions answered with the same settings were checked apart until D-054. A sentence whose check failed counts as not
supported, and a batch with missing or unfinished questions fails.
**The answers must come from the current settings and prompts, search included.** So changing one means answering the questions again, which costs
money and needs Sai's yes. **If it fails,** we look for the cause, and only Sai can lower the floor. **Limits:** CI asks no model, so it can't
notice a model that changes behind the same name, or a new version of the document collection. The verdicts are the checking model's, which hasn't been compared with human labels, and
supported doesn't mean useful.

## D-050: Where the second round of labels came from
Sai provided `labels/human/again-2026-12-31.jsonl` and, when asked, said that they made every verdict and note, without looking at the first
round. We asked because all 29 were saved within four minutes, 5 to 10 seconds apart, which is too fast to type notes that long there.
**Correction:** our question, and the first version of this entry, also said that the labels weren't saved in the page's order. That was wrong.
They were saved in exactly that order. We had compared the times with the order of lines in the file, which means nothing.
**Still unexplained:** three notes say that a source lacks something, or is cut off, where the page shows it in full. All of that text is in the
second half of its passage, so the sources may have been read in a shortened form. How the labels were made isn't recorded.
**What we do:** the file is kept unchanged, and a test checks that. The first round stays the answer key. The agreement and the pass rates are
reported as Sai's, with this note. **Limit:** a verdict that depends on what a source says may be wrong.

## D-051: 30 questions from CAT-45 members
Sai supplied 30 questions on 2026-12-31. Asked who wrote them, Sai chose the answer "CAT-45 members", which said that members wrote them in
their own words, without seeing PreFlight's answers. We asked because the last set turned out to be written by an AI (D-044). They are saved word for word as `cat45_questions_v1.txt`, and a test checks
that. They count as real questions. Sai agreed to answer them with the second search too, for a likely $0.78, and to publish them with their
results. **Limit:** the plan asked for about 50, with 10 to 15 that our collection shouldn't cover. These are 30, and nobody marked those.

## D-052: Where the labels for CAT-45's questions came from
Sai provided `labels/human/cat45-2027-01-02.jsonl`, one verdict and note for each of the 30 results. Asked how it was made, Sai chose
the answer "I wrote it all elsewhere", which said that they decided every verdict, wrote the notes themselves and pasted them in. We asked because all 30 were saved
within five minutes, most about 7 seconds apart, which is too fast to type notes that long there. **Still unexplained:** the note on the
epoxy question says that source [4] is cut off after "DMA", but the page shows it in full. Three notes in the second round had the same kind of mismatch (D-050). We compared eight other notes with the sources they
mention and found no mismatch. The file is kept unchanged, and a test checks that. The numbers are reported as Sai's judgment, with this
note. This entry was written before the judge saw any of these answers.

## D-053: The judge failed its test, so it isn't used
On answers that no prompt was built on, the chosen judge failed nearly everything, also most answers that Sai passed (`docs/RESULTS.md`). So it
isn't used in the app, for a claim, or to sort which answers to read first. **Why not fix the prompt now:** the test answers have been seen, so
they can't test another prompt. A new one would be built on all the labels so far and need new questions for its test. **Until then** Sai's
own labels are the only measure of whether an answer helps.

## D-054: The support floor covers the stand-ins only
CAT-45's answers came out under the 85% floor, with one search and with two. On 2027-01-02 Sai chose that the floor blocks on the
stand-in questions only. **Why:** the number was set from the stand-ins' scores, to notice when a change makes the answers worse, and the same
questions are needed each time for that. **This loosens a check after it failed,** so we say it openly: the scores on CAT-45's questions stay
in `docs/RESULTS.md`, and `docs/WHAT_DIDNT_WORK.md` says that they are under the floor. The 85% didn't change. Runs on other questions must still
be finished and come from committed code. **An exception to our own rule:** the floor's test failed on these results, and we reversed one of
its assertions, which also undid part of a fix from the Phase 6 review (finding 3). `CLAUDE.md` forbids weakening a test to make it pass. It
was allowed here only because Sai decided what the floor is for. **Cost:** tests no longer notice if support on real questions drops.

## D-055: Phases 5 and 6 are approved with 30 real questions
Sai approved both phases on 2027-01-02. The plan asked for about 50 questions from CAT-45. We stop at 30, because they already show that most
real questions don't get a useful answer, and new ones are worth more as a fair test of the next fix. **Approved as done, not as good:** the
judge isn't used, and when Sai approved, no independent reviewer had checked the work on CAT-45's questions. One has since
(`docs/REVIEWS/after-phase-6.md`).

## D-056: The search server goes on Modal, the website on Vercel
Sai chose this on 2027-01-02. On Sai's Mac, reading 100 passages takes the graphics chip about a second and the
processor 4 to 9. Modal's chip isn't measured yet. Modal rents one by the second and stops when nobody uses the site, so the free monthly credit should cover a pilot. Hosts with a fixed price cost $9 to $66 a month.
**Cost control:** at most one server runs, it stops after 5 idle minutes, and Modal's own spending limit is set by Sai. **Written answers stay
off:** the server gets no budget and no access to a language model. **Only our website can reach the server,** with a key that Modal checks.
**Cost of this choice:** the first search after a break waits while the server starts. The plan asked for a Docker file. Modal builds the same
kind of image from `deploy/modal_app.py`, so there isn't a second recipe to keep in step. This adds one tool, `modal`, in its own group.

## D-057: The pilot saves questions, with a notice
Sai chose to save questions, what they found and feedback, without names or network addresses, and to tell people next to the search box. Nothing
is published unless Sai approves it. The About page says that a question or comment may later be quoted without a name, because people can't be
asked afterwards. **The question now stands after the # in the address.** Browsers don't send that part, so questions stay out of web logs that
also hold network addresses. **Each start of the server writes a file of its own,** because two servers could lose each other's rows in a shared
file on a network disk. `/stats` shows counts only.

## D-058: Limits for each network address
60 searches a minute and 600 an hour. Each item in a design review counts as one. A whole team in one room can share an address, so the limits are
for a room. We picked them by judgment and haven't measured them. Every kind of request counts. Addresses are kept in memory for about an hour and never saved.
**Limits of this:** a restarted server has forgotten them. And someone who sends one request every few minutes can keep the server awake, which
would use up the free credit in about two days. Modal's spending limit then stops the search, so this can cost the month's searches but not more
money. To avoid doing it by accident, the site wakes the server only for a click in the search box or a question, not when a page is opened.

## D-059: The hosted search uses another chip, and examples are saved
`configs/product_cuda.yaml` differs from `product.yaml` only in the device, and a test checks it. Another chip can round scores differently, so we
compare its rankings with the Mac's before the site goes public. The three example questions show saved results, which
`scripts/render_examples.py` makes with the real search. They work while the server is asleep and aren't counted as searches. **Left out:** the
plan asks how much an approximate vector index would lose. The app has no vector index (D-030), so there is nothing to lose.
