"""Write the committed STELLA dev/test split and print how balanced it is.

Usage: uv run python -m scripts.make_split [--out PATH]
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from preflight.eval.splits import Split, check_split, load_split, make_split
from preflight.paths import SPLITS_DIR
from preflight.schemas import Query


def balance_table(split: Split, queries: Sequence[Query]) -> str:
    """Markdown counts of queries, passages and documents per side."""
    dev = set(split.dev)
    lines = [
        "| Slice | Dev queries | Test queries | Dev share | Dev passages | Test passages "
        "| Dev docs | Test docs |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for intent in (None, *sorted({q.intent or "" for q in queries})):
        chosen = [q for q in queries if intent in (None, q.intent)]
        sides = [[q for q in chosen if (q.query_id in dev) == is_dev] for is_dev in (True, False)]
        n_dev, n_test = map(len, sides)
        passages = [len({q.group_id for q in side}) for side in sides]
        docs = [len({q.source_doc_id for q in side}) for side in sides]
        lines.append(
            f"| {intent or 'All'} | {n_dev} | {n_test} | {n_dev / len(chosen):.1%} "
            f"| {passages[0]} | {passages[1]} | {docs[0]} | {docs[1]} |"
        )
    return "\n".join(lines)


def save_split(split: Split, path: Path) -> None:
    """Refuse to replace a different split: published runs refer to the old one's hash."""
    if path.exists():
        if load_split(path).hash != split.hash:
            raise FileExistsError(f"{path} holds a different split; use a new version instead")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(split.model_dump_json(indent=2) + "\n")


def main() -> None:
    from preflight.data.stella import load_queries  # pyright: ignore[reportMissingImports]

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=SPLITS_DIR / "stella_split_v1.json")
    args = parser.parse_args()

    queries = load_queries()
    split = make_split(queries)
    check_split(split, queries)
    save_split(split, args.out)
    print(balance_table(split, queries))
    print(f"\n{args.out}: seed {split.seed}, hash {split.hash}")


if __name__ == "__main__":
    main()
