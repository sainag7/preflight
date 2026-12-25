"""Save Table 6 of the STELLA paper exactly as printed.

Usage: curl -sL https://arxiv.org/html/2601.03496v1 | python scripts/recon/extract_stella_table6.py
"""

from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

INTENTS = ["Anom", "Comp", "Def", "Num", "Proc", "Avg"]
OUT = Path(__file__).resolve().parents[2] / "results" / "published" / "stella_table6.json"


def cell_text(cell: str) -> str:
    cell = re.sub(r"<annotation.*?</annotation>", "", cell, flags=re.S)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", cell))).strip()


page = sys.stdin.read()
figures = re.findall(r"<figure[^>]*ltx_table[^>]*>.*?</figure>", page, flags=re.S)
table = next(f for f in figures if "Table 6" in f)
rows = {}
for tr in re.findall(r"<tr.*?</tr>", table, flags=re.S):
    cells = [cell_text(c) for c in re.findall(r"<t[dh].*?</t[dh]>", tr, flags=re.S)]
    if len(cells) == 15 and re.fullmatch(r"0\.\d+", cells[1]):
        v = [float(c) for c in cells[1:]]
        rows[cells[0]] = {
            "overall": v[0],
            "gap": v[1],
            "TCQ": dict(zip(INTENTS, v[2:8], strict=True)),
            "TAQ": dict(zip(INTENTS, v[8:14], strict=True)),
        }
source = "https://arxiv.org/html/2601.03496v1, Table 6 (English nDCG@10)"
OUT.write_text(json.dumps({"source": source, "metric": "nDCG@10", "models": rows}, indent=2) + "\n")
print(len(rows), "models")
