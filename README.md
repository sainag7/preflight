# PreFlight

Search NASA's public lessons, reports and standards in plain language. It is built for student
rocket teams and benchmarked on [STELLA](https://huggingface.co/datasets/telepix/STELLA).

**Status:** Phase 3 (search with a local reranker). LLM query rewriting is not built yet. See [results](docs/RESULTS.md) and [PROGRESS.md](PROGRESS.md).

PreFlight is unofficial. It is not affiliated with or endorsed by NASA. It is a research aid that
points to public documents, and does not replace a team's own safety review.

## Develop
```bash
uv sync && uv run pytest
```

## Credits
- STELLA benchmark: Kim, 2026 ([arXiv 2601.03496](https://arxiv.org/abs/2601.03496)), CC-BY-4.0.
- NTRS data source: NASA STI Compliance and Distribution Services.
