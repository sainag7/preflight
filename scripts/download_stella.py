"""Fetch the pinned STELLA files and prove they are the ones we report on.

Usage: uv run --extra bench python -m scripts.download_stella
Checks what is already there first, and downloads only missing files.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Collection, Mapping
from pathlib import Path

from preflight.paths import STELLA_DIR
from preflight.schemas import STELLA_REVISION

REPO_ID = "telepix/STELLA"
# The only place in code with these hashes. docs/DATA.md repeats them, and a test
# compares the two. A wrong label file would be as harmful as a wrong corpus, so all
# three are checked.
SHA256 = {
    "corpus.jsonl": "726d974e7ab387550d09f21bbbf59cfbc2f15da5284e16233f9be56e5a7b33dc",
    "queries_en.jsonl": "e39b8a59346ec8ff2c4e9c5fde67cf63a6dd393605f361846df7b44ac543136e",
    "qrels/test.tsv": "25c4cfecb12be14d3ba3461d83dfac4dfe82f3ce652e2cf6f798327786a6836d",
}

Fetch = Callable[[str, Path], None]


def verify(path: Path, expected: str) -> None:
    """Raise unless the file has this SHA-256. Never deletes or replaces the file."""
    with path.open("rb") as f:
        actual = hashlib.file_digest(f, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(
            f"{path} has SHA-256 {actual}, expected {expected}. Move it away and run again."
        )


def verify_files(root: Path, names: Collection[str] = tuple(SHA256)) -> None:
    """Raise unless these files are the pinned ones. Takes a few seconds for the corpus."""
    for name in names:
        verify(root / name, SHA256[name])


def ensure_files(root: Path, expected: Mapping[str, str], fetch: Fetch) -> list[str]:
    """Return the names that had to be fetched; empty if everything was already there.

    Existing files are checked before anything is fetched. A wrong one stops the script
    instead of being overwritten, because we can't tell why it differs.
    """
    missing = [name for name in expected if not (root / name).exists()]
    for name in expected:
        if name not in missing:
            verify(root / name, expected[name])
    for name in missing:
        fetch(name, root)
        verify(root / name, expected[name])
    return missing


def fetch_from_hub(name: str, root: Path) -> None:
    # Imported here because it is in the optional "bench" extra, which CI and the
    # tests don't install.
    from huggingface_hub import hf_hub_download  # pyright: ignore[reportMissingImports]

    hf_hub_download(
        REPO_ID, name, repo_type="dataset", revision=STELLA_REVISION, local_dir=str(root)
    )


def main() -> None:
    fetched = ensure_files(STELLA_DIR, SHA256, fetch_from_hub)
    print(f"{STELLA_DIR}: all {len(SHA256)} files match revision {STELLA_REVISION[:8]}")
    print(f"downloaded: {', '.join(fetched) or 'nothing'}")


if __name__ == "__main__":
    main()
