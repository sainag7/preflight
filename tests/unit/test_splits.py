from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import pytest
from pydantic import ValidationError

from preflight.eval.splits import Split, check_split, load_split, make_split
from preflight.schemas import Query
from scripts.make_split import balance_table, save_split

INTENTS = ["anomaly", "comparison", "definition", "numerical", "procedure"]


def stella_like() -> list[Query]:
    """500 passages, 100 per intent, with document sizes shaped like STELLA's."""
    sizes = [14, 6, 6, 5, 5, 5, 4] + [3] * 9 + [2] * 35
    sizes += [1] * (500 - sum(sizes))
    intents = INTENTS * 100
    random.Random(7).shuffle(intents)
    out = []
    for doc, size in enumerate(sizes):
        for n in range(size):
            intent = intents.pop()
            for qtype in ("TCQ", "TAQ"):
                out.append(
                    Query(
                        query_id=f"{qtype}_{doc}_{n}",
                        text="t",
                        qtype=qtype,
                        intent=intent,
                        group_id=f"cat/{doc}_{n}.txt",
                        source_doc_id=f"cat/{doc}",
                    )
                )
    return out


QUERIES = stella_like()


@pytest.mark.parametrize("seed", range(5))
def test_every_intent_is_close_to_the_target_and_documents_stay_whole(seed: int):
    split = make_split(QUERIES, seed=seed)
    check_split(split, QUERIES)
    dev = set(split.dev)
    per_intent = Counter(q.intent for q in QUERIES if q.query_id in dev)
    # The target is 60 of 200; one passage is two queries.
    assert all(abs(per_intent[i] - 60) <= 4 for i in INTENTS)
    sides = defaultdict(set)
    for q in QUERIES:
        sides[q.source_doc_id].add(q.query_id in dev)
    assert all(len(s) == 1 for s in sides.values())


def test_multi_passage_documents_are_shared_out_too():
    dev = set(make_split(QUERIES).dev)
    passages = Counter(q.source_doc_id for q in QUERIES if q.qtype == "TCQ")
    large = {d for d, n in passages.items() if n > 1}
    in_dev = {q.source_doc_id for q in QUERIES if q.query_id in dev} & large
    assert 0.15 < len(in_dev) / len(large) < 0.45


def test_input_order_does_not_matter_but_the_seed_does():
    shuffled = QUERIES[:]
    random.Random(1).shuffle(shuffled)
    assert make_split(shuffled) == make_split(QUERIES)
    assert make_split(QUERIES, seed=1).hash != make_split(QUERIES).hash


def test_the_dev_fraction_is_respected():
    assert len(make_split(QUERIES, dev_fraction=0.5).dev) == pytest.approx(500, abs=10)
    with pytest.raises(ValueError, match="dev_fraction"):
        make_split(QUERIES, dev_fraction=1.0)


def test_queries_that_cannot_be_split_safely_are_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        make_split([*QUERIES, QUERIES[0]])
    for field in ("source_doc_id", "intent"):
        with pytest.raises(ValueError, match="needs a source_doc_id and an intent"):
            make_split([QUERIES[0].model_copy(update={field: None}), *QUERIES[1:]])


def test_the_hash_follows_membership_only(tmp_path: Path):
    split = Split(seed=0, dev=("a", "b"), test=("c", "d"))
    path = tmp_path / "split.json"
    path.write_text(json.dumps({"test": ["d", "c"], "dev": ["b", "a"], "seed": 0}, indent=7))
    assert load_split(path).hash == split.hash
    assert Split(seed=0, dev=("a",), test=("b", "c", "d")).hash != split.hash
    # Same IDs, sides exchanged.
    assert Split(seed=0, dev=("c", "d"), test=("a", "b")).hash != split.hash


@pytest.mark.parametrize(
    ("dev", "test", "message"),
    [
        (["a", "b"], ["b", "c"], "both dev and test"),
        (["a", "a"], ["b"], "listed twice"),
        ([], ["b"], "at least 1"),
    ],
)
def test_a_broken_split_file_does_not_load(
    dev: list[str], test: list[str], message: str, tmp_path: Path
):
    path = tmp_path / "split.json"
    path.write_text(json.dumps({"version": "v1", "seed": 0, "dev": dev, "test": test}))
    with pytest.raises(ValidationError, match=message):
        load_split(path)


def test_check_split_catches_a_hand_edited_file():
    split = make_split(QUERIES)
    # Every document has at least a TCQ and a TAQ, so moving one query divides it.
    divided = Split(seed=0, dev=split.dev[1:], test=(*split.test, split.dev[0]))
    with pytest.raises(ValueError, match="both sides"):
        check_split(divided, QUERIES)
    with pytest.raises(ValueError, match="exactly"):
        check_split(split, QUERIES[1:])


def test_saving_never_replaces_a_different_split(tmp_path: Path):
    path = tmp_path / "splits" / "s.json"
    split = make_split(QUERIES)
    save_split(split, path)
    save_split(split, path)
    assert load_split(path) == split
    with pytest.raises(FileExistsError):
        save_split(make_split(QUERIES, seed=1), path)
    assert load_split(path) == split


def test_the_balance_table_counts_each_side():
    queries = [q for q in QUERIES if q.source_doc_id in ("cat/498", "cat/300", "cat/301")]
    docs = sorted({q.source_doc_id or "" for q in queries})
    dev = tuple(q.query_id for q in queries if q.source_doc_id == docs[0])
    rest = tuple(q.query_id for q in queries if q.source_doc_id != docs[0])
    row = balance_table(Split(seed=0, dev=dev, test=rest), queries).splitlines()[2]
    n = len(docs) - 1
    assert row == f"| All | 2 | {2 * n} | {1 / (n + 1):.1%} | 1 | {n} | 1 | {n} |"
