# Roadmap

The project maintains scientific context separately from CTXBudgeter's general context tooling.
Version 0.1 introduced curated evidence, conditional sharing, negative history, review holds and replay.
[Version 0.2.0](CHANGELOG.md) added DOI and PMID matching, offline Europe PMC updates and complete
review batches. Version 0.3.0 fixed scanner false positives on real evidence, made disagreement scale,
added omission manifests, review resolution and live Crossref and Europe PMC refresh.
The [real-data evaluation](benchmarks/real/README.md) measures what remains.

| Proposed work | Acceptance criterion |
|---|---|
| Independent extraction evaluation | Double-annotated public examples with population, estimates and qualifiers scored separately |
| Bundle optimization | Compare greedy results to an exact solver on small graphs and report cost gaps and runtime |
| Source freshness | Done in 0.3.0 for Crossref and Europe PMC retrieval dates. Next: PubMed E-utilities and coverage of notices lacking DOIs |
| Review resolution | Done in 0.3.0. Next: link a resolution to the replacement claim and require a second reviewer as an option |
| Assisted extraction | Draft structured claims from abstracts with a model, always marked `unreviewed`, scored against double annotation |
| Weighted disagreement | Optional per-direction precision weights so a representative also reports pooled uncertainty |
| CTXBioBench expansion | Add independently curated public fixtures and longitudinal cases with competing hypotheses |

These are proposals. Please use [issues](https://github.com/Kayariyan28/ctxbio/issues) to discuss a concrete use case, expected behavior and a synthetic reproduction.
