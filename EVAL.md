# Evaluation protocol

The metrics, statistics and reporting rules were fixed before the first run. The exact split sizes,
commands and some limitations were added afterwards. Results are in `docs/RESULTS.md`.

## Splits
STELLA ships only a test set, so we split it. Queries are grouped by **source document**
(two reports that STELLA holds twice count once each, D-013),
stratified by intent, with a fixed seed: 300 dev and 700 test queries, 30% of every intent in dev.
The file is `data/splits/stella_split_v2.json`, and its hash is in the manifest of every dev, test or tuned run. Every tuning choice uses dev only.

- **Test:** the primary comparison between our own configurations.
- **All 1,000 queries:** for comparison with the paper. Results tables must print
  `RunManifest.caveat`, which marks tuned configurations as tuned on part of these queries.

## Metrics
- **Primary:** nDCG@10. **Secondary:** Recall@100, MRR@10. Each overall, by TCQ/TAQ, and by intent.
- 95% bootstrap intervals and paired permutation tests, both resampling source documents.
- Per-stage p50 and p95 latency, index size, and LLM cost per 1,000 queries.

## Phase 2 plan, written before any full-corpus dense score existed
The rules below have not changed since. Two notes were added after the review. A quick setup check on dev
queries and a few thousand passages (`scripts/diagnose/embedding_check.py`) ran before the plan was
written. Tuning started alongside the BGE-M3 setup check instead of after it; the check passed.

**Setup checks,** on all 1,000 queries: Arctic-L within 0.02 of its published nDCG@10 (0.672) and BGE-M3
within 0.02 of its own (0.628). If one misses, explain it before using that model.

**Tuning,** on dev only (`scripts/tune_fusion.py`). For each of the three embedders and both fusion methods,
try a dense weight of 0.0 to 1.0 in steps of 0.1. Each retriever returns 1,000 passages, and the RRF constant
stays at its usual 60. Highest dev nDCG@10 wins; ties go to the weight nearest one half. The best
of the six is "the hybrid". Weight 0 means fusion doesn't help, and that would be the result.

**Test comparisons,** nDCG@10 on the 700 test queries, five in total with Holm's correction:
1. to 3. each embedder alone against BM25
4. **the hybrid against BM25** (the main question)
5. the hybrid against the other fusion method, tuned the same way with the same embedder

We say one system is better only if the corrected p-value is below 0.05. Results by query type, other
metrics and an even-weight RRF hybrid are shown for context, without claims.

## Phase 3 plan, written before any reranker score existed
Sai set the LLM budget to $0 for now, so this part covers only what runs locally. Query rewriting and LLM
reranking wait for a budget and get their own plan. Before writing this we timed the three models on 100
passages without looking at relevance.

**Starting points:** BM25, and the Phase 2 hybrid (D-018).

**Tuning,** on dev only (`scripts/tune_rerank.py`). For each starting point, try three cross-encoders (small,
medium, large), reading the top 50 or top 100, with the cross-encoder's share of the final score from 0.1 to
1.0 in steps of 0.1. Among settings within 0.005 of the best dev nDCG@10, take the fastest: smaller model
first, then fewer passages, then the higher score, then the smaller share. This gives three systems:
- `rerank_bm25` and `rerank_hybrid`: the choice for each starting point
- `rerank_alone`: the choice among settings where the cross-encoder's share is 1.0, from either start

**Test comparisons,** nDCG@10 on the 700 test queries, with Holm's correction. If tuning makes two of them the
same pair, that pair is counted once.
1. reranked BM25 against BM25
2. reranked hybrid against the hybrid
3. **reranked hybrid against BM25** (everything against nothing)
4. reranked hybrid against reranked BM25 (is dense search worth it once there is a reranker?)
5. the cross-encoder's own order against BM25

**The default system** is chosen on dev, not on test. Start with BM25 and go through reranked BM25, the
hybrid and the reranked hybrid in that order. Move to the next one only if it beats the current choice on
dev with p below 0.05. Test results are reported whatever they say, and don't change the choice.

