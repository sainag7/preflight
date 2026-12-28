"""Builds the run manifest that every reported number must trace back to. Lead-owned."""

from __future__ import annotations

import os
import platform
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

from preflight.config import PipelineConfig
from preflight.paths import REPO_ROOT
from preflight.schemas import DatasetRef, IndexMeta, RunManifest


def _output(*cmd: str, cwd: Path | None = None) -> str:
    return subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def git_state(repo: Path = REPO_ROOT) -> tuple[str, bool]:
    """Return (commit sha, has uncommitted changes).

    Run outputs are ignored: they are results, not code, and counting them would make
    the second run of any session look dirty.
    """
    # Explicit, because a user's git config can hide untracked files.
    status = ("git", "status", "--porcelain", "--untracked-files=all")
    outputs = (":!results/runs", ":!results/latency")
    changes = _output(*status, "--", ".", *outputs, cwd=repo)
    return _output("git", "rev-parse", "HEAD", cwd=repo), bool(changes)


def describe_hardware() -> str:
    """Specific enough to interpret a latency number, e.g. "Apple M3 Pro, 18 GB, ..."."""
    if platform.system() == "Darwin":
        chip = _output("sysctl", "-n", "machdep.cpu.brand_string")
    else:
        chip = platform.processor() or platform.machine()
    memory_gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    system = f"{platform.system()} {platform.release()}"
    return f"{chip}, {os.cpu_count()} cores, {memory_gb:.0f} GB, {system}"


@dataclass(frozen=True)
class RunStart:
    """Taken *before* a run. Reading git afterwards would credit the results to
    whatever was committed while the run was going.
    """

    started_at: datetime
    git_sha: str
    git_dirty: bool

    @classmethod
    def capture(cls, repo: Path = REPO_ROOT) -> Self:
        sha, dirty = git_state(repo)
        return cls(datetime.now(UTC), sha, dirty)


def build_manifest(
    start: RunStart,
    config: PipelineConfig,
    *,
    dataset: DatasetRef,
    split: str,
    tuned_on: str,
    command: str,
    split_hash: str | None = None,
    model_ids: dict[str, str] | None = None,
    indexes: dict[str, IndexMeta] | None = None,
    llm_cost_usd: float = 0.0,
    repo: Path = REPO_ROOT,
) -> RunManifest:
    end_sha, end_dirty = git_state(repo)
    # Code that changed mid-run makes the run unreportable but keeps its results:
    # failing here could throw away hours of work.
    changed = end_sha != start.git_sha or end_dirty
    config_hash = config.config_hash
    return RunManifest.model_validate(
        {
            "run_id": f"{start.started_at.astimezone(UTC):%Y%m%dT%H%M%SZ}"
            f"-{config.id}-{split}-{config_hash[:6]}",
            "git_sha": start.git_sha,
            "git_dirty": start.git_dirty or changed,
            "command": command,
            "config": config.model_dump(mode="json"),
            "config_hash": config_hash,
            "dataset": dataset,
            "split": split,
            "split_hash": split_hash,
            "tuned_on": tuned_on,
            "model_ids": model_ids or {},
            "indexes": indexes or {},
            "hardware": describe_hardware(),
            "started_at": start.started_at,
            "finished_at": datetime.now(UTC),
            "llm_cost_usd": llm_cost_usd,
        }
    )


def write_manifest(manifest: RunManifest, runs_dir: Path) -> Path:
    """Write to <runs_dir>/<run_id>/manifest.json, refusing to overwrite a past run."""
    # Dicts inside a frozen model can still be edited, so check once more before saving.
    manifest = RunManifest.model_validate(manifest.model_dump())
    run_dir = runs_dir / manifest.run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    path = run_dir / "manifest.json"
    path.write_text(manifest.model_dump_json(indent=2) + "\n")
    return path
