"""The scripts that download and build: nothing partial or disallowed may slip through."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from preflight.data import ntrs
from preflight.data.fetch import Fetcher
from preflight.data.product import Corpus
from preflight.index import catalog
from scripts import build_product, fetch_ntrs
from tests.unit.test_ntrs import record
from tests.unit.test_service import PASSAGES, REPORT, STANDARD


class Site:
    """Answers record searches from a list, and remembers what was asked."""

    def __init__(self, records: list[dict[str, Any]], total: int | None = None) -> None:
        self.records = records
        self.total = len(records) if total is None else total
        self.asked: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        if "/search" not in url:
            return b"pdf"
        return json.dumps({"stats": {"total": self.total}, "results": self.records}).encode()


def fetcher(site: Site) -> Fetcher:
    return Fetcher(opener=site, sleep=lambda _: None)


def test_records_in_both_subjects_are_loaded_once(tmp_path: Path) -> None:
    site = Site([record(id=2), record(id=1)])
    assert [r["id"] for r in fetch_ntrs.load_records(fetcher(site), tmp_path)] == [1, 2]
    assert len(site.asked) == len(ntrs.CATEGORIES)


def test_a_short_list_of_records_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="got 1 records, NTRS says 2"):
        fetch_ntrs.load_records(fetcher(Site([record()], total=2)), tmp_path)


def test_only_allowed_pdfs_are_requested(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    site = Site(
        [
            record(id=1, title="A"),
            record(id=2, title="B", disseminated="METADATA_ONLY"),
            record(id=3, title="C", exportControl__itar="YES"),
        ]
    )
    records = fetch_ntrs.load_records(fetcher(site), tmp_path)
    monkeypatch.setattr(fetch_ntrs, "load_records", lambda _: records)
    monkeypatch.setattr(fetch_ntrs, "Fetcher", lambda: fetcher(site))
    wanted: list[int] = []
    monkeypatch.setattr(
        fetch_ntrs, "fetch_pdfs", lambda _, chosen: wanted.extend(r["id"] for r in chosen)
    )
    fetch_ntrs.main(["--pdfs"])
    assert wanted == [1]


def test_a_failed_pdf_is_listed_and_the_rest_arrive(tmp_path: Path) -> None:
    def site(url: str) -> bytes:
        if "2.pdf" in url:
            raise FileNotFoundError("gone")
        return b"pdf"

    records = [
        record(id=n, downloads=[{"draft": False, "links": {"pdf": f"/{n}.pdf"}}]) for n in (1, 2, 3)
    ]
    fetch_ntrs.fetch_pdfs(Fetcher(opener=site, sleep=lambda _: None), records, tmp_path)
    assert sorted(p.name for p in (tmp_path / "pdfs").iterdir()) == ["1.pdf", "3.pdf"]
    assert list(json.loads((tmp_path / "failed.json").read_text())) == ["2"]


def corpus(**changes: Any) -> Corpus:
    documents = [REPORT.model_copy(update=changes), STANDARD]
    return Corpus(documents, PASSAGES, {})


def test_the_revision_covers_titles_and_links_too() -> None:
    assert build_product.revision(corpus()) == build_product.revision(corpus())
    assert build_product.revision(corpus()) != build_product.revision(corpus(title="Other"))


def test_an_unfinished_download_stops_the_build() -> None:
    def report(missing: int) -> dict[str, Any]:
        return {"ntrs": {"pdfs": {"missing": missing}, "allowed_use": {"full_text": 100}}}

    build_product.check_complete(report(10))
    with pytest.raises(ValueError, match="fetch_ntrs --pdfs"):
        build_product.check_complete(report(11))


@pytest.fixture
def without_java(monkeypatch: pytest.MonkeyPatch) -> None:
    """The word index needs Java. A store has the same metadata, which is what these tests check."""
    monkeypatch.setattr(
        build_product,
        "build_index",
        lambda passages, out, dataset, _: build_product.build_store(passages, out, dataset),
    )


@pytest.mark.usefixtures("without_java")
def test_a_build_replaces_all_three_indexes(tmp_path: Path) -> None:
    build_product.build(corpus(), tmp_path)
    metas = build_product.build(corpus(title="New"), tmp_path)
    revisions = {
        json.loads((tmp_path / f"{part}-product" / "index_meta.json").read_text())["dataset"][
            "revision"
        ]
        for part in build_product.PARTS
    }
    assert revisions == {metas["bm25"].dataset.revision}
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        f"{part}-product" for part in build_product.PARTS
    )


@pytest.mark.usefixtures("without_java")
def test_a_failed_build_leaves_the_old_indexes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = build_product.build(corpus(), tmp_path)["catalog"].dataset.revision

    def broken(*_: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(build_product, "build_catalog", broken)
    with pytest.raises(OSError, match="disk full"):
        build_product.build(corpus(title="New"), tmp_path)
    assert catalog.Catalog(tmp_path / "catalog-product").meta.dataset.revision == old
