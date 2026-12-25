"""Fill the generated blocks in docs/RECON.md from results/. Never edit those by hand."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "RECON.md"


def _load(name: str) -> Any:
    return json.loads((ROOT / "results" / name).read_text())


def _counts(counts: dict[str, int]) -> str:
    return ", ".join(f"{k} {v}" for k, v in counts.items())


def corpus_block() -> str:
    p = _load("recon/stella_profile.json")
    dup, rel_dup = (
        p["passages_whose_text_is_an_exact_duplicate"],
        p["relevant_with_exact_duplicate_text"],
    )
    biggest = max(int(k) for k in p["relevant_passages_per_document"])
    rows = [
        ("Passages", f"{p['passages']:,}"),
        ("Fields", ", ".join(f"`{f}`" for f in p["fields"])),
        ("Passages with a title", f"{p['non_empty_titles']:,}"),
        ("Source documents", f"{p['documents']:,}"),
        ("Highest document number", f"{p['max_doc_number']:,}"),
        ("Mean length", f"{p['mean_words']} words"),
        (
            "Passages whose text repeats, ignoring case and spacing",
            f"{dup:,} ({dup / p['passages']:.1%})",
        ),
        ("Queries", f"{p['queries']:,} ({_counts(p['query_types'])})"),
        ("Queries per intent", _counts(p["query_intents"])),
        ("Relevant passages per query", ", ".join(map(str, p["relevant_per_query"]))),
        ("Passages with queries", f"{p['relevant_passages']:,}"),
        ("... from distinct documents", f"{p['relevant_source_documents']:,}"),
        ("... most from a single document", str(biggest)),
        ("... whose text repeats under another ID", str(rel_dup)),
    ]
    return "\n".join(["| Fact | Value |", "|---|---|", *(f"| {a} | {b} |" for a, b in rows)])


def published_block() -> str:
    lines = ["| Model | Overall | TCQ | TAQ | Gap |", "|---|---|---|---|---|"]
    for name, m in _load("published/stella_table6.json")["models"].items():
        lines.append(
            f"| {name} | {m['overall']:.3f} | {m['TCQ']['Avg']:.3f} "
            f"| {m['TAQ']['Avg']:.3f} | {m['gap']:.3f} |"
        )
    return "\n".join(lines)


def throughput_block() -> str:
    lines = [
        "| Model | Dim | Passages/s | First → last chunk | Full corpus | fp16 vectors "
        "| fp16 vs fp32 cosine (min) |",
        "|---|---|---|---|---|---|---|",
    ]
    for m in _load("recon/embedding_throughput.json")["models"]:
        chunks = m["passages_per_s_by_chunk"]
        lines.append(
            f"| {m['model']} | {m['dim']} | {m['passages_per_s']} | {chunks[0]} → {chunks[-1]} "
            f"| {m['full_corpus_hours']} h | {m['full_corpus_fp16_gb']} GB "
            f"| {m['min_cosine_fp16_mps_vs_fp32_cpu']} |"
        )
    return "\n".join(lines)


def openmp_block() -> str:
    rows = _load("recon/openmp_matrix.json")
    return "\n".join(
        ["| Import order | Outcome |", "|---|---|"]
        + [f"| {r['order'].replace(',', ', then ')} | {r['outcome']} |" for r in rows]
    )


BLOCKS = {
    "corpus": corpus_block,
    "published": published_block,
    "throughput": throughput_block,
    "openmp": openmp_block,
}


def render(text: str) -> str:
    for name, build in BLOCKS.items():
        start, end = f"<!-- generated:{name} -->", f"<!-- /generated:{name} -->"
        head, found_start, rest = text.partition(start)
        _, found_end, tail = rest.partition(end)
        if not (found_start and found_end):
            raise ValueError(f"RECON.md has no '{name}' block")
        text = f"{head}{start}\n{build()}\n{end}{tail}"
    return text


if __name__ == "__main__":
    DOC.write_text(render(DOC.read_text()))
