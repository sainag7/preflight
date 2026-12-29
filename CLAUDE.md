# PreFlight

Retrieval over public NASA engineering documents, benchmarked on STELLA. The spec is
`preflight-blueprint.md`; where `DECISIONS.md` differs, it wins. Current state: `PROGRESS.md`.

## Commands
```bash
uv sync --extra product       # contracts, tests, PDF reading and the API (fast)
uv sync --extra bench         # adds Pyserini, PyTorch, sentence-transformers
uv run pytest                 # no network, no API keys
uv run ruff check && uv run ruff format --check && uv run pyright
uv run python -m scripts.recon.render   # refresh generated tables in docs/RECON.md
uv run python -m scripts.render_results # refresh generated tables in docs/RESULTS.md
uv run python -m scripts.write_answers --questions FILE  # prints the cost; spends only with --confirm-spend
uv run python -m scripts.export_traces  # labeling page from saved answers
uv run python -m scripts.render_web     # refresh the numbers in the web app's pages
cd web && npm test && npm run typecheck # web app checks; how to run it is in README.md
```
Pyserini needs Java 21: `brew install openjdk@21`, then `preflight.index.java.ensure_java21()`
sets it for the process. Don't change the shell profile.

## Integrity (non-negotiable)
- Never invent, estimate or hand-type a metric. Reported numbers are generated from `results/`.
- Never tune on test. Only dev.
- `labels/human/` holds Sai's decisions only. Machine pre-labels go in `labels/prelabels/`.
- Report bad results in `docs/WHAT_DIDNT_WORK.md`.
- Never delete, skip or weaken a test to make it pass.
- Check exit codes in pipelines (`set -o pipefail`). A hidden failure once looked like a finished run.

## Data
- Read a source's terms first; if unclear, stop and ask Sai. **LLIS: no scraping until Sai approves.**
- Throttle to 1 request/second, cache on disk, never use the network in tests.
- No NASA logos. The app says it is unofficial. Never host copyrighted full text.

## Engineering
- Plain Python for the pipeline: no LangChain, LlamaIndex or similar.
- Ask before adding a dependency that is not in `pyproject.toml`.
- **Never install FAISS next to PyTorch** on macOS, and never set `KMP_DUPLICATE_LIB_OK` (D-006).
- Lead-only files: `schemas.py`, `interfaces.py`, `config.py`, `manifest.py`,
  `retrieve/pipeline.py`, `configs/`, `pyproject.toml`, CI, `PROGRESS.md`, `DECISIONS.md`, this file.
- Small modules; docstrings explain why. Split files past about 300 lines.

## Git
- No AI attribution in commits, PRs or tags: no "Co-Authored-By" and no "Generated with" lines.
  The disclosure is `docs/AI_ASSISTANCE.md`.
- Every phase ends with green tests, updated `PROGRESS.md`, `DECISIONS.md` and
  `docs/WALKTHROUGH.md`, a review in `docs/REVIEWS/`, and a commit.
