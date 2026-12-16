# Changelog

## 0.3.0 · 2026-12-16

Tested on real papers, real notice feeds and real effect estimates. See the
[real-data evaluation](benchmarks/real/README.md).

- **Fixed: real evidence was silently withheld.** The generic scanner treated DOIs,
  confidence intervals and descriptive claim IDs as phone numbers or API keys. On a
  ledger of 13 published COVID-19 and PREDIMED claims, 0.2.0 sent nothing. A new
  science-aware layer (`ctxbio.scan`) masks only strictly formatted decimals, DOIs,
  PubMed IDs, trial registry numbers and word slugs before the generic number and
  token detectors run. Credential, email and key detectors always see raw text.
  False holds on 783 real CI statements fell from 8.9% to 0.13%, with injected
  PII still blocked in every case.
- **Changed: disagreement scales.** `Protocol.conflict_policy="representative"` is the
  new default. Each claim in a disagreeing comparison group brings the strongest
  sendable claim of every other direction, and every line reports the count per direction
  in `comparison_directions`. Use `"all"` for the 0.2.0 behaviour, which joins every
  disagreeing claim in one indivisible bundle.
- **Added: omission manifest.** `compile_scientific(..., manifest=True)` and
  `ctxbio compile --manifest` append a `ctxbio_manifest` line. It lists omitted
  authorized claim IDs and gives counts of withheld records.
- **Added: review resolution.** `Resolution`, `Ledger.resolve()`, `Ledger.resolve_claim()`,
  `Ledger.excluded()`, `Ledger.held()` and `ctxbio resolve`. Descendants keep inherited
  triggers until they are resolved themselves. A Retraction Watch record resolves
  under any of its references.
- **Added: live sources.** `Ledger.import_crossref()` reads Crossref `updated-by`
  metadata. `ctxbio.sources.refresh()` and `ctxbio refresh` query Crossref and Europe PMC
  with DOIs and PubMed IDs only, record retrieval times in `run.datasets` and report
  every failed lookup (exit code 4).
- **Added: `compile_batches(..., skip_unavailable=True)`** and `ctxbio batches`, so a
  complete review can continue after a retraction. Batching now estimates tokens per line
  and recounts exactly near the limit. A 22,000-node review took 5.6 s instead of 57 s.
- Retraction Watch notices now deduplicate by record ID and notice type, whether they
  come from the CSV or Crossref.
- The benchmark reference was regenerated. Selections are unchanged in all 24 scenarios.
  Four token counts rose by 24 because of the new field.
- Checkpoints from 0.1.0 and 0.2.0 load. Checkpoints written by 0.3.0 include
  `resolutions` and `conflict_policy`, so earlier versions reject them.

## 0.2.0 · 2026-12-15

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