**Latency** (`scripts/measure_latency.py`): 100 dev queries, one at a time, on Sai's Mac with nothing else of
ours running. p50 and p95 for each stage. LLM cost per 1,000 queries comes from the run manifests.

## Phase 3 plan for the LLM steps, written before any of their scores existed
Sai set a cap of $10 for all LLM work and chose Claude Haiku 5.5 for these two steps. The test scores of the systems
without an LLM were already known when this was written. No model had been called.

**Fixed, not tuned:** one prompt for each method, written before any reply was seen, at low effort. If a reply can't be used
(declined, cut off or malformed), the step changes nothing for that query, and we report how often that happened.

**Query rewriting,** on dev only (`scripts/tune_rewrite.py`). Two methods, one rewrite per query:
- `terms`: the question in the words a NASA report would use
- `hyde`: a short made-up passage that could answer it, used only as a search query

BM25 searches with the original and with the rewrite, and the two lists are merged by normalized average. The rewrite's
share goes from 0.1 to 1.0 in steps of 0.1. Among settings within 0.005 of the best dev nDCG@10, take the smallest share,
then the higher score. The choice gives two systems:
- `rewrite_bm25`: rewriting, then BM25
- `rewrite_rerank`: the same, followed by the cross-encoder with the settings already in `rerank_bm25`. Its share isn't
  tuned again, so a better one may exist.

**LLM reranking.** Haiku reads 20 passages at a time and puts them in order. Nothing to tune:
- `listwise_bm25`: BM25's top 100, in windows of 20 that move up 10 at a time, so 9 calls per query. Can an LLM replace the
  local cross-encoder?
- `listwise_rerank`: only the top 20 of `rerank_bm25`, so 1 call per query. Does an LLM add anything after it?

**The default system** continues the rule above, on dev. Start with `rerank_bm25` and go through `rewrite_rerank` and
`listwise_rerank` in that order. Move only if the next one beats the current choice with p below 0.05. This names the
best benchmark system. It doesn't change the app: an LLM step would cost money and send every search to an outside
service, so that is Sai's decision.

**Test comparisons,** nDCG@10 on the 700 test queries, four in total with Holm's correction, run only once Sai agrees to the
cost:
1. `rewrite_bm25` against BM25. We also show TAQ queries, because closing that gap is the reason to rewrite.
2. `rewrite_rerank` against `rerank_bm25`
3. `listwise_bm25` against `rerank_bm25`
4. `listwise_rerank` against `rerank_bm25`

**Known in advance.** STELLA's reports are public, so Haiku may have seen some of them in training. That could flatter both
steps, and we can't measure it.

## Written answers (Phase 5)
**When to say "no source found".** Confidence is the reader model's highest raw score among the 8 passages the answer
would be written from. Below a threshold, no answer is written.

The threshold comes from STELLA's dev questions, by a rule fixed on 2026-12-29, before any of these scores were seen:
1. Keep the dev questions whose right passage is among the top 8. Those are questions that we could answer.
2. The threshold is the 5th percentile of their confidence, rounded down to one decimal. So at most about 5% of
   answerable questions are refused.
3. Report the share refused on test, once.
4. Then report the share refused among the stand-in questions, for both kinds. These don't move the threshold.

**Limits, known in advance.** The rule only controls wrong refusals. STELLA has no unanswerable questions, so nothing in
it controls how many of those get through. The writer can also decline, as a second check.

**Questions.**
- `data/evalsets/standin_questions_v1.jsonl`: 40 questions written by an AI, 24 on the collection's subjects and 16
  that it should not cover. They are for testing the software. `expected` is the author's intention, not a label.
- `data/evalsets/standin_questions_v2.jsonl`: 60 more questions written by an AI in the style of a student, 47 and 13. They
  are stand-ins too, so they don't count as CAT-45's.
