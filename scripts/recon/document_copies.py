"""Find source documents that are the same report under two IDs. Reads the whole corpus.

    uv run python -m scripts.recon.document_copies

Copies matter because the split and the statistics treat documents as independent. Only the
documents behind the queries are compared, on their longer passages: short ones are often
headers or boilerplate that unrelated reports share.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from itertools import combinations

from preflight.data.stella import iter_passages, load_qrels
from preflight.paths import REPO_ROOT

OUT = REPO_ROOT / "results" / "recon" / "document_copies.json"
MIN_WORDS = 30
REPORT_ABOVE = 0.05


def main() -> None:
    documents = {q.passage_id.rsplit("_", 1)[0] for q in load_qrels()}
    texts: dict[str, set[bytes]] = defaultdict(set)
    for p in iter_passages():
        words = p.text.lower().split()
        if p.doc_id in documents and len(words) >= MIN_WORDS:
            texts[p.doc_id].add(hashlib.sha256(" ".join(words).encode()).digest())
    pairs = []
    for a, b in combinations(sorted(texts), 2):
        shared, smaller = len(texts[a] & texts[b]), min(len(texts[a]), len(texts[b]))
        if shared / smaller > REPORT_ABOVE:
            pairs.append({"documents": [a, b], "shared": shared, "smaller_has": smaller})
    pairs.sort(key=lambda p: -p["shared"] / p["smaller_has"])
    out = {
        "query_documents": len(documents),
        "min_words": MIN_WORDS,
        "reported_above_share": REPORT_ABOVE,
        "pairs": pairs,
    }
    OUT.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
