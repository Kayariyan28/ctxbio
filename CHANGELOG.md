# Changelog

## Unreleased · 0.2.0.dev0

- Crossref matching now handles original PubMed IDs, resolver URL parameters and legacy escaped DOI brackets. Keep distinct Retraction Watch record IDs when multiple notices share a DOI.
- Use local identifier aliases to match both DOI and PMID without changing the routed source field. Import explicit Europe PMC MED retraction flags from offline search results.
- Use `compile_batches` when a review must cover every ledger record. The existing one-call selector retains its prioritization policy.
- [Field evaluation](benchmarks/field/README.md) includes the separately measured coverage gaps, both tokenizers and runnable comparisons.
- Older checkpoints can be read. Keep the original if you need to return to 0.1.0 because new fields are unknown to that version. Reapplying a feed to old checkpoints may retain both a legacy DOI-only trigger and its more specific record reference.

## 0.1.0 · 2026-12-15

First independent CTXBio release. The scientific records and ledger originated in the
[CTXBudgeter preview](https://github.com/Kayariyan28/ctxbudgeter/pull/19).
CTXBio uses the published CTXBudgeter library for counting, scanning and context packs.

- Compile claims under field, dependency, conflict, budget and route constraints.
- Inspect a review queue after versioned notices or a local Retraction Watch CSV update.
- Preserve negative findings, shared cohorts and replayable checkpoints.
- Run a packaged demonstration and CTXBioBench with no model credentials.
- Guard synchronous and asynchronous ContextPack integration against truncation in CTXBudgeter 0.4.1.

For migration, import from `ctxbio`, replace `ctxbudgeter bio-compile` with `ctxbio compile`
and use `selection.compile_pack(pack)` or `await selection.acompile_pack(pack)` in place of
adding an item manually. The `ctxbio/1` checkpoint envelope remains readable.
