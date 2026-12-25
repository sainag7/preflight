"""Facts about the STELLA files that the design depends on. Prints JSON."""

from __future__ import annotations

import collections
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "data" / "raw" / "stella"

fields: collections.Counter[str] = collections.Counter()
categories: collections.Counter[str] = collections.Counter()
docs: collections.Counter[str] = collections.Counter()
doc_nums: dict[str, set[str]] = collections.defaultdict(set)
ids: set[str] = set()
digests: collections.Counter[bytes] = collections.Counter()
text_of: dict[str, str] = {}
titled = empty = chars = words = n = 0

qrels = [r.split("\t") for r in (ROOT / "qrels/test.tsv").read_text().splitlines()[1:]]
wanted = {r[1] for r in qrels}

with (ROOT / "corpus.jsonl").open() as f:
    for line in f:
        row = json.loads(line)
        n += 1
        fields.update(row.keys())
        pid, text = row["_id"], row["text"]
        ids.add(pid)
        doc = pid.removesuffix(".txt").rsplit("_", 1)[0]
        category, num = doc.split("/")
        categories[category] += 1
        docs[doc] += 1
        doc_nums[num].add(category)
        titled += bool(row["title"])
        empty += not text.strip()
        chars += len(text)
        words += len(text.split())
        digests[
            hashlib.blake2b(" ".join(text.lower().split()).encode(), digest_size=8).digest()
        ] += 1
        if pid in wanted:
            text_of[pid] = text


def digest(t: str) -> bytes:
    return hashlib.blake2b(" ".join(t.lower().split()).encode(), digest_size=8).digest()


per_doc = collections.Counter(p.removesuffix(".txt").rsplit("_", 1)[0] for p in wanted)
print(
    json.dumps(
        {
            "passages": n,
            "unique_ids": len(ids),
            "fields": dict(fields),
            "non_empty_titles": titled,
            "empty_texts": empty,
            "mean_chars": round(chars / n, 1),
            "mean_words": round(words / n, 1),
            "documents": len(docs),
            "max_doc_number": max(int(x) for x in doc_nums),
            "doc_numbers_in_several_categories": sum(len(v) > 1 for v in doc_nums.values()),
            "categories": dict(categories.most_common()),
            "passages_whose_text_is_an_exact_duplicate": sum(c for c in digests.values() if c > 1),
            "relevant_passages": len(wanted),
            "relevant_missing_from_corpus": len(wanted - ids),
            "relevant_with_exact_duplicate_text": sum(
                digests[digest(t)] > 1 for t in text_of.values()
            ),
            "relevant_source_documents": len(per_doc),
            "relevant_passages_per_document": dict(
                sorted(collections.Counter(per_doc.values()).items())
            ),
        },
        indent=1,
    )
)
