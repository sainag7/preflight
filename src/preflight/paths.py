"""Where large, uncommitted files live. Lead-owned.

Overridable because parallel git worktrees must share one corpus and one index: neither
is committed, and copying them per worktree would waste gigabytes.
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("PREFLIGHT_DATA_DIR", REPO_ROOT / "data"))
INDEX_DIR = Path(os.environ.get("PREFLIGHT_INDEX_DIR", REPO_ROOT / "indexes"))

STELLA_DIR = DATA_DIR / "raw" / "stella"
NTRS_DIR = DATA_DIR / "raw" / "ntrs"
STANDARDS_DIR = DATA_DIR / "raw" / "standards"
# Questions people asked and what they got. Private, so never committed.
TRACES = DATA_DIR / "traces" / "traces.sqlite"
# Splits are committed, so they always come from this checkout.
SPLITS_DIR = REPO_ROOT / "data" / "splits"
RUNS_DIR = REPO_ROOT / "results" / "runs"
