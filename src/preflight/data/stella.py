"""Reads the STELLA files into our contracts.

Anything unexpected raises with the file and line. A row skipped quietly would shrink
the corpus and raise every score, and nobody would notice.
"""

from __future__ import annotations

import hashlib
import heapq
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from preflight.paths import STELLA_DIR
from preflight.schemas import STELLA_REVISION, Corpus, DatasetRef, Passage, Qrel, Query

# "engineering/16930_49.txt" is passage 49 of document "engineering/16930". Leading zeros
# in the passage number are rejected, so each ID maps to exactly one (document, number)
# pair. At most 6 digits (the real maximum is 1,494), so a corrupt number cannot make the
# bitmaps in `iter_passages` huge.
PASSAGE_ID = re.compile(r"([a-z_]+/[0-9]+)_(0|[1-9][0-9]{0,5})\.txt")
# Reports that STELLA holds twice, under two document IDs: the second ID -> the first. They
# share every long passage; the next most similar pair shares 8%. Found by
# scripts/recon/document_copies.py, whose saved result a test compares with this.
DOCUMENT_COPIES = {
    "geosciences/24890": "engineering/24314",
    "space_sciences/18127": "space_sciences/17123",
}
QRELS_HEADER = ["query-id", "corpus-id", "score"]


def iter_passages(root: Path = STELLA_DIR) -> Iterator[Passage]:
    """Stream the corpus in file order, raising on a malformed or repeated passage.

    The file is shuffled, so a repeat can be anywhere and every ID must be remembered.
    2.4M strings in a set would take hundreds of MB. Instead each document has one integer
    used as a bitmap, where bit N means passage N was seen. That is exact, and stays small
    because passage numbers within a document are dense.
    """
    seen: dict[str, int] = {}
    for where, row in _json_rows(root / "corpus.jsonl"):
        passage_id = _string(row, "_id", where)
        doc_id, ordinal = _split_id(passage_id, where)
        bit = 1 << ordinal
        if seen.get(doc_id, 0) & bit:
            raise ValueError(f"{where}: duplicate passage '{passage_id}'")
        seen[doc_id] = seen.get(doc_id, 0) | bit
        # Every title is empty in the pinned release, and Passage has no title field.
        # Raise if that ever changes, because dropping text quietly would hurt retrieval.
        if row.get("title") != "":
            raise ValueError(f"{where}: expected an empty title")
        yield Passage(
            passage_id=passage_id,
            doc_id=doc_id,
            text=_string(row, "text", where),
            source="stella",
            ordinal=ordinal,
        )


def load_qrels(root: Path = STELLA_DIR) -> list[Qrel]:
    """Read the relevance labels in file order."""
    path = root / "qrels" / "test.tsv"
    qrels: list[Qrel] = []
    seen: set[tuple[str, str]] = set()
    with path.open(encoding="utf-8") as f:
        # Without this check a file with no header would silently lose its first label.
        if next(f, "").rstrip("\n").split("\t") != QRELS_HEADER:
            raise ValueError(f"{path}:1: expected the header {QRELS_HEADER}")
        for number, line in enumerate(f, start=2):
            where = f"{path}:{number}"
            cells = line.rstrip("\n").split("\t")
            if len(cells) != 3 or not cells[0] or not re.fullmatch(r"[0-9]+", cells[2]):
                raise ValueError(f"{where}: expected query ID, passage ID and a whole number")
            query_id, passage_id, score = cells
            _split_id(passage_id, where)
            if (query_id, passage_id) in seen:
                raise ValueError(f"{where}: duplicate label for '{query_id}'")
            seen.add((query_id, passage_id))
            qrels.append(Qrel(query_id=query_id, passage_id=passage_id, relevance=int(score)))
    return qrels