- STELLA dev questions, sampled by a fixed seed.
- `data/evalsets/cat45_questions_v1.txt`: 30 questions written by CAT-45 members before they saw any PreFlight answer, as Sai
  told us (D-051). Only these say how the app serves students. Nobody marked which ones we should cover.

**Grounding** is the share of answer sentences that the checking model says their cited passages support, and the
share of answers where every sentence is supported. The checking model has not been compared with human labels.
Phase 6 didn't do that either, because its judge looks at usefulness. So the number is always shown with that warning.

## Failure types
Sai marked 100 results pass or fail and wrote a note on each. An AI then grouped the 69 failures, and Sai approved the
types on 2026-12-30. Each failure has one type. The counts are in
`docs/RESULTS.md`, and the grouping is in `labels/prelabels/failure_types_v1.json`.
- **No answer, on a subject we meant to cover.** Search found no close source, or the writer said the passages don't answer.
- **No answer, on a subject we didn't mean to cover.** The same, for questions like shop hours or cooking. Sai failed these too. Refusing
  them is what we built the app to do, so from Phase 6 on they don't count as failures (D-046). The labels stay as they are.
- **Leaves out a step or explanation the reader needs.** For example, a formula without saying what its symbols mean.
- **Tells what one project did, not what to do.** True, but no help with a different rocket.
- **Answers something next to the question.** For example, how to clean oxygen parts when asked which materials are unsafe.

"Meant to cover" is the guess of the AI that wrote the questions.

## Phase 6 plan, written before any judge had run or any fix was tried
**Known when this was written:** all 100 of Sai's labels, the failure counts and the 100 answers. So these 100 results are for building
(dev), and no number on them counts as a test.

**Is the answer key steady?** Sai labels 20 of the 100 results again without seeing the first labels: 14 written answers and 6 refusals on
subjects we meant to cover, picked by a fixed rule. We report how often the two rounds agree, and Cohen's kappa.

**One judge: does a written answer help the person who asked?** It says pass or fail for a question and its answer. It doesn't check
sources, because the citation checker does that. It doesn't see refusals, because code can count those.
- Haiku 5.5, no examples from Sai's labels in the prompt. At most three versions of the prompt, all scored on the 44 labeled answers.
  Take the one with the highest mean of TPR and TNR; if tied, the earliest.
- TPR is the share of Sai's fails that the judge also fails. TNR is the share of Sai's passes that it also passes.
- **Test:** answers that nobody had labeled when the prompt was fixed. Reported once, with intervals. Until then the judge isn't used
  for any claim.

**The failure to fix: no answer on a subject we meant to cover.** First we look for the cause without any paid call: is there a good
source in the collection that search misses, or is there none? Then we change one thing.
- **Before and after:** the share of these questions that get an answer, and the share that get an answer that Sai passes.
- **Must not get worse:** off-topic questions that get an answer, and the share of sentences called supported. We report both.
- The same stand-in questions are used before and after, and the fix is built on them, so the gain will look better than it is. CAT-45's
  questions are the fair test, once they exist.

**The fix, fixed before any reply was seen.** When a question gets no answer, Haiku 5.5 rewords it in NASA's terms, with the "terms" prompt
that Phase 3 already used, and we search once more with those words. The cut-off (1.9) and the writer's own check stay the same, and the
writer sees the question as it was asked. Questions that already got an answer are left alone. We didn't lower the cut-off instead,
because off-topic questions score about as high as the refused ones. Settings: `configs/answers/second_try.yaml`.
- Both runs use all 100 stand-in questions. First tries come from the saved replies, so only second tries can differ.
- Sai labels the new answers on the same page as the 20 repeats, and the page doesn't say which are which. The same labels are the judge's test set, so the judge's
  prompt has to be fixed first. There may be only a few, and then the intervals will be wide.

**A check in CI** fails if the share of supported sentences in the committed answers falls below a floor that Sai agrees to.
Sai set it at 85% on 2026-12-30, after seeing the shares it would apply to (D-049).

