# Changelog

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
