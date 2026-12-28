# PreFlight

Search NASA's public lessons, reports and standards in plain language. It is built for student
rocket teams and benchmarked on [STELLA](https://huggingface.co/datasets/telepix/STELLA).

**Status:** Phase 4 (a search app that runs on your own computer). It finds sources and doesn't write answers. See [results](docs/RESULTS.md) and [PROGRESS.md](PROGRESS.md).

PreFlight is unofficial. It is not affiliated with or endorsed by NASA. It is a research aid that
points to public documents, and does not replace a team's own safety review.

## Develop
```bash
uv sync --extra product && uv run pytest
```

## Run the app
You need Python 3.12 with `uv`, Node 24, and Java 21 (`brew install openjdk@21`).

Collect the documents once. This takes over an hour, because it asks NASA for one file per second at most.
```bash
uv sync --extra bench --extra product
uv run python -m scripts.fetch_standards
uv run python -m scripts.fetch_ntrs --pdfs
uv run python -m scripts.build_product
```
Start the search server. The first start downloads the reader model.
```bash
uv run uvicorn preflight.api.main:app --port 8000
```
Start the website in a second terminal, then open http://localhost:3000.
```bash
cd web && npm ci && npm run dev
```

## Credits
- STELLA benchmark: Kim, 2026 ([arXiv 2601.03496](https://arxiv.org/abs/2601.03496)), CC-BY-4.0.
- NTRS data source: NASA STI Compliance and Distribution Services.
- Standards: NASA Technical Standards System.
- Fonts: B612 and Source Serif 4, both under the SIL Open Font License.
