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
<!-- /generated:corpus -->

- **Can passages be mapped to NTRS records?** Not from the released files. IDs look like
  `engineering/16930_49.txt`: category, document number, passage number. The document
  numbers run up to the paper's count of usable PDFs, so they look like the authors'
  own numbering and not NTRS citation IDs. STELLA stays benchmark-only.
- **Are intent labels released?** Yes: `metadata.query_intention`, five intents with 200
  queries each. Per-intent breakdowns are in scope.
- **Labels:** 1,000 queries, exactly one relevant passage each. Each of the 500 passages
  has one TCQ and one TAQ query.

**What this means for the evaluation**

- With one relevant passage, nDCG@10 is `1 / log2(rank + 1)`, or 0 past rank 10, and
  Recall@100 is simply "was it found".
- Some relevant passages have identical text under another ID. A system that returns the
  twin is marked wrong. No system can avoid this, so it is a limitation to state.
- Several query passages can share one document, so splits and resampling use the
  document as the unit (`DECISIONS.md`, D-003 and D-004).

## 2. Published results (Table 6)

<!-- generated:published -->
<!-- /generated:published -->

Per-intent numbers are in `results/published/stella_table6.json`.

**Correction to the blueprint.** It says the columns look misaligned because BM25's TCQ
(0.677) and TAQ (0.545) don't differ by the printed gap. The 0.677 is BM25's *Numerical*
intent score. The TCQ average is the sixth TCQ column. Read that way, averages, gap and
overall agree for all eight models, which `tests/unit/test_recon.py` checks.

## 3. STELLA's BM25 setup

**Unresolved.** The paper describes BM25 only in general terms and cites Robertson et al.
(1995). Its text does not mention Pyserini, Lucene, `k1`, or any other implementation or
parameter. The per-intent scores give ten extra numbers for diagnosing a gap.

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
- **Bulk files:** NASA documents yearly files named `ntrs-public-metadata-{year}.ndjson`,
  updated on its [harvesting page](https://sti.nasa.gov/harvesting-data-from-ntrs/). I have
  not downloaded one.
- **Terms:** harvesting is explicitly allowed, citing "NASA STI Compliance and Distribution
  Services". [Not everything on the site is a US government work](https://sti.nasa.gov/disclaimers/):
  contractors and grantees usually hold copyright.
- **`robots.txt`:** allows everything. No rate limit is published; we use 1 request/second.

**Which full texts are safe to index?** Proposed rule. All must hold:

| Field | Required |
|---|---|
| `distribution` | `PUBLIC` |
| `exportControl.isExportControl`, `.ear`, `.itar` | all `NO` |
| `copyright.determinationType` | `GOV_PUBLIC_USE_PERMITTED` or `PUBLIC_USE_PERMITTED` |
| `copyright.containsThirdPartyMaterial` | `false` |

Anything else, including a missing field, gets title, abstract and a link only.
`GOV_PERMITTED` is excluded because it may mean the government alone has permission. The
`belongsToUsGov` flag can't be used alone: it was `false` on a record marked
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
corpus. Raw data: `results/recon/embedding_throughput.json`.

<!-- generated:throughput -->
<!-- /generated:throughput -->

- "Full corpus" multiplies the measured rate out. Compare the first and last chunks for
  signs of slowing: a run of many hours may be slower than this sample suggests.
- **Nemotron 8B** is not feasible here: about 15 GB of weights at fp16 in 18 GB of memory,
  and its [license](https://huggingface.co/nvidia/llama-embed-nemotron-8b) limits it to
  non-commercial or research use. We cite its published score.

**Library conflict found.** PyTorch and FAISS each ship their own OpenMP runtime on macOS.
In one process, PyTorch first crashed and FAISS first deadlocked. Pyserini loads both by
itself when both are installed. FAISS is therefore not a dependency (D-006). Without it,
all four import orders tested pass, with results equal to NumPy's.

## Not in scope of this recon

- **eCFR Part 101 and the NASA Thesaurus** are stretch goals and were not checked.
