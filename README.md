# PreFlight

Search NASA's public reports and standards in plain language. It is built for student
rocket teams and benchmarked on [STELLA](https://huggingface.co/datasets/telepix/STELLA).

**Status:** Phases 0 to 6 are done: a search app that runs on your own computer. It can also write short answers with checked
citations, but that part is off until it has a budget and an API sign-in. On a rocket team's own questions, most results didn't
get a useful answer. See [results](docs/RESULTS.md) and [PROGRESS.md](PROGRESS.md).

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
Download the reader model once, then start the search server.
```bash
uv run hf download Alibaba-NLP/gte-reranker-modernbert-base --revision f7481e6055501a30fb19d090657df9ec1f79ab2c
uv run uvicorn preflight.api.main:app --port 8000
```
Start the website in a second terminal, then open http://localhost:3000.
```bash
cd web && npm ci && npm run dev
```

To put it online, see [docs/DEPLOY.md](docs/DEPLOY.md).

## Written answers (optional, costs money)
Answers use Anthropic's API and are off by default. To turn them on, install the client with
`uv sync --extra bench --extra product --extra llm`, copy `.env.example` to `.env`, and set a budget there. For access,
run `ant auth login` or set `ANTHROPIC_API_KEY`
([ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)). Then start the server with the budget:
```bash
uv run --env-file .env uvicorn preflight.api.main:app --port 8000
```
To answer a list of questions, one per line, this prints the cost and stops. Add `--confirm-spend` to go on.
```bash
uv run --env-file .env python -m scripts.write_answers --questions questions.txt
uv run python -m scripts.export_traces --written-by people  # makes the labeling page
```

## Credits
- STELLA benchmark: Kim, 2026 ([arXiv 2601.03496](https://arxiv.org/abs/2601.03496)), CC-BY-4.0.
- NTRS data source: NASA STI Compliance and Distribution Services.
- Standards: NASA Technical Standards System.
- Fonts: B612 and Source Serif 4, both under the SIL Open Font License.
