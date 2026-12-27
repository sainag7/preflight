"""Uses a throwaway git repository, so the real one is never touched."""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from preflight.config import PipelineConfig
from preflight.manifest import RunStart, build_manifest, git_state, write_manifest
from preflight.schemas import (
    STELLA_PASSAGES,
    STELLA_REVISION,
    STELLA_TEXT_SHA256,
    DatasetRef,
    IndexMeta,
    RunManifest,
)

CONFIG = PipelineConfig.model_validate(
    {"id": "t", "corpus": "stella", "retrievers": {"bm25": {"impl": "x", "top_k": 10}}}
)
DATASET = DatasetRef(
    name="stella", revision=STELLA_REVISION, n_passages=STELLA_PASSAGES, is_full_corpus=True
)

INDEX = IndexMeta(
    dataset=DATASET,
    impl="x",
    impl_version="1",
    hardware="test",
    built_at=datetime.now(UTC),
    build_seconds=1,
    size_bytes=1,
    git_sha="a" * 40,
    git_dirty=False,
    text_sha256=STELLA_TEXT_SHA256,
)


def git(repo: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", *identity, *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    (tmp_path / "code.py").write_text("v1")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "one", "--no-verify")
    return tmp_path


def build(start: RunStart, repo: Path, **kw: Any) -> RunManifest:
    args: dict[str, Any] = {
        "dataset": DATASET,
        "indexes": {"bm25": INDEX},
        "split": "full",
        "tuned_on": "none",
        "command": "c",
        "repo": repo,
    }
    return build_manifest(start, CONFIG, **(args | kw))


def test_a_clean_run_is_reportable(repo: Path):
    m = build(RunStart.capture(repo), repo)
    assert m.is_reportable
    assert m.run_id.endswith(f"-t-full-{m.config_hash[:6]}")


def test_a_dev_run_can_be_traced_but_not_reported(repo: Path):
    m = build(RunStart.capture(repo), repo, split="dev", split_hash="s")
    assert m.is_traceable
    assert not m.is_reportable


def test_a_commit_during_the_run_is_not_credited_with_it(repo: Path):
    start = RunStart.capture(repo)
    (repo / "code.py").write_text("v2")
    git(repo, "commit", "-qam", "two", "--no-verify")
    m = build(start, repo)
    assert m.git_sha == start.git_sha != git_state(repo)[0]
    assert m.git_dirty
    assert not m.is_traceable
    assert not m.is_reportable


def test_only_code_changes_count_as_dirty(repo: Path):
    out = repo / "results" / "runs" / "earlier"
    out.mkdir(parents=True)
    (out / "metrics.json").write_text("{}")
    assert not git_state(repo)[1]
    git(repo, "config", "status.showUntrackedFiles", "no")
    (repo / "new.py").write_text("")
    assert git_state(repo)[1]


def test_a_config_edited_after_the_run_cannot_be_saved(repo: Path, tmp_path: Path):
    m = build(RunStart.capture(repo), repo)
    m.config["retrievers"]["bm25"]["top_k"] = 99
    with pytest.raises(ValidationError, match="config_hash"):
        write_manifest(m, tmp_path / "runs")
