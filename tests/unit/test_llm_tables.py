from __future__ import annotations

from scripts.llm_tables import count_replies


def _row(order: list[int] | None) -> dict:
    return {"parsed": None if order is None else {"order": order}}


def test_unusable_and_repaired_replies_are_counted_apart():
    full = list(range(20, 0, -1))
    rows = [_row(full), _row(None), _row(full[:-1]), _row([*full, 3]), _row([*full[:-1], 21])]
    assert count_replies(rows) == (1, 3)
    assert count_replies([_row(full)]) == (0, 0)
