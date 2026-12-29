# Phase 0 recon

Checked 24 December 2026. Tables between `generated` markers come from `results/`
(`uv run python -m scripts.recon.render`), and a test fails if they drift.
"Unresolved" means exactly that; nothing here is a guess.

## Needs Sai's decision

1. **LLIS:** I found no reuse terms for the site. Go, ask NASA first, or drop it? ([details](#4-llis))
2. **Heavy compute:** where to embed the full corpus ([timings](#7-compute)).
3. **LLM budget cap** through Phase 3. Nothing before Phase 3 costs money.

## 1. STELLA corpus

Source: [`telepix/STELLA`](https://huggingface.co/datasets/telepix/STELLA), revision
`e6d07c0aa574d503651810fc107e0df65f26d516`, CC-BY-4.0.

<!-- generated:corpus -->
| Fact | Value |
|---|---|
| Passages | 2,405,044 |
| Fields | `_id`, `title`, `text` |
| Passages with a title | 0 |
| Source documents | 24,851 |
| Highest document number | 26,477 |
| Mean length | 61.2 words |
| Passages whose text repeats, ignoring case and spacing | 75,321 (3.1%) |
| Queries | 1,000 (TCQ 500, TAQ 500) |
| Queries per intent | Definition / Principle 200, Numerical / Specification 200, Procedure / Operation 200, Comparison / Trade-off 200, Anomaly / Risk 200 |
| Relevant passages per query | 1 |
| Passages with queries | 500 |
| ... from distinct documents | 409 |
| ... most from a single document | 14 |
| ... whose text repeats under another ID | 14 |
<!-- /generated:corpus -->

- **Can passages be mapped to NTRS records?** Not from the released files. IDs look like
  `engineering/16930_49.txt`: category, document number, passage number. The document
  numbers run up to the paper's count of usable PDFs, so they look like the authors'
  own numbering and not NTRS citation IDs. STELLA stays benchmark-only.
- **Are intent labels released?** Yes: `metadata.query_intention`, five intents with 200
  queries each. Per-intent breakdowns are in scope.
- **Labels:** each query has exactly one relevant passage, and each of those passages has
  one TCQ and one TAQ query.

**What this means for the evaluation**

- With one relevant passage, nDCG@10 is `1 / log2(rank + 1)`, or 0 past rank 10, and
  Recall@100 is simply "was it found".
- Some relevant passages repeat under another ID, ignoring case and spacing. A system that
  returns the twin is marked wrong. No system can avoid this, so it is a limitation to state.
- Several query passages can share one document, so splits and resampling use the
  document as the unit (`DECISIONS.md`, D-003 and D-004).

## 2. Published results (Table 6)

<!-- generated:published -->
| Model | Overall | TCQ | TAQ | Gap |
|---|---|---|---|---|
| BM25 | 0.659 | 0.773 | 0.545 | 0.228 |
| Arctic-Embed-2.0-L | 0.672 | 0.785 | 0.558 | 0.227 |
| BGE-M3 | 0.628 | 0.764 | 0.492 | 0.272 |
| mE5-instruct | 0.476 | 0.591 | 0.361 | 0.230 |
| mGTE | 0.572 | 0.682 | 0.462 | 0.220 |
| Llama-Embed-Nemotron | 0.788 | 0.841 | 0.735 | 0.106 |
| Qwen3-Embedding | 0.694 | 0.779 | 0.608 | 0.171 |
| SFR-Embedding-Mistral | 0.660 | 0.751 | 0.568 | 0.183 |
<!-- /generated:published -->

Per-intent numbers are in `results/published/stella_table6.json`.

**Correction to the blueprint.** It says the columns look misaligned because BM25's TCQ
(0.677) and TAQ (0.545) don't differ by the printed gap. The 0.677 is BM25's *Numerical*
intent score. The TCQ average is the sixth TCQ column. Read that way, averages, gap and
overall agree for all eight models, which `tests/unit/test_recon.py` checks.

## 3. STELLA's BM25 setup

**Unresolved.** The paper describes BM25 only in general terms and cites Robertson et al.
(1995). Its text does not mention Pyserini, Lucene, `k1`, or any other implementation or
parameter. The per-intent scores give ten extra numbers for diagnosing a gap. **Phase 1 update:** one
setup reproduces all ten closely (`docs/RESULTS.md`).

## 4. LLIS

- **Fields:** MIKA's scraper reads abstract, driving event, lessons learned,
  recommendations, evidence of effectiveness, program relation, project phase, mission
  directorates and topics. The driving event is its own field, so the Section 6.6
  held-out set is feasible. This is from MIKA's code, not from fetching lessons.
- **`robots.txt`:** allows everything.
- **Terms:** I found none on the site or in search. The
  [catalog record](https://catalog.data.gov/dataset/nasa-engineering-network-lessons-learned)
  lists the access level as public, says the lessons "have been made available to the
  public", names a contact, and gives no license.
  [NASA's general guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/)
  say NASA content is generally not under US copyright, may be used for educational or
  informational purposes, and should credit NASA.
- **Access:** pages are rendered by JavaScript, so a plain HTTP request returns an empty
  shell. No bulk file or public API was found. MIKA drives a real browser at one or more
  seconds per page.
- **MIKA's scraper:** under the NASA Open Source Agreement 1.3. Its notebook reads
  `LLIS_lesson_IDs.csv`, but I did not find that file in the repository.
- **My reading, not legal advice:** the signals point to reuse being fine with credit, but
  nothing says so explicitly. Recommended: email the catalog contact now, and build the
  NTRS and standards ingestion first.

## 5. NTRS

- **API:** [OpenAPI](https://ntrs.nasa.gov/api/openapi/) with `/citations/search`,
  `/citations/{id}` and `/citations/{id}/downloads`. Search filters include
  `subjectCategory`, `distribution`, `published`, `stiType`, `center` and `keyword`.
  There is **no copyright filter**, so we check copyright on each record after fetching it.
- **Bulk files:** NASA's [harvesting page](https://sti.nasa.gov/harvesting-data-from-ntrs/)
  describes files by publication year, named `ntrs-public-metadata-{year}.ndjson`.
  **Unresolved:** which years exist. I did not find a listing or download one. The API alone
  is enough for our slice.
- **Terms:** harvesting is explicitly allowed, citing "NASA STI Compliance and Distribution
  Services". [Not everything on the site is a US government work](https://sti.nasa.gov/disclaimers/):
  contractors and grantees usually hold copyright.
- **`robots.txt`:** allows everything. No rate limit is published; we use 1 request/second.

**Which full texts are safe to index?** Proposed rule. All must hold:

| Field | Required |
|---|---|
| `distribution` | `PUBLIC` |
| `disseminated` | `DOCUMENT_AND_METADATA` |
| `exportControl.isExportControl`, `.ear`, `.itar` | all `NO` |
| `copyright.determinationType` | `GOV_PUBLIC_USE_PERMITTED` or `PUBLIC_USE_PERMITTED` |
| `copyright.containsThirdPartyMaterial` | `false` |
| `copyright.thirdPartyContentCondition` | `NOT_SET` or `ISSUE_RESOLVED` |

Anything else, including a missing or `UNSET` field, gets title, abstract and a link only.
I looked at 100 live records from one search ("avionics"), counted in
`results/recon/ntrs_sample.json`. All had the copyright and export
fields, although some are missing from the OpenAPI spec. A few had `UNSET` export fields, and
about a third were `METADATA_ONLY`.

**Resolved in Phase 4:** the numeric `sensitiveInformation` code is a position in the list of values in the
API's own specification: 0 is UNSET, 1 OTHER, 2 NONE, 3 LIMITED_RIGHTS. The rule now also requires 2.

`GOV_PERMITTED` is excluded because it may mean the government alone has permission. The
`belongsToUsGov` flag is no help: it was `false` on all 100 records, including those marked
`GOV_PUBLIC_USE_PERMITTED`.

## 6. NASA standards

- **Access:** each standard has a page on [standards.nasa.gov](https://standards.nasa.gov/nasa-technical-standards)
  with a direct PDF link and no login. `robots.txt` blocks `/search/`, so we use a
  hand-picked list of pages.
- **Terms:** no site-wide reuse terms found. The one PDF opened, NASA-STD-5001B, is marked
  "Approved for public release – distribution is unlimited". Ingestion must check for that
  statement in every PDF. Standards can also reproduce third-party material, so we show
  short snippets and link to the official page.

| Standard | Title | Version | Status |
|---|---|---|---|
| NASA-STD-5001 | Structural Design and Test Factors of Safety for Spaceflight Hardware | B w/Change 3 | Active |
| NASA-STD-5019 | Fracture Control Requirements for Spaceflight Hardware | A w/Change 4 | Active |
| NASA-STD-5020 | Requirements for Threaded Fastening Systems in Spaceflight Hardware | B | Active |
| NASA-STD-7001 | Payload Vibroacoustic Test Criteria | C | Active |
| NASA-STD-4003 | Electrical Bonding for NASA Launch Vehicles, Spacecraft, Payloads, and Flight Equipment | A w/Change 1 | Active |
| NASA-STD-6016 | Standard Materials and Processes Requirements for Spacecraft | C w/Change 2 | Active |
| NASA-STD-8739.1 | Workmanship Standard for Polymeric Application on Electronic Assemblies | B | Active |
| NASA-STD-8739.4 | Workmanship Standard for Crimping, Interconnecting Cables, Harnesses, and Wiring | A | Active |

5020, 4003 and 6016 are my additions, for bolted joints, grounding and materials.

## 7. Compute

Apple M3 Pro, 18 GB memory, on AC power. 10,000 passages sampled at random from the whole
corpus and shuffled, so subject order can't look like slowdown. Raw data: `results/recon/embedding_throughput.json`.

<!-- generated:throughput -->
| Model | Dim | Passages/s | First → last chunk | Full corpus | fp16 vectors | fp16 vs fp32 cosine (min) |
|---|---|---|---|---|---|---|
| Snowflake/snowflake-arctic-embed-l-v2.0 | 1024 | 51.9 | 51.6 → 52.3 | 12.9 h | 4.93 GB | 1.0 |
| BAAI/bge-m3 | 1024 | 52.2 | 52.3 → 52.3 | 12.8 h | 4.93 GB | 1.0 |
| Snowflake/snowflake-arctic-embed-m-v1.5 | 768 | 175.2 | 176.0 → 170.1 | 3.8 h | 3.69 GB | 1.0 |
<!-- /generated:throughput -->

- "Full corpus" multiplies the measured rate out. Compare the first and last chunks for
  signs of slowing: a run of many hours may be slower than this sample suggests.
- **Nemotron 8B** is not feasible here: about 15 GB of weights at fp16 in 18 GB of memory,
  and its [license](https://huggingface.co/nvidia/llama-embed-nemotron-8b) limits it to
  non-commercial or research use. We cite its published score.

- The cosine column compares 32 passages per model and is rounded to five decimals.

**Library conflict found.** PyTorch and FAISS each ship their own OpenMP runtime on macOS. FAISS is
therefore not a dependency (D-006). While both were installed, I also saw Pyserini load both by
itself, so avoiding `import faiss` in our own code would not be enough. "ok" means the vector
results matched NumPy's and Lucene returned the right document. Rerun: `uv run python
scripts/recon/openmp_matrix.py`.

<!-- generated:openmp -->
| Import order | Outcome |
|---|---|
| torch, then lucene | ok |
| lucene, then torch | ok |
| torch, then sklearn | ok |
| sklearn, then torch | ok |
| torch, then faiss | crashed (exit 134) |
| faiss, then torch | hung (stopped after 60 s) |
<!-- /generated:openmp -->

## Not in scope of this recon

- **eCFR Part 101 and the NASA Thesaurus** are stretch goals and were not checked.
