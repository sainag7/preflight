"""Field values the indexing rule depends on, from one page of live NTRS records."""

from __future__ import annotations

import collections
import json
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

URL = "https://ntrs.nasa.gov/api/citations/search?q=avionics&page.size=100"
FIELDS = [
    "distribution",
    "disseminated",
    "sensitiveInformation",
    "exportControl.isExportControl",
    "exportControl.ear",
    "exportControl.itar",
    "copyright.determinationType",
    "copyright.containsThirdPartyMaterial",
    "copyright.thirdPartyContentCondition",
    "copyright.belongsToUsGov",
]
OUT = Path(__file__).resolve().parents[2] / "results" / "recon" / "ntrs_sample.json"


def value(record: Any, path: str) -> str:
    for key in path.split("."):
        record = record.get(key, "<missing>") if isinstance(record, dict) else "<missing>"
    return str(record)


with urllib.request.urlopen(URL, timeout=30) as response:
    records = json.load(response)["results"]
report = {
    "url": URL,
    "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
    "records": len(records),
    "values": {
        f: dict(collections.Counter(value(r, f) for r in records).most_common()) for f in FIELDS
    },
}
OUT.write_text(json.dumps(report, indent=2) + "\n")
print(json.dumps(report["values"]))
