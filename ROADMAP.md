# Roadmap

The project maintains scientific context separately from CTXBudgeter's general context tooling.
Version 0.1 introduced curated evidence, conditional sharing, negative history, review holds and replay.
[Version 0.2.0](CHANGELOG.md) adds DOI and PMID matching, offline Europe PMC updates and complete
review batches. The [field evaluation](benchmarks/field/README.md) measures coverage and remaining gaps.

| Proposed work | Acceptance criterion |
|---|---|
| Independent extraction evaluation | Double-annotated public examples with population, estimates and qualifiers scored separately |
| Bundle optimization | Compare greedy results to an exact solver on small graphs and report cost gaps and runtime |
| Source freshness | Track feed version and coverage, including notices lacking DOIs and reviewed reinstatements |
| Review resolution | Preserve reviewer, rationale and revision links through an explicit hold-resolution workflow |
| CTXBioBench expansion | Add independently curated public fixtures and longitudinal cases with competing hypotheses |

These are proposals. Please use [issues](https://github.com/Kayariyan28/ctxbio/issues) to discuss a concrete use case, expected behavior and a synthetic reproduction.
