"""One definition of "the text that was indexed", shared by every kind of index."""

from __future__ import annotations

import json

from preflight.schemas import Passage


def passage_row(passage: Passage) -> str:
    """The line hashed into `IndexMeta.text_sha256`, and also what the BM25 indexer reads.

    Changing this changes every fingerprint, including STELLA_TEXT_SHA256.
    """
    return json.dumps({"id": passage.passage_id, "contents": passage.text}) + "\n"
