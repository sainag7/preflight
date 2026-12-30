from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from preflight.config import FusionConfig, ModelConfig
from preflight.eval.splits import make_split
from preflight.interfaces import BatchRewriter, QueryRewriter
from preflight.llm.budget import Budget
from preflight.retrieve import factory
from preflight.retrieve.fusion import make_fuser
from preflight.retrieve.listwise import SYSTEM
from preflight.retrieve.pipeline import Pipeline
from preflight.retrieve.rewrite import PROMPTS, SCHEMA, LLMRewriter
from preflight.schemas import Candidate, Passage, Query
from scripts import llm_replies, tune_rewrite
from scripts.tune_rewrite import choose, rewrite_config
from tests.fakes import OverlapRetriever, ScriptedLLM, reply
from tests.unit.test_factory import FakeBM25

MODEL = ModelConfig(name="m", max_tokens=50, effort="low")
HASHES = {"terms": "917ba01d9b5d", "hyde": "aea738aabe8e", "listwise": "f291c6e831f4"}


def _rewriter(*replies: object, method: str = "terms") -> tuple[LLMRewriter, ScriptedLLM]:
    llm = ScriptedLLM(m=replies)
    return LLMRewriter(llm, MODEL, method), llm


@pytest.mark.parametrize("method", sorted(PROMPTS))
def test_the_question_is_sent_with_its_methods_prompt(method: str, queries: list[Query]):
    rewriter, llm = _rewriter(reply({"query": " ascent vehicle "}), method=method)
    assert isinstance(rewriter, QueryRewriter)
    assert isinstance(rewriter, BatchRewriter)
    assert rewriter.rewrite(queries[0]) == ["ascent vehicle"]
    (call,) = llm.calls
    assert (call["prompt"], call["system"]) == (queries[0].text, PROMPTS[method])
    assert call["schema"] == SCHEMA
    assert (call["max_tokens"], call["params"]) == (50, {"output_config": {"effort": "low"}})


@pytest.mark.parametrize("bad", [reply(None, "refusal"), reply(None, "max_tokens")])
def test_an_unusable_reply_gives_no_rewrite(bad: object, queries: list[Query]):
    assert _rewriter(bad)[0].rewrite(queries[0]) == []
    assert _rewriter(reply({"query": "  "}))[0].rewrite(queries[0]) == []


def test_an_unknown_method_is_refused():
    with pytest.raises(ValueError, match="other"):
        _rewriter(reply(None), method="other")


def test_a_batch_keeps_the_order_of_its_queries(queries: list[Query]):
    class Echo(ScriptedLLM):
        def complete(self, *, model: str, prompt: str, **rest: object):
            return reply({"query": prompt.upper()})

    rewriter = LLMRewriter(Echo(), MODEL, "terms")
    assert rewriter.rewrite_batch(queries) == [[q.text.upper()] for q in queries]


def _candidates(*ids: str) -> list[Candidate]:
    return [Candidate(passage_id=p, score=float(len(ids) - i)) for i, p in enumerate(ids)]


@pytest.mark.parametrize(
    ("method", "extra"), [("normalized_avg", {}), ("rrf", {"k": 60})], ids=["avg", "rrf"]
)
def test_the_rewrites_share_decides_who_wins(method: str, extra: dict[str, int]):
    lists = {"bm25": _candidates("a", "b"), "bm25@rw1": _candidates("b", "a")}

    def top(share: float) -> str:
        params = {"weights": {"bm25": 1.0}, "rewrite_share": share} | extra
        return (
            make_fuser(FusionConfig(method=method, top_k=5, params=params))
            .fuse(lists, 1)[0]
            .passage_id
        )

    assert (top(0.3), top(0.7)) == ("a", "b")


def test_several_rewrites_split_the_share_and_a_missing_one_changes_nothing():
    fuser = make_fuser(
        FusionConfig(
            method="normalized_avg",
            top_k=5,
            params={"weights": {"bm25": 1.0}, "rewrite_share": 0.6},
        )
    )
    both = {
        name: _candidates(pid)
        for name, pid in zip(("bm25", "bm25@rw1", "bm25@rw2"), "abc", strict=True)
    }
    scores = {c.passage_id: c.score for c in fuser.fuse(both, 5)}
    assert scores == pytest.approx({"a": 0.4, "b": 0.3, "c": 0.3})
    # The question alone, or the rewrite alone, counts in full, even at a share of 0 or 1.
    everything = make_fuser(
        FusionConfig(
            method="normalized_avg",
            top_k=5,
            params={"weights": {"bm25": 1.0}, "rewrite_share": 1.0},
        )
    )
    assert everything.fuse({"bm25": _candidates("a")}, 5)[0].score == 1.0
    assert everything.fuse({"bm25@rw1": _candidates("a")}, 5)[0].score == 1.0


