"""Seven synthetic handoffs and a source correction. No external data or network required."""

from ctxbio import Claim, Ledger, Notice, compile_scientific, example_ledger


def main() -> None:
    """Preserve a chain of claims and show the exact scope of a later hold."""
    state = example_ledger()
    parent = "synthesis"
    for day in range(1, 8):
        key = f"day-{day}"
        state = state.append(
            Claim(
                claim_id=key,
                kind="conclusion",
                statement=f"Provisional summary for day {day}",
                source_id=f"notebook/{day}",
                source_version=1,
                depends_on=(parent, "independent"),
            )
        )
        state = Ledger.restore(state.checkpoint())
        for budget in (128, 512, 2000):
            block = compile_scientific(state, token_budget=budget)
            assert block.used_tokens <= budget
            for selected in block.included:
                assert set(state.index()[selected].depends_on) <= set(block.included)
        parent = key

    changed = state.update(
        Notice(source_id="10.0000/ctxbio-demo", change="corrected", reference="synthetic-erratum")
    )
    tasks = changed.review_queue()
    remaining = compile_scientific(changed, token_budget=2000)
    assert len(tasks) == 10
    assert remaining.included == ("independent",)
    assert all(changed.index()[k] == c for k, c in state.index().items())
    print(f"{len(tasks)} records need review after seven handoffs")
    print("Still eligible:", *remaining.included)


if __name__ == "__main__":
    main()
