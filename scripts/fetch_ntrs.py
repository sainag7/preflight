"""Download the NTRS slice: record pages first, then the PDFs we may index.

uv run python -m scripts.fetch_ntrs            # records only, and a summary
uv run python -m scripts.fetch_ntrs --pdfs     # also the PDFs, at most one a second
"""

from __future__ import annotations

import argparse
import collections
import json
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
from typing import Any

from preflight.data import ntrs
from preflight.data.fetch import Fetcher, TooLarge
from preflight.paths import NTRS_DIR

FAILED = "failed.json"
WORKERS = 4


def load_records(fetcher: Fetcher, root: Path = NTRS_DIR) -> list[dict[str, Any]]:
    """Every record in our categories, once each, in ID order."""
    records: dict[int, dict[str, Any]] = {}
    for category in ntrs.CATEGORIES:
        folder = root / "records" / category.lower().replace(" ", "-")
        offset, total, seen = 0, 1, 0
        while offset < total:
            page = json.loads(
                fetcher.get(ntrs.search_url(category, offset), folder / f"{offset:05d}.json")
            )
            total = page["stats"]["total"]
            seen += len(page["results"])
            records.update((r["id"], r) for r in page["results"])
            offset += ntrs.PAGE_SIZE
        # The list can change between two pages, and a short one would go unnoticed.
        if seen != total:
            raise ValueError(f"{category}: got {seen:,} records, NTRS says {total:,}")
    return [records[i] for i in sorted(records)]


def pdf_path(record_id: int, root: Path = NTRS_DIR) -> Path:
    return root / "pdfs" / f"{record_id}.pdf"


def fetch_pdfs(fetcher: Fetcher, records: Sequence[dict[str, Any]], root: Path = NTRS_DIR) -> None:
    failed: dict[str, str] = {}

    def fetch(record: dict[str, Any]) -> None:
        url = ntrs.pdf_url(record)
        assert url is not None
        try:
            fetcher.get(url, pdf_path(record["id"], root))
        except (OSError, HTTPException, TooLarge) as error:
            # One missing file must not stop the rest; the build then uses the abstract.
            failed[str(record["id"])] = f"{type(error).__name__}: {error}"

    # Overlapping, because a file can take many seconds. Starts stay a second apart.
    with ThreadPoolExecutor(WORKERS) as pool:
        for n, _ in enumerate(pool.map(fetch, records), start=1):
            if n % 100 == 0 or n == len(records):
                print(f"{n:,}/{len(records):,} PDFs, {len(failed)} failed", flush=True)
    (root / FAILED).write_text(json.dumps(dict(sorted(failed.items())), indent=2) + "\n")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdfs", action="store_true")
    args = parser.parse_args(argv)
    fetcher = Fetcher()
    records = load_records(fetcher)
    kept = ntrs.drop_repeats(records)
    uses = collections.Counter(ntrs.allowed_use(r) for r in kept)
    print(f"{len(records):,} records, {len(kept):,} after dropping repeats: {dict(uses)}")
    if args.pdfs:
        fetch_pdfs(fetcher, [r for r in kept if ntrs.allowed_use(r) == "full_text"])


if __name__ == "__main__":
    main()
