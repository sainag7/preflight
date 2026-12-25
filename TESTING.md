# Testing

- `uv run pytest` runs everything. `--disable-socket` makes any network access fail.
- `tests/unit` covers one module at a time; `tests/integration` runs the fixture corpus end to end.
- `tests/fixtures/stella_mini` is hand-written in STELLA's file format. It is not NASA text.
- `tests/fakes.py` has small deterministic stages, so pipeline tests need no models.
- Every committed run manifest is validated, and generated tables must match `results/`.
- Every committed metric is recomputed from its per-query rows, and the split's hash is pinned.
- `test_bm25_lucene.py` needs Java and the `bench` extra, so CI skips it. Run it locally.
- Checks that need real models or Java (`scripts/recon/`) run by hand, not in CI.
