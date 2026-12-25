"""Builds the run manifest that every reported number must trace back to. Lead-owned."""

from __future__ import annotations

import platform
import subprocess
from datetime import datetime
from pathlib import Path

from preflight.config import PipelineConfig
from preflight.schemas import DatasetRef, RunManifest

REPO_ROOT = Path(__file__).resolve().parents[2]


def git_state(repo: Path = REPO_ROOT) -> tuple[str, bool]:
    """Return (commit sha, has uncommitted changes)."""

    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)
        return done.stdout.strip()

    return git("rev-parse", "HEAD"), bool(git("status", "--porcelain"))


def build_manifest(
    config: PipelineConfig,
    *,
    dataset: DatasetRef,
    split: str,
    tuned_on: str,
    command: str,
    started_at: datetime,
    finished_at: datetime,
    split_hash: str | None = None,
    model_ids: dict[str, str] | None = None,
    llm_cost_usd: float = 0.0,
) -> RunManifest:
    sha, dirty = git_state()
    return RunManifest.model_validate(
        {
            "run_id": f"{started_at:%Y%m%dT%H%M%SZ}-{config.id}-{split}",
            "git_sha": sha,
            "git_dirty": dirty,
            "command": command,
            "config": config.model_dump(mode="json"),
            "config_hash": config.config_hash,
            "dataset": dataset,
            "split": split,
            "split_hash": split_hash,
            "tuned_on": tuned_on,
            "model_ids": model_ids or {},
            "hardware": f"{platform.system()} {platform.machine()} ({platform.processor()})",
            "started_at": started_at,
            "finished_at": finished_at,
            "llm_cost_usd": llm_cost_usd,
        }
    )


def write_manifest(manifest: RunManifest, runs_dir: Path) -> Path:
    """Write to <runs_dir>/<run_id>/manifest.json, refusing to overwrite a past run."""
    run_dir = runs_dir / manifest.run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    path = run_dir / "manifest.json"
    path.write_text(manifest.model_dump_json(indent=2) + "\n")
    return path
