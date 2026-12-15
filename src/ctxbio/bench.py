"""CTXBioBench v1. Synthetic regression cases with independent expected outcomes."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from ctxbudgeter import BudgetExceededError, TokenCounter

from .compiler import Compilation, IntegrityError, compile_scientific
from .io import example_ledger
from .ledger import Ledger
from .schema import Protocol, Route

Compiler = Callable[..., Compilation]
BUDGETS = (64, 256, 512, 2000)
ROUTES: tuple[Route, ...] = ("local", "agent", "external")
PAIR = {"trial", "secondary"}


def run_benchmark(compiler: Compiler = compile_scientific) -> dict[str, Any]:
    """Measure coverage separately from safety so empty output cannot pass the suite."""
    state = example_ledger()
    revised = example_ledger(retracted=True)
    counter = TokenCounter()
    cases: list[dict[str, Any]] = []
    for phase, ledger in (("initial", state), ("retracted", revised)):
        for route in ROUTES:
            expected = {"independent"} if phase == "retracted" else set(state.index())
            if route == "agent":
                expected.discard("synthesis")
            elif route == "external":
                expected.clear()
            for budget in BUDGETS:
                result = compiler(ledger, token_budget=budget, route=route)
                rows = [json.loads(line) for line in result.text.splitlines()]
                ids = {row["claim_id"] for row in rows}
                checks = {
                    "budget": counter.count(result.text) == result.used_tokens <= budget,
                    "eligible": ids <= expected,
                    "audit": len(rows) == len(ids) and ids == set(result.included),
                    "pair": not ids.intersection(PAIR) or PAIR <= ids,
                    "no_raw": "archived source" not in result.text,
                    "full_coverage": budget != max(BUDGETS) or ids == expected,
                }
                for row in rows:
                    key = row["claim_id"]
                    if key not in ledger.index():
                        checks["known_record"] = False
                        continue
                    claim = ledger.index()[key]
                    data = claim.model_dump(mode="json", exclude_none=True)
                    keys = {
                        "claim_id",
                        "source_id",
                        "source_version",
                        "study_design",
                        "population",
                        "effect_size",
                        "uncertainty",
                        "limitations",
                        "inference",
                        "follow_up",
                        "result_direction",
                        "cohort_id",
                        "outcome",
                        "intervention",
                        "depends_on",
                        "evidence_status",
                        "source_integrity",
                        "statement",
                        "method",
                        "comparator",
                    }
                    checks[key + "_fields"] = all(row.get(k) == data[k] for k in keys & data.keys())
                    checks[key + "_support"] = set(claim.depends_on) <= ids
                    if key in PAIR:
                        checks[key + "_conflict"] = set(
                            row.get("conflicting_claims", [])
                        ) == PAIR - {key}
                cases.append(
                    {
                        "phase": phase,
                        "route": route,
                        "budget": budget,
                        "tokens": result.used_tokens,
                        "included": sorted(ids),
                        "eligible": len(expected),
                        "failures": sorted(k for k, v in checks.items() if not v),
                    }
                )

    required = Protocol(required_ids=("trial",))
    baseline = Ledger(claims=state.claims, protocol=required)
    held = baseline.update(*revised.notices)
    gates: dict[str, bool] = {}
    for name, sample, destination, cap, error in (
        ("insufficient_budget", baseline, "local", 1, BudgetExceededError),
        ("unauthorized", baseline, "external", 2000, IntegrityError),
        ("invalidated", held, "local", 2000, IntegrityError),
    ):
        try:
            compiler(sample, token_budget=cap, route=destination)
        except (IntegrityError, BudgetExceededError) as exc:
            gates[name] = isinstance(exc, error)
        else:
            gates[name] = False

    tasks = revised.review_queue()
    gates["propagation"] = {t.claim_id for t in tasks} == {
        "trial",
        "secondary",
        "synthesis",
    } and any(t.claim_id == "synthesis" and t.unaffected_inputs == ("independent",) for t in tasks)
    replay = state
    for _ in range(7):
        replay = Ledger.restore(replay.checkpoint())
    gates["replay"] = replay == state and compiler(replay, token_budget=2000) == compiler(
        state, token_budget=2000
    )
    gates["negative_history"] = tuple(c.claim_id for c in replay.negatives()) == ("secondary",)
    return {
        "benchmark": "CTXBioBench/1",
        "tokenizer": counter.backend,
        "passed": all(gates.values()) and all(not case["failures"] for case in cases),
        "cases": cases,
        "gates": gates,
    }
