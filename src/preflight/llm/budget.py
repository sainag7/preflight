"""A hard cap on paid LLM calls, checked before each call and remembered between runs.

Before a call, the most it could cost is reserved in a ledger file. Afterwards the real cost
replaces the reservation. If the real cost is unknown, because of a crash, a timeout or a server
error, the reservation stays. So the total errs on the high side, as long as `PRICES` is right.
"""

from __future__ import annotations

import fcntl
import json
import math
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Self

from preflight.paths import DATA_DIR, REPO_ROOT

CAP_VARIABLE = "PREFLIGHT_LLM_BUDGET_USD"


class BudgetExceeded(RuntimeError):
    pass


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens."""

    input: float
    output: float
    # Haiku charges more for the whole request when its prompt passes 100,000 tokens.
    long_input: float | None = None
    long_output: float | None = None

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        per_input, per_output = self.input, self.output
        if self.long_input is not None and self.long_output is not None and input_tokens > 100_000:
            per_input, per_output = self.long_input, self.long_output
        return (input_tokens * per_input + output_tokens * per_output) / 1e6


# https://platform.claude.com/docs/en/about-claude/pricing, read on 2026-12-27.
PRICES = {
    "claude-haiku-5-5": Price(0.10, 0.50, long_input=0.50, long_output=2.50),
    "claude-sonnet-5-6": Price(2.0, 10.0),
    "claude-opus-5-6": Price(4.0, 20.0),
}


class Budget:
    def __init__(self, cap_usd: float, ledger: Path) -> None:
        if not (math.isfinite(cap_usd) and cap_usd >= 0):
            raise ValueError(f"the cap must be zero or more, got {cap_usd}")
        self.cap_usd = cap_usd
        self._ledger = ledger

    @classmethod
    def from_env(cls) -> Self:
        """The cap covers everything ever spent, not one run. Unset means nothing is allowed."""
        # A worktree has its own data folder. A second, empty ledger there would reset the cap.
        if (REPO_ROOT / ".git").is_file() and "PREFLIGHT_DATA_DIR" not in os.environ:
            raise RuntimeError("in a git worktree, set PREFLIGHT_DATA_DIR to the shared folder")
        return cls(float(os.environ.get(CAP_VARIABLE) or 0), DATA_DIR / "llm" / "ledger.jsonl")

    def spent(self) -> float:
        with self._locked() as f:
            return _total(f)

    def reserve(self, most_usd: float) -> str:
        """Set money aside, or raise if the call could pass the cap. Returns a receipt."""
        _check(most_usd)
        with self._locked() as f:
            spent = _total(f)
            if spent + most_usd > self.cap_usd:
                raise BudgetExceeded(
                    f"this call could cost ${most_usd:.4f}; ${spent:.4f} of the "
                    f"${self.cap_usd:.2f} cap ({CAP_VARIABLE}) is already used"
                )
            receipt = uuid.uuid4().hex
            _append(f, receipt, most_usd, "reserved")
            return receipt

    def settle(self, receipt: str, actual_usd: float) -> None:
        """Replace a reservation with the real cost. Raises if it was more than reserved."""
        _check(actual_usd)
        with self._locked() as f:
            reserved = _entries(f)[receipt]
            _append(f, receipt, actual_usd, "settled")
        # Recorded first, then reported: a wrong price or ceiling must stop the run, not hide.
        if actual_usd > reserved:
            raise BudgetExceeded(
                f"a call cost ${actual_usd:.4f} but only ${reserved:.4f} was reserved"
            )

    @contextmanager
    def _locked(self) -> Iterator[IO[str]]:
        # The lock makes "read the total, then add to it" one step across processes.
        self._ledger.parent.mkdir(parents=True, exist_ok=True)
        with self._ledger.open("a+", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield f


def _check(usd: float) -> None:
    # NaN compares false with everything, so one in the ledger would switch the cap off.
    if not (math.isfinite(usd) and usd >= 0):
        raise ValueError(f"an amount must be zero or more, got {usd}")


def _total(f: IO[str]) -> float:
    return sum(_entries(f).values())


def _entries(f: IO[str]) -> dict[str, float]:
    """The latest amount for each receipt."""
    f.seek(0)
    latest: dict[str, float] = {}
    for line in f:
        entry = json.loads(line)
        latest[entry["receipt"]] = entry["usd"]
    return latest


def _append(f: IO[str], receipt: str, usd: float, state: str) -> None:
    f.write(json.dumps({"receipt": receipt, "usd": usd, "state": state}) + "\n")
    f.flush()
