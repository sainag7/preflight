# Testing

- `uv run pytest` runs everything. `--disable-socket` makes any network access fail.
- `tests/unit` covers one module at a time; `tests/integration` runs the fixture corpus end to end.
- `tests/fixtures/stella_mini` is hand-written in STELLA's file format. It is not NASA text.
- `tests/fakes.py` has small deterministic stages, so pipeline tests need no models.
- Every committed run manifest is validated, and generated tables must match `results/`.
- Every committed metric is recomputed from its per-query rows, and the split's hash is pinned.
- `test_bm25_lucene.py` needs Java and the `bench` extra, so CI skips it. Run it locally.
- The hybrid configs must equal what `results/tuning/fusion_dev.json` chose, and dev runs must score the same.
- The same holds for the reranking configs and `results/tuning/rerank_dev.json`. Latency files must match the configs.
- Rerankers are tested with a fake scorer, and the LLM client with a fake API. No test loads a model or spends money.
- `scripts/diagnose/embedding_check.py` tests a model's setup on dev queries in a few minutes. Run by hand.
- Checks that need real models or Java (`scripts/recon/`) run by hand, not in CI.
