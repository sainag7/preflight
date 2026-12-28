"""Download the pinned NASA standards and their pages: uv run python -m scripts.fetch_standards"""

from __future__ import annotations

from pathlib import Path

from preflight.data.fetch import Fetcher
from preflight.data.standards import STANDARDS, Standard, check_file, check_page
from preflight.paths import STANDARDS_DIR


def pdf_path(standard: Standard, root: Path = STANDARDS_DIR) -> Path:
    return root / f"{standard.number}.pdf"


def load(fetcher: Fetcher, standard: Standard, root: Path = STANDARDS_DIR) -> str:
    """The standard's page, after checking the page and the PDF."""
    page = fetcher.get(standard.page_url, root / f"{standard.number}.html").decode()
    check_page(standard, page)
    check_file(standard, fetcher.get(standard.pdf_url, pdf_path(standard, root)))
    return page


def main() -> None:
    fetcher = Fetcher()
    for standard in STANDARDS:
        load(fetcher, standard)
        print(f"{standard.number} {standard.version}: ok")


if __name__ == "__main__":
    main()
