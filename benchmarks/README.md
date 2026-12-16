# CTXBioBench v1

This is a deterministic software regression benchmark with a small, inspectable fixture.
It measures what a context compiler returns when a source changes, the token budget
shrinks or permissions differ. No agent or proprietary model is scored.

## Reproduce

From a clean clone, create and activate a virtual environment. For the reference run
use CTXBio 0.3.0, CPython 3.14.4, CTXBudgeter 0.4.1 and Pydantic 2.14.4 without tiktoken.

```bash
python -m pip install . ctxbudgeter==0.4.1 pydantic==2.14.4
ctxbio bench --json > observed.json
python -c "import json; assert json.load(open('observed.json')) == json.load(open('benchmarks/reference.json'))"
```

To compare a compiler with the same signature, call
`ctxbio.bench.run_benchmark(compiler=my_compiler)`. It must accept the bundled ledger,
a token budget and a route, and return a CTXBio Compilation. The comparison uses the
installed CTXBudgeter token counter. Compare runs with matching backends and versions.
The JSON report includes all selected IDs, eligibility counts, token counts and failures.

## Design and reference results

[Four synthetic records](../src/ctxbio/example.json) cover a trial and a null secondary
analysis of the same cohort, a separate observation and a local synthesis. The experiment
crosses two phases, three routes and four token limits. There is no output reserve.
Each table cell reports selected records out of eligible records.

| State | Destination | 64 | 256 | 512 | 2,000 |
|---|---|---:|---:|---:|---:|
| Initial | local | 0/4 | 1/4 | 3/4 | 4/4 |
| Initial | agent | 0/3 | 1/3 | 3/3 | 3/3 |
| Initial | external | 0/0 | 0/0 | 0/0 | 0/0 |
| Retraction | local | 0/1 | 1/1 | 1/1 | 1/1 |
| Retraction | agent | 0/1 | 1/1 | 1/1 | 1/1 |
| Retraction | external | 0/0 | 0/0 | 0/0 | 0/0 |

A zero denominator means no permission, so there is no coverage ratio. In the
[archived run](reference.json), the intact agent handoff cost 477 estimated tokens (453 in 0.1.0 and 0.2.0, before each conflicting record carried its comparison counts).
At 256 tokens only the independent record fit. At 64 no complete optional record fit.

A scenario fails on an overrun, inconsistent IDs, an ineligible record, a split
conflict pair, the fixture's raw-text sentinel, a changed checked field, a missing
parent or missing full coverage at 2,000 tokens. Six separate gates require refusal
for insufficient mandatory budget, denied route and invalid source, correct propagation,
seven unchanged checkpoint cycles and preservation of the null result.

The [tests](../tests/test_standalone.py) introduce a corrupted confidence qualifier
and a compiler that returns empty output. Both must fail. The separate
[seven-handoff experiment](../examples/replay.py) grows the graph between restores.

These cases share one fixture. They are correlated tests of specific rules. They
cannot estimate recall on unseen biomedical text, sensitivity to unmarked conflicts,
privacy leakage rates on real records or the correctness of downstream conclusions.

For real papers, real notice feeds, real effect estimates and a 22,000-node scale
test, see the [real-data evaluation](real/README.md) added in 0.3.0.
