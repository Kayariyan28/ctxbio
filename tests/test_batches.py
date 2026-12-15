import json

import pytest
from ctxbudgeter import BudgetExceededError, TokenCounter

import ctxbio
from ctxbio import Claim, IntegrityError, Ledger, Notice, Protocol, compile_scientific


def item(key, **changes):
    return Claim(
        **(
            dict(
                kind="hypothesis",
                claim_id=key,
                source_id="source/" + key,
                source_version=1,
                statement="evidence " + key,
                routes=("agent",),
                omission_risk=0,
            )
            | changes
        )
    )


def size(*claims):
    return compile_scientific(
        Ledger(claims=claims, protocol=Protocol(required_ids=tuple(c.claim_id for c in claims))),
        token_budget=5000,
        route="agent",
    ).used_tokens


def test_all_rows_even_at_zero_risk_and_exact_boundaries():
    claims = tuple(item(k) for k in "abcde")
    state = Ledger(claims=claims)
    limit = max(size(c) for c in claims)
    pages = ctxbio.compile_batches(
        state, token_budget=limit + 7, reserved_output_tokens=7, route="agent"
    )
    assert len(pages) == 5
    assert [json.loads(p.text)["claim_id"] for p in pages] == list("abcde")
    assert all(TokenCounter().count(p.text) == p.used_tokens <= limit for p in pages)
    with pytest.raises(BudgetExceededError):
        ctxbio.compile_batches(state, token_budget=limit - 1, route="agent")


def test_cross_page_dependencies_conflicts_and_mandatory_anchors():
    a, b, c, d, e = (
        item("a", required=True),
        item("b"),
        item("c", depends_on=("b",)),
        item("d", contradicts=("e",)),
        item("e"),
    )
    state = Ledger(claims=(a, b, c, d, e))
    limit = max(size(a, b, c), size(a, d, e))
    pages = ctxbio.compile_batches(state, token_budget=limit, route="agent")
    assert [p.included for p in pages] == [("a", "b", "c"), ("a", "d", "e")]
    with pytest.raises(BudgetExceededError):
        ctxbio.compile_batches(state, token_budget=size(a, b, c) - 1, route="agent")


def test_refuse_partial_review_if_any_input_is_unavailable():
    for c in [
        item("c", routes=("local",)),
        item("c", statement="someone@example.com"),
        item("c", source_integrity="retracted"),
    ]:
        with pytest.raises(IntegrityError):
            ctxbio.compile_batches(Ledger(claims=(item("a"), c)), token_budget=300, route="agent")
    with pytest.raises(ValueError):
        ctxbio.compile_batches(Ledger(claims=()), token_budget=1, reserved_output_tokens=2)
    assert ctxbio.compile_batches(Ledger(claims=()), token_budget=10) == ()


def test_mandatory_retry_history_repeated_intact():
    a = item("a", approach_id="x", result_direction="negative")
    b = item("b", kind="experiment", approach_id="x", retry_reason="different method")
    c, d = item("c"), item("d")
    state = Ledger(claims=(a, b, c, d), protocol=Protocol(required_ids=("b",)))
    pages = ctxbio.compile_batches(
        state, token_budget=max(size(a, b, c), size(a, b, d)), route="agent"
    )
    assert len(pages) == 2 and all(p.included[:2] == ("a", "b") for p in pages)
    assert all(json.loads(p.text.splitlines()[1])["prior_negative_results"] == ["a"] for p in pages)
    with pytest.raises(IntegrityError):
        ctxbio.compile_batches(
            state.update(Notice(source_id=a.source_id, change="retracted", reference="ref")),
            token_budget=2000,
            route="agent",
        )


def test_mixed_graph_coverage_and_exhaustive_refusal():
    import random

    for seed in range(20):
        rng = random.Random(seed)
        keys = [f"c{i}" for i in range(12)]
        claims = []
        for i, key in enumerate(keys):
            parents = tuple(rng.sample(keys[:i], rng.randint(0, min(2, i))))
            peers = (keys[i - 1],) if i and rng.random() < 0.15 else ()
            claims.append(item(key, depends_on=parents, contradicts=peers))
        rng.shuffle(claims)
        state = Ledger(claims=tuple(claims))
        index = state.index()
        for cap in (300, 900, 4096):
            try:
                pages = ctxbio.compile_batches(
                    state, token_budget=cap, reserved_output_tokens=32, route="agent"
                )
            except BudgetExceededError:
                assert cap != 4096
                continue
            assert {k for page in pages for k in page.included} == set(keys)
            for page in pages:
                assert page.used_tokens <= cap - 32
                assert [json.loads(line)["claim_id"] for line in page.text.splitlines()] == list(
                    page.included
                )
                for k in page.included:
                    assert set(index[k].depends_on) <= set(page.included[: page.included.index(k)])
                for c in claims:
                    for peer in c.contradicts:
                        assert (c.claim_id in page.included) == (peer in page.included)
