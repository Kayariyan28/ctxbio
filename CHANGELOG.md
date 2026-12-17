# Changelog

## 0.5.0 · 2026-12-17

- **Local open-weights drafting by default.** New `ctxbio.drafters` module with a
  `Drafter` interface. `OllamaDrafter` (default) runs a local model through Ollama
  with schema-constrained output, so abstracts never leave the machine.
  `OpenAICompatibleDrafter` covers llama.cpp `llama-server`, LM Studio, vLLM and
  any hosted OpenAI-compatible API (key read from a named environment variable).
  `ClaudeDrafter` keeps the 0.4.0 behaviour and is optional. Local and
  OpenAI-compatible drafting need no new dependencies.
- `ctxbio extract` takes `--backend ollama|openai|claude`, `--model`, `--base-url`
  and `--api-key-env`. The default is now the local backend.
- New extra `ctxbio[claude]`. `ctxbio[extract]` remains as an alias.
- `draft_claims(..., drafter=...)` and `draft_comparisons(..., drafter=...)`.
  Passing `client=` still selects Claude. `Draft.model` names the backend.
- Removed a verifier rule that rejected correct drafts: a non-significant result
  with a numerical direction is valid and becomes `result_direction="null"`. The
  prompt now asks for "no difference" in that case.
- The extraction benchmark takes `--backend`, `--model-name`, `--base-url`,
  `--api-key-env` and `--workers`, and keeps results for every backend it has run.
- Benchmarked with no account and no cost: local `qwen3:4b` labelled 80.7% of
  529 double-annotated trial results correctly (macro-F1 0.805), against 42.7% for
  keyword rules. The verifier rejected all 138 drafts that contained numbers not
  printed in the abstract. It does not detect misread directions, so drafts stay
  unreviewed. See the [extraction benchmark](benchmarks/extraction/README.md).

## 0.4.0 · 2026-12-16

This release addresses the five adoption limits listed in the
[0.3.0 audit](docs/audit-0.3.0.md).

- **Model-drafted claims, verified in code** (`ctxbio.extract`, `ctxbio extract`,
  extra `ctxbio[extract]`). `claude-opus-5-5` drafts one structured record per
  comparison, with server-side refusal fallbacks on. Code rejects any draft whose
  quote is not verbatim in the abstract, whose numbers are not printed there, or
  whose significance or direction contradicts its confidence interval. Code
  computes estimates and standard errors itself. Verified drafts become
  `unreviewed`, local-only claims. On real trial abstracts the verifier accepted
  98.8% of doctor-marked quotes and 99.84% of printed numbers, and caught 95.6% of
  altered decimals. See the [extraction benchmark](benchmarks/extraction/README.md),
  scored against double-annotated Evidence Inference 2.0.
- **MCP server** (`ctxbio mcp`, extra `ctxbio[mcp]`). Tools: `compile_evidence`,
  `get_records` (fetch omitted records named in a manifest), `review_status` and
  `negative_results`. Optional `propose_claim` and `refresh_sources`. The host fixes
  the route and the budget ceiling. No tool resolves a review.
- **Pooled comparison summaries.** New optional `estimate`, `standard_error` and
  `measure` fields. Each compilation sends one `ctxbio_comparison` line per comparison:
  a random-effects REML estimate over every sendable claim. It matches metafor and
  refuses to pool shared cohorts or mixed measures. `ctxbio.stats.from_ci` and
  `ctxbio.stats.reml` are public.
- **More notice sources and recorded coverage.** `refresh` adds PubMed (retracted
  type and linked retraction, erratum, expression-of-concern, update and
  republication records, including papers without a DOI) and OpenAlex (`is_retracted`).
  Every lookup is stored as a `SourceCheck`. `Ledger.coverage()` and `ctxbio review`
  list papers no source has confirmed. `Protocol(max_check_age_days=N)` withholds
  evidence not confirmed within N days.
- **Incremental append.** `Ledger.append` validates only the new claims: 1,500
  single appends take 0.04 s (6 s in 0.3.0), and 22,000 take under 2 s. Compilation
  and restore still validate the whole graph. Ledger equality ignores local caches.
- **Fixed:** abstract cleaning removed text after a literal `<`, such as `p < 0.001`.
  It affected the 0.3.0 scanner benchmark's sentence extraction. The rerun is in
  [benchmarks/real](benchmarks/real/README.md).
- `ctxbio refresh` takes `--source` (repeatable) instead of `--crossref`/`--europe-pmc`
  flags, and `RefreshReport` fields are grouped per source.

## 0.3.0 · 2026-12-16

Tested on real papers, real notice feeds and real effect estimates. See the
[real-data evaluation](benchmarks/real/README.md).

- **Fixed: real evidence was silently withheld.** The generic scanner treated DOIs,
  confidence intervals and descriptive claim IDs as phone numbers or API keys. On a
  ledger of 13 published COVID-19 and PREDIMED claims, 0.2.0 sent nothing. A new
  science-aware layer (`ctxbio.scan`) masks only strictly formatted decimals, DOIs,
  PubMed IDs, trial registry numbers and word slugs before the generic number and
  token detectors run. Credential, email and key detectors always see raw text.
  False holds on 901 real CI statements fell from 9.7% to 0.11% (remeasured in
  0.4.0), with injected PII still blocked in every case.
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