def load_queries(root: Path = STELLA_DIR) -> list[Query]:
    """Read the queries in file order, each tied to its one relevant passage.

    The labels are read too, because splits and statistics group by the relevant passage
    and its document. Our metrics rely on there being exactly one, so that is checked.
    """
    relevant: dict[str, str] = {}
    for qrel in load_qrels(root):
        if qrel.relevance == 0:
            continue
        if qrel.query_id in relevant:
            raise ValueError(f"query '{qrel.query_id}' has more than one relevant passage")
        relevant[qrel.query_id] = qrel.passage_id

    path = root / "queries_en.jsonl"
    queries: list[Query] = []
    seen: set[str] = set()
    for where, row in _json_rows(path):
        query_id = _string(row, "_id", where)
        if query_id in seen:
            raise ValueError(f"{where}: duplicate query '{query_id}'")
        seen.add(query_id)
        if query_id not in relevant:
            raise ValueError(f"{where}: query '{query_id}' has no relevant passage")
        metadata = row.get("metadata")
        if not isinstance(metadata, dict):
            raise ValueError(f"{where}: 'metadata' must be an object")
        qtype = _string(metadata, "query_type", where)
        # Query also allows types from our other sources, which would be wrong here.
        if qtype not in ("TCQ", "TAQ"):
            raise ValueError(f"{where}: unknown query type '{qtype}'")
        passage_id = relevant[query_id]
        doc_id, _ = _split_id(passage_id, where)
        queries.append(
            Query(
                query_id=query_id,
                text=_string(row, "text", where),
                qtype=qtype,
                group_id=passage_id,
                source_doc_id=DOCUMENT_COPIES.get(doc_id, doc_id),
                intent=_string(metadata, "query_intention", where),
            )
        )
    if unknown := relevant.keys() - seen:
        raise ValueError(f"labels name queries not in {path}: {sorted(unknown)[:5]}")
    return queries


def iter_dev_corpus(
    root: Path = STELLA_DIR, n_distractors: int = 200_000, seed: int = 0
) -> Iterator[Passage]:
    """Stream every labelled passage plus `n_distractors` others, in file order.

    Each other passage gets a hash of the seed and its ID, and the lowest hashes win. The
    choice depends only on the IDs and the seed: not on file order, nor on Python's random
    module, whose sampling may change between versions. A smaller sample with the same seed
    is always contained in a larger one.

    Takes two passes over the file: one to choose, one to yield. For iteration only: with
    fewer distractors the scores are too high to report.
    """
    if n_distractors < 1:
        raise ValueError("n_distractors must be at least 1")
    labelled = {qrel.passage_id for qrel in load_qrels(root)}
    missing = set(labelled)

    def others() -> Iterator[tuple[bytes, str]]:
        for passage in iter_passages(root):
            if passage.passage_id in labelled:
                missing.discard(passage.passage_id)
            else:
                yield _sample_key(seed, passage.passage_id), passage.passage_id

    # Holds only n_distractors entries at a time.
    chosen = {passage_id for _, passage_id in heapq.nsmallest(n_distractors, others())}
    if missing:
        raise ValueError(f"labelled passages missing from the corpus: {sorted(missing)[:5]}")
    if len(chosen) < n_distractors:
        raise ValueError(f"asked for {n_distractors} distractors, only {len(chosen)} exist")
    for passage in iter_passages(root):
        if passage.passage_id in labelled or passage.passage_id in chosen:
            yield passage


def dataset_ref(corpus: Corpus, n_passages: int) -> DatasetRef:
    """Describe a STELLA corpus for an index or a manifest.

    "stella" always claims to be the full corpus, so DatasetRef raises on any other count.
    A partial corpus can therefore never carry the name "stella".
    """
    if corpus not in ("stella", "stella_dev_corpus"):
        raise ValueError(f"'{corpus}' is not a STELLA corpus")
    return DatasetRef(
        name=corpus,
        revision=STELLA_REVISION,
        n_passages=n_passages,
        is_full_corpus=corpus == "stella",
    )


def _sample_key(seed: int, passage_id: str) -> bytes:
    return hashlib.blake2b(f"{seed}:{passage_id}".encode(), digest_size=8).digest()


def _split_id(passage_id: str, where: str) -> tuple[str, int]:
    match = PASSAGE_ID.fullmatch(passage_id)
    if not match:
        raise ValueError(f"{where}: malformed passage ID '{passage_id}'")
    return match[1], int(match[2])


def _json_rows(path: Path) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield ("path:line", row). Reads bytes, so only a newline can end a row."""
    with path.open("rb") as f:
        for number, line in enumerate(f, start=1):
            where = f"{path}:{number}"
            try:
                row = json.loads(line)
            except ValueError as error:
                raise ValueError(f"{where}: not valid JSON ({error})") from error
            if not isinstance(row, dict):
                raise ValueError(f"{where}: expected a JSON object")
            yield where, row


def _string(row: dict[str, Any], key: str, where: str) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}: '{key}' must be non-empty text")
    return value
