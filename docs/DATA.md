# Data

| Source | Status | Location | Terms |
|---|---|---|---|
| STELLA, revision `e6d07c0a` | Downloaded | `data/raw/stella/` (gitignored) | CC-BY-4.0, credit the authors |
| NTRS, two subjects since 2000 | Downloaded | `data/raw/ntrs/` (gitignored) | Harvesting allowed; full text only under the rule in `RECON.md` and D-028 |
| LLIS | **Left out for now, by Sai** | - | No explicit reuse terms found |
| Eight NASA standards | Downloaded | `data/raw/standards/` (gitignored) | Public pages; full text only if the PDF says "approved for public release" |

## Downloading STELLA
```bash
uv run --extra bench python -m scripts.download_stella
```
This fetches three files of `telepix/STELLA` at revision
`e6d07c0aa574d503651810fc107e0df65f26d516` and checks each one's SHA-256:

| File | SHA-256 |
|---|---|
| `corpus.jsonl` | `726d974e7ab387550d09f21bbbf59cfbc2f15da5284e16233f9be56e5a7b33dc` |
| `queries_en.jsonl` | `e39b8a59346ec8ff2c4e9c5fde67cf63a6dd393605f361846df7b44ac543136e` |
| `qrels/test.tsv` | `25c4cfecb12be14d3ba3461d83dfac4dfe82f3ce652e2cf6f798327786a6836d` |

If all three are there and correct, it downloads nothing. If one is there but wrong, it stops and
leaves the file alone. A test compares this table with the hashes in the script.

Set `PREFLIGHT_DATA_DIR` to use a `data/` directory elsewhere, for example from a git worktree.

## Loading STELLA
`src/preflight/data/stella.py` turns the files into `Passage`, `Query` and `Qrel` objects.

- `iter_passages` streams the corpus, which is about 1.1 GB. It never holds all of it in memory.
- `engineering/16930_49.txt` is passage 49 of document `engineering/16930`.
- `load_queries` also reads the labels, and checks that each query has exactly one relevant passage.
- Malformed or repeated rows raise an error with the file and line. Nothing is skipped.
- The loader does not check hashes. Run the download script for that.

## Copied reports
STELLA holds two reports twice, under different document IDs. The loader gives both copies the same
`source_doc_id`, so the split and statistics treat them as one (D-013). Find them again with
`python -m scripts.recon.document_copies`.

## Development corpus
`iter_dev_corpus` gives every labelled passage plus 200,000 others, for quick iteration.
**Its scores are inflated, because there is less to confuse a retriever. Never report them.**
`dataset_ref` records it as not being the full corpus.

- **How it is chosen:** hash the seed with each passage ID, then keep the 200,000 lowest hashes.
- **Why it is reproducible:** the choice depends only on the seed and the IDs. File order, machine
  and Python version don't matter. A test pins one sample.
- A smaller sample with the same seed is always part of a larger one.
- It reads the file twice, and fails if there are not enough passages to choose from.

## The app's collection
```bash
uv run python -m scripts.fetch_standards   # eight pages and PDFs, each PDF checked by SHA-256
uv run python -m scripts.fetch_ntrs --pdfs # records first, then the PDFs we may read
uv run python -m scripts.build_product     # no network: parses, then builds three indexes
```
- **Counts** are in `results/product/corpus.json`, written by the build: records, allowed uses, what happened to
  each PDF, documents and passages. The About page reads its numbers from there.
- **Requests** start at least a second apart. Up to four transfers overlap, because some files are large. Every
  file is kept, so a second run downloads only what is missing.
- **PDFs over 25 MB are skipped.** They are mostly scans. Failures are listed in `data/raw/ntrs/failed.json`,
  and those reports keep their title and abstract.
- **An unfinished download stops the build:** more than 10% of the PDFs missing is an error (`--allow-missing` skips it).
- **Repeats:** NTRS often lists a paper and its slides under one title. `ntrs.drop_repeats` keeps the most useful of
  those that share an author, with the best abstract among them.
- **NASA-STD-6016** has a page for Change 2, but its link opens the Change 1 file. The app says so on each result.

### What gets lost on the way
- Papers with a publisher's notice, or a limit on release: only the title and abstract are searched
  (`data/notices.py`).
- Release forms and catalog pages bound in with a report.
- Scans with no usable text layer: only the title and abstract are searched.
- Passages where the scan lost its spaces or most letters are dropped (`chunk._is_prose`).
- Tables and equations come out as loose numbers, and most are dropped.
- Report headings are not shown, because we miss too many to label a passage reliably.
