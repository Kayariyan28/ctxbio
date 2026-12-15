"""Check preservation of published effect estimates under a finite context window."""

import csv
import json
import random
import statistics as stats
import sys
from pathlib import Path

from ctxbudgeter import BudgetExceededError, TokenCounter

import ctxbio
from ctxbio import Claim, Ledger, Population, Protocol, compile_scientific

MODEL = "gpt-4o"
BUDGETS = (512, 1024, 2048, 4096, 8192)


def claim(r):
    grade = ["", "elementary", "middle", "high school", "college"][int(r["grade"])]
    return Claim(
        claim_id="study-" + r["id"].zfill(2),
        source_id="metadat/dat.bangertdrowns2004/" + r["id"],
        source_version=1,
        population=Population(description=grade + " / " + r["subject"], sample_size=int(r["ni"])),
        study_design="writing-to-learn comparison",
        intervention="writing-to-learn",
        outcome="academic achievement",
        effect_size="SMD " + r["yi"],
        uncertainty="sampling variance " + r["vi"],
        routes=("agent",),
        statement=r["author"] + " (" + r["year"] + ")",
    )


def mean(rows):
    return sum(y / v for y, v in rows) / sum(1 / v for _, v in rows)


def main(path):
    with open(path, encoding="utf-8", newline="") as f:
        records = list(csv.DictReader(f))
    state = Ledger(claims=tuple(map(claim, records)))
    reference = {
        c.claim_id: (float(r["yi"]), float(r["vi"]))
        for c, r in zip(state.claims, records, strict=True)
    }
    assert len(reference) == 48
    target = mean(reference.values())
    assert abs(target - 0.1656263592089) < 1e-12  # Independent R weighted.mean on the .rda
    original = {c.claim_id: c for c in state.claims}

    def select(s, budget):
        return compile_scientific(s, token_budget=budget, model=MODEL, route="agent")

    counter = TokenCounter(MODEL)
    if counter.backend == "tiktoken":
        import tiktoken

        encoder = tiktoken.get_encoding("o200k_base")

        def count(text):
            return len(encoder.encode_ordinary(text))
    else:
        count = counter.count
    full = Ledger(claims=state.claims, protocol=Protocol(required_ids=tuple(reference)))
    result = select(full, 100000)
    lines = dict(zip(result.included, result.text.splitlines(), strict=True))
    assert set(lines) == set(reference)

    def decode(text):
        extracted = {}
        for line in text.splitlines():
            r = json.loads(line)
            key = r["claim_id"]
            assert key not in extracted
            assert r["population"] == original[key].population.model_dump(exclude_none=True)
            assert r["source_id"] == original[key].source_id
            assert r["statement"] == original[key].statement
            value = float(r["effect_size"].split()[-1]), float(r["uncertainty"].split()[-1])
            assert value == reference[key]
            extracted[key] = value
        return extracted

    def pack(order, budget):
        # Whole-row first fit, with exactly the same serialization and token counter.
        text = ""
        for k in order:
            new = (text + "\n" if text else "") + lines[k]
            if count(new) <= budget:
                text = new
        return text

    def score(text):
        sample = decode(text)
        estimate = mean(sample.values())
        return {
            "n": len(sample),
            "estimate": round(estimate, 6),
            "abs_error": round(abs(estimate - target), 6),
            "tokens": count(text),
        }

    report = {"counter": counter.backend, "full": score(result.text), "budgets": {}}
    for budget in BUDGETS:
        selected = select(state, budget)
        assert count(selected.text) == selected.used_tokens <= budget
        random_errors = []
        keys = list(reference)
        for seed in range(100):
            shuffled = random.Random(seed).sample(keys, len(keys))
            random_errors.append(score(pack(shuffled, budget))["abs_error"])
        row = {
            "selected": score(selected.text),
            "ordered": score(pack(keys, budget)),
            "median_random_error": round(stats.median(random_errors), 7),
        }
        try:
            assert decode(select(full, budget).text) == reference
            row["required"] = "complete"
        except BudgetExceededError:
            assert budget < result.used_tokens
            row["required"] = "refused"
        if hasattr(ctxbio, "compile_batches"):
            pages = ctxbio.compile_batches(state, token_budget=budget, model=MODEL, route="agent")
            merged = {}
            for page in pages:
                assert page.used_tokens == count(page.text) <= budget
                values = decode(page.text)
                assert not set(merged).intersection(values)
                merged.update(values)
            assert merged == reference
            row["exhaustive"] = {
                "calls": len(pages),
                "total_tokens": sum(p.used_tokens for p in pages),
                "n": len(merged),
                "estimate": round(mean(merged.values()), 6),
            }
        report["budgets"][budget] = row
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
