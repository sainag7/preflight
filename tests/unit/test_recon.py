from __future__ import annotations

import json

import pytest

from preflight.manifest import REPO_ROOT
from scripts.recon.render import DOC, render

TABLE6 = json.loads((REPO_ROOT / "results/published/stella_table6.json").read_text())["models"]


def test_recon_tables_match_results():
    text = DOC.read_text()
    assert render(text) == text, "run: uv run python -m scripts.recon.render"


@pytest.mark.parametrize("model", TABLE6)
def test_published_table_is_internally_consistent(model: str):
    """Averages, gap and overall agree to rounding, so the columns are read correctly."""
    m = TABLE6[model]
    for qtype in ("TCQ", "TAQ"):
        intents = [v for k, v in m[qtype].items() if k != "Avg"]
        assert sum(intents) / 5 == pytest.approx(m[qtype]["Avg"], abs=0.0015)
    assert m["TCQ"]["Avg"] - m["TAQ"]["Avg"] == pytest.approx(m["gap"], abs=0.0015)
    assert (m["TCQ"]["Avg"] + m["TAQ"]["Avg"]) / 2 == pytest.approx(m["overall"], abs=0.0015)