**What happened, 2026-12-30.** All three judge prompts were scored, and the rule picked the first (D-048). The second search ran once on
all 100 questions. Results are in `docs/RESULTS.md`. No setting of the second search was changed after its replies were seen.

**What changed from the plan, 2026-12-31.** Sai labeled the nine new answers, but the judge's test hasn't run. Sai failed only two of them,
and two can't say how many fails a judge catches. So the nine wait, and count together with the answers to CAT-45's questions, in one run.
The judge hasn't seen them. `scripts/run_judge.py` takes only the chosen prompt and leaves out every answer that the prompts were built on.

## Plan for CAT-45's questions, written before any of them was answered
**Known when this was written:** the 30 questions, and that search scores 10 of them below the cut-off. No model had seen them.
- All 30 are answered twice with settings that already exist: one search (`answer_v1`), then with the second search (`second_try_v1`).
  Nothing is tuned on them, and no question is dropped or reworded.
- **We report,** for both: how many get an answer, the share of sentences called supported, and how many results Sai passes, with 95%
  intervals. Sai labels the final result of all 30, refusals too. We also count passes among the written answers alone.
- A refusal passes only if Sai passes it. Unlike the stand-ins, nobody said which questions we should cover, so we can't count right refusals ourselves.
- **Then the judge's test:** the chosen prompt, once, on the written answers among these 30 and the nine from the second round. Sai
  labels first, without seeing what the judge or the citation checker said.
- **Known limit:** 30 questions give wide intervals, and if few answers fail, the test says little about how many fails the judge catches.

**The floor, 2027-01-02.** It covers the stand-ins only. CAT-45's answers are under it, and are reported instead (D-054).

**What happened, 2027-01-02.** Both runs, Sai's labels and the judge's one test are done. Results are in `docs/RESULTS.md`. The judge
failed its test (D-053). **One part didn't go as planned:** Sai labeled outside the page, which is what hides the checking model's verdicts. The
traces file next to the page does contain them, and we don't know whether Sai saw them. These 30 questions and the judge's 27 test answers have now been seen, so they can't test a later change.

## What counts as a reportable number
`RunManifest.is_reportable` must be true: full corpus, the test or full split, an index of STELLA's exact
text built from committed code, and code that did not change between the start and end of the run.
The 200k-distractor development corpus is for iteration only.

## Running it
```bash
uv run --extra bench python -m scripts.build_bm25 --corpus stella
uv run --extra bench python -m scripts.run_eval --config configs/bm25_default.yaml --split full --tuned-on none
uv run --extra bench python -m scripts.build_dense --model arctic-embed-l-v2.0 --corpus stella  # hours
uv run --extra bench python -m scripts.tune_fusion
uv run --extra bench python -m scripts.run_eval --config configs/hybrid_normalized_avg.yaml --split test --tuned-on dev
uv run --extra bench python -m scripts.build_passages --corpus stella
uv run --extra bench python -m scripts.tune_rerank  # about 35 minutes
uv run --extra bench python -m scripts.run_eval --config configs/rerank_hybrid.yaml --split test --tuned-on dev
# Uses the saved replies, so it costs nothing. If any are missing, it prints a price and stops.
uv run --extra bench python -m scripts.run_eval --config configs/listwise_bm25.yaml --split test --tuned-on none
uv run --extra bench python -m scripts.measure_latency --config configs/rerank_hybrid.yaml
uv run python -m scripts.render_results
```

## Known limitations
- The split balances intent, not subject. Life and social sciences appear only in test.
- One document supplies 28 of the 700 test queries. The intervals allow for this.
- STELLA's queries were written by an LLM that saw the passage, so they share its words. That favors
  keyword search.
- Queries are LLM-written, so they may not match how students ask. CAT-45 questions are reported
  separately and never mixed in.
- Latency comes from `Pipeline.run`, one query at a time. `run_batch` reports no timings.
- One relevant passage per query. Unlabeled passages that also answer it count as misses.