@pytest.mark.parametrize("share", [-0.1, 1.1])
def test_a_share_outside_0_to_1_is_refused(share: float):
    params = {"weights": {"bm25": 1.0}, "rewrite_share": share}
    with pytest.raises(ValueError, match="rewrite_share"):
        make_fuser(FusionConfig(method="normalized_avg", top_k=5, params=params))


def test_the_smallest_share_close_to_the_best_is_chosen():
    rows = [
        {"method": "terms", "tenths": 1, "ndcg_at_10": 0.890},
        {"method": "terms", "tenths": 3, "ndcg_at_10": 0.896},
        {"method": "hyde", "tenths": 3, "ndcg_at_10": 0.897},
        {"method": "hyde", "tenths": 9, "ndcg_at_10": 0.900},
    ]
    assert choose(rows) == rows[2]


def test_tuning_runs_the_config_it_reports(passages: list[Passage], queries: list[Query]):
    config = rewrite_config("hyde", 4)
    assert config.rewrite
    assert config.fusion
    assert config.fusion.params["rewrite_share"] == 0.4
    llm = ScriptedLLM(**{"claude-haiku-5-5": [reply({"query": passages[0].text})]})
    retriever = OverlapRetriever(passages)
    pipeline = Pipeline(
        config,
        {"bm25": retriever},
        fuser=make_fuser(config.fusion),
        rewriter=factory.make_rewriter(config.rewrite, llm),
    )
    pipeline.run_batch(queries)
    assert len(llm.calls) == len(queries)
    assert len(retriever.seen) == 2 * len(queries)


def test_tuning_without_consent_only_prints_a_price(
    queries: list[Query],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    split = make_split(queries, dev_fraction=0.4)
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(llm_replies.Budget, "from_env", lambda: Budget(1.0, ledger))
    monkeypatch.setattr(llm_replies, "TUNING_DIR", tmp_path)
    monkeypatch.setattr(llm_replies, "RUNS_DIR", tmp_path)
    monkeypatch.setattr(tune_rewrite, "OUT", tmp_path / "out.json")
    monkeypatch.setattr(tune_rewrite, "verify_files", lambda *_: None)
    monkeypatch.setattr(tune_rewrite, "load_split", lambda _: split)
    monkeypatch.setattr(tune_rewrite, "load_queries", lambda: queries)

    def never(*_: object) -> None:
        raise AssertionError("searched without replies")

    monkeypatch.setattr(tune_rewrite, "make_retriever", never)
    monkeypatch.setattr(llm_replies.AnthropicClient, "from_env", never)
    assert tune_rewrite.main([]) == 0
    printed = capsys.readouterr().out
    # Two methods for each dev query, and no test query.
    assert f"{2 * len(split.dev)} calls" in printed
    assert "Nothing was sent" in printed
    assert not (tmp_path / "out.json").exists()


def test_prompts_are_the_ones_that_were_scored():
    """The committed scores belong to these exact words. New words need a new plan and runs."""
    texts = PROMPTS | {"listwise": SYSTEM}
    assert {k: hashlib.sha256(v.encode()).hexdigest()[:12] for k, v in texts.items()} == HASHES


def test_the_factory_builds_a_rewriting_system(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(factory, "BM25Retriever", FakeBM25)
    config = rewrite_config("hyde", 4)
    assert factory.model_ids(config) == {"rewrite": "claude-haiku-5-5"}
    with pytest.raises(ValueError, match="calls an LLM"):
        factory.build_pipeline(config, Path("/ix"))
    pipeline, _ = factory.build_pipeline(config, Path("/ix"), ScriptedLLM())
    assert isinstance(pipeline._rewriter, LLMRewriter)
    assert pipeline._rewriter._method == "hyde"


def test_the_share_counts_only_the_same_retrievers_lists():
    params = {"weights": {"bm25": 1.0, "dense": 1.0}, "rewrite_share": 0.4}
    fuser = make_fuser(FusionConfig(method="normalized_avg", top_k=5, params=params))
    lists = {"bm25": "a", "bm25@rw1": "b", "dense": "c", "dense@rw1": "d"}
    found = fuser.fuse({name: _candidates(pid) for name, pid in lists.items()}, 5)
    scores = {c.passage_id: c.score for c in found}
    assert scores == pytest.approx({"a": 0.3, "b": 0.2, "c": 0.3, "d": 0.2})
