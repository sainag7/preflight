"""Facts about the STELLA files that the design depends on. Writes results/recon/."""

from __future__ import annotations

import collections
import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "data" / "raw" / "stella"
REVISION = "e6d07c0aa574d503651810fc107e0df65f26d516"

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

sha = hashlib.sha256()
with (ROOT / "corpus.jsonl").open("rb") as f:
    for line in f:
        sha.update(line)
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


queries = [json.loads(x) for x in (ROOT / "queries_en.jsonl").read_text().splitlines()]
meta = [q["metadata"] for q in queries]
per_doc = collections.Counter(p.removesuffix(".txt").rsplit("_", 1)[0] for p in wanted)
report = {
    "dataset": "telepix/STELLA",
    "revision": REVISION,
    "corpus_sha256": sha.hexdigest(),
    "queries": len(queries),
    "query_types": dict(collections.Counter(m["query_type"] for m in meta)),
    "query_intents": dict(collections.Counter(m["query_intention"] for m in meta)),
    "relevant_per_query": sorted(set(collections.Counter(r[0] for r in qrels).values())),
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
    "relevant_with_exact_duplicate_text": sum(digests[digest(t)] > 1 for t in text_of.values()),
    "relevant_source_documents": len(per_doc),
    "relevant_passages_per_document": dict(sorted(collections.Counter(per_doc.values()).items())),
}

(REPO / "results" / "recon" / "stella_profile.json").write_text(json.dumps(report, indent=1) + "\n")
print(json.dumps(report, indent=1))
