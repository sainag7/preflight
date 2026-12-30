"""Shared by the scripts whose results depend on an LLM: saved replies first, then a price."""

from __future__ import annotations

from preflight.llm.budget import Budget
from preflight.llm.client import AnthropicClient
from preflight.llm.estimate import DryRun
from preflight.llm.record import FILE, RecordedClient, load_replies
from preflight.paths import REPO_ROOT, RUNS_DIR

TUNING_DIR = REPO_ROOT / "results" / "tuning"


def open_client(*, confirm_spend: bool) -> tuple[RecordedClient, DryRun]:
    """A client that repeats saved replies. Missing ones are bought only with `confirm_spend`;
    otherwise the `DryRun` counts them, and its count is 0 if nothing was missing.
    """
    dry = DryRun()
    files = [*sorted(TUNING_DIR.glob(f"*{FILE}")), *sorted(RUNS_DIR.glob(f"*/{FILE}"))]
    make = AnthropicClient.from_env if confirm_spend else lambda: dry
    return RecordedClient(make, load_replies(files)), dry


def print_price(dry: DryRun) -> None:
    budget = Budget.from_env()
    print(
        f"{dry.calls} calls, likely ${dry.likely_usd:.2f}, at most ${dry.most_usd:.2f} if no call "
        f"has to be repeated\n${budget.cap_usd - budget.spent():.2f} left of the "
        f"${budget.cap_usd:.2f} cap\nNothing was sent. Add --confirm-spend to go on."
    )
