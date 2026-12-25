"""The fixture corpus runs through a config-built pipeline and leaves a valid manifest."""

from __future__ import annotations

import socket
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pytest_socket import SocketBlockedError

from preflight.config import PipelineConfig
from preflight.manifest import REPO_ROOT, build_manifest, write_manifest
from preflight.retrieve.pipeline import Pipeline
from preflight.schemas import DatasetRef, Passage, Query, RunManifest
from tests.fakes import OverlapRetriever


def test_fixture_run_writes_a_valid_manifest(
    passages: list[Passage], queries: list[Query], qrels: dict[str, str], tmp_path: Path
):
    config = PipelineConfig.from_yaml(REPO_ROOT / "configs" / "fixture.yaml")
    pipe = Pipeline(config, {"overlap": OverlapRetriever(passages)})

    started = datetime.now(UTC)
    results = {q.query_id: pipe.run(q) for q in queries}
    manifest = build_manifest(
        config,
        dataset=DatasetRef(
            name="stella_mini",
            revision="fixture-v1",
            n_passages=len(passages),
            is_full_corpus=False,
        ),
        split="fixture",
        tuned_on="none",
        command="pytest",
        started_at=started,
        finished_at=datetime.now(UTC),
    )

    assert results.keys() == qrels.keys()
    for q in queries:
        if q.qtype == "TCQ":
            assert results[q.query_id].candidates[0].passage_id == qrels[q.query_id]

    path = write_manifest(manifest, tmp_path)
    assert RunManifest.model_validate_json(path.read_text()) == manifest
    assert not manifest.is_reportable
    with pytest.raises(FileExistsError):
        write_manifest(manifest, tmp_path)


def test_every_committed_manifest_is_valid():
    for path in (REPO_ROOT / "results" / "runs").glob("*/manifest.json"):
        assert RunManifest.model_validate_json(path.read_text()).run_id == path.parent.name


def test_the_network_is_blocked_in_tests():
    with pytest.raises(SocketBlockedError):
        socket.socket()
