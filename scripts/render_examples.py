"""Saves the results of the example questions, which the website shows without asking the server.

    uv run --extra bench --extra product python -m scripts.render_examples

Run it again when the collection, the search settings or the examples change.
"""

from __future__ import annotations

import json
import re

from preflight.api.main import CONFIG
from preflight.api.service import SearchService
from preflight.paths import REPO_ROOT

WEB = REPO_ROOT / "web"
OUT = WEB / "data" / "examples.json"


def questions() -> list[str]:
    """The website holds the list, because it shows it."""
    text = (WEB / "lib" / "examples.ts").read_text()
    block = re.search(r"EXAMPLES = \[(.*?)\];", text, re.DOTALL)
    assert block
    return re.findall(r'"([^"]+)"', block[1])


def main() -> None:
    service = SearchService.load(CONFIG)
    found = [service.search(q, 10).model_dump(mode="json") for q in questions()]
    OUT.write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
