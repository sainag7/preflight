# Phase 0 review

Independent review by a separate agent that wrote none of the code, on a clean clone of `b870ff9`.
Install, lint, format, types and secret scan passed. 34 tests passed; one failed because the timing
table was still pending.

| # | Finding | Must fix? | Status |
|---|---|---|---|
| 1 | The timing sample was in subject order, so slowdown and subject were mixed up | Yes | Fixed: shuffled and rerun |
| 2 | `is_reportable` accepted mislabeled runs (small corpus marked full, wrong hash, tuned run with no split hash) | Yes | Fixed in `schemas.py`, with tests |
| 3 | Git state was read after the run, so a mid-run commit got the credit | Yes | Fixed: `RunStart.capture()`, with tests in a throwaway repo |
| 4 | Stage output was not checked for duplicates, order, length or NaN | Yes | Fixed: `retrieve/checks.py`, with tests |
| 5 | `PROGRESS.md` ticked work that had not finished | Yes | Fixed |
| 6 | "Rerank top 100" was accepted over a pool of 10 | No | Fixed in `config.py` |
| 7 | Blank and repeated rewrites were searched and double-counted | No | Fixed in `pipeline.py` |
| 8 | The pipeline never used `search_batch` | No | Fixed: `run_batch` |
| 9 | Config IDs could contain path separators; run IDs could collide or be stamped with the wrong zone | No | Fixed |
| 10 | A retriever named `total` could overwrite a timing | No | Fixed: reserved names |
| 11 | Dicts inside frozen models can still be edited | No | Manifests are checked again when saved |
| 12 | Hardware description too vague for latency claims | No | Fixed |
| 13 | NTRS rule relied on fields missing from the API spec, and ignored `disseminated` | Before Phase 4 | Rule updated after checking 100 live records; `sensitiveInformation` codes unresolved |
| 14 | Some recon claims had no results file, and "identical text" was imprecise | No | Fixed: `results/recon/`, wording |

The reviewer did not check the paper's text, MIKA, standards.nasa.gov, the `robots.txt` files, NASA's
media guidelines or the Nemotron license.
