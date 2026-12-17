# CTXBio audit · Does it live up to the proposal?

**Audit of CTXBio 0.2.0 against the CTXBio proposal, and the 0.3.0 changes that close the gaps.**
16 December 2026 · All numbers were measured. Sources: [real-data evaluation](../benchmarks/real/README.md) and [results.json](../benchmarks/real/results.json).

## Verdict

**The design was sound. On real papers it did not work.** Version 0.2.0 implemented
six of the seven proposed features and the constrained compiler. The code is clean,
typed and well tested. The tests used synthetic fixtures and placeholder text,
which hid one critical defect and three structural gaps:

1. **Real evidence never reached the model.** The privacy scanner read DOIs and
   confidence intervals as phone numbers, and descriptive claim IDs as API keys. On a
   ledger of 13 claims from published papers, `ctxbio==0.2.0` sent **0 records**.
2. **A meta-analysis whose studies disagreed could not be sent.** Every disagreeing
   study formed one indivisible bundle. With 13 BCG trials, 0.2.0 sent nothing below
   4,096 tokens. With 48 writing-to-learn studies, it sent nothing at any tested
   budget, and `compile_batches` refused.
3. **Omissions were silent.** The proposal asks to "preserve recoverable references
   to omitted information". In 0.2.0 the recipient had no sign that evidence was missing.
4. **Holds could not be resolved, and batching stopped after one hold.** A single
   correction suspended a claim with no supported way back, and `compile_batches`
   refused the whole review.

Version 0.3.0 fixes all four and adds live refresh from Crossref and Europe PMC.
On the same real data it sends all 13 claims. It flags exactly the 3 retracted
papers in each of three independent notice sources, with no false flags. It also
reproduces metafor's pooled estimates exactly after batching.

## Feature scorecard

| Proposal feature | 0.2.0 | 0.3.0 | Evidence |
|---|---|---|---|
| Evidence-preserving compression | ⚠️ Whole-record selection kept protected fields, but real records were blocked and omission was silent | ✅ Records reach the model. `manifest=True` names what was left out | A: 0 → 13 records sent |
| Scientific dependency graph | ✅ DAG with evidence, hypotheses, experiments, results and conclusions | ✅ Unchanged | Cycles, dangling references and duplicates rejected |
| Living evidence invalidation | ⚠️ Offline CSV and Europe PMC import. No way to resolve a hold | ✅ Adds live Crossref `updated-by` and Europe PMC refresh, plus recorded resolutions | 3 / 3 retractions in each source, 0 false flags |
| Negative-result memory | ✅ `negatives()`, `approach_id`, required `retry_reason` | ✅ Unchanged | Bench gate `negative_history` |
| Contradiction-aware allocation | ⚠️ Correct for small groups. Large disagreeing groups became unsendable | ✅ Opposing representatives plus per-direction counts | BCG: 0 → 3 studies at 512 tokens, both directions shown |
| Privacy-aware routing | ⚠️ Routes worked. The scanner blocked 9.7% of real CI statements and 100% of the real ledger | ✅ Science-aware masking. All 901 injected phone numbers, emails and card numbers were blocked | B: 87 → 1 false holds |
| Reproducibility checkpoints | ✅ SHA-256 envelope and run metadata | ✅ Adds resolutions and feed retrieval dates | Checkpoint round trip verified |
| Constrained compiler, min C + λR + γL | ✅ Greedy with hard constraints and refusal | ✅ Adds a manifest within the budget. Batching 10× faster | 22,000 nodes in 5.6 s |
| Cross-model continuity | ✅ Per-model tokenizer, model-agnostic JSONL | ✅ Unchanged | — |

## What I changed

| Gap | Fix | Files |
|---|---|---|
| Scanner false positives | `ctxbio.scan` masks strictly formatted decimals (including *Lancet* middle dots), DOIs, PMIDs, trial registry IDs and word slugs. Only then do the generic phone, card and long-token detectors run. Credential and email detectors always scan raw text | `src/ctxbio/scan.py`, `compiler.py` |
| Indivisible disagreement | `Protocol.conflict_policy="representative"` (default) uses directed links to the strongest sendable claim of each opposing direction and adds `comparison_directions` counts. `"all"` keeps the 0.2.0 behaviour | `compiler.py`, `schema.py` |
| Silent omission | `manifest=True` and `--manifest`. IDs are listed only for records authorized for this route. Everything else is a count | `compiler.py`, `cli.py` |
| No hold resolution | `Resolution`, `resolve()`, `resolve_claim()`, `excluded()`, `held()` and `ctxbio resolve`. Descendants stay held until their own review | `ledger.py`, `schema.py`, `cli.py` |
| Offline-only notices | `import_crossref()`, `ctxbio.sources.refresh()` and `ctxbio refresh [--dry-run]`. Only DOIs and PMIDs are sent, failures are reported (exit 4) and retrieval dates are recorded | `sources.py`, `ledger.py`, `cli.py` |
| Batching stopped after any hold | `compile_batches(..., skip_unavailable=True)` and `ctxbio batches` | `compiler.py`, `cli.py` |
| Batching was slow at scale | Per-line token estimates with exact recounts near the limit: 57 s → 5.6 s at 22,000 nodes, same output | `compiler.py` |
| Duplicate Retraction Watch notices | Deduplicate by record ID and type across the CSV and Crossref | `ledger.py` |
| pepy.tech badge was a static label linking to pepy's home page | Live total and monthly download badges linked to `pepy.tech/projects/ctxbio`, plus a Python-versions badge | `README.md` |

Tests grew from 67 to 98, plus an offline real-data run in CI. ruff, mypy `--strict`
and `twine check --strict` pass. Tests also pass on Python 3.10 against the built wheel.

## Real-data results

- **Real papers.** Thirteen nodes from RECOVERY, WHO Solidarity, both Surgisphere
  papers, PREDIMED 2013 and 2018, and an agent's hypotheses and conclusions:
  - 0.2.0 sent 0 of 13. 0.3.0 sent 13 of 13.
  - The Retraction Watch CSV, the Crossref API and Europe PMC each flagged exactly
    the three retracted papers.
  - Five downstream nodes were held for reassessment. The hydroxychloroquine
    conclusion listed RECOVERY and Solidarity as unaffected inputs.
  - After recorded reviews, the revised conclusions compiled with no pending holds.
- **Real effect estimates.** From 2,196 randomized-trial abstracts, 901 CI statements (remeasured in 0.4.0):
  - False holds fell from 87 to 1. The one left is a drug code followed by a dose.
  - Injected PII was blocked 901 of 901 times for each type.
- **Real meta-analyses.** BCG trials (13) and writing-to-learn studies (48):
  - The Python REML estimate matches metafor.
  - Batches return every estimate and variance exactly.
  - The pooled estimate after batching equals the full-data estimate.
  - Every batch shows the disagreement.
- **Scale.** 22,000 nodes against the full 74,684-row feed:
  - Import takes 0.83 s and flags 10,000 of 10,000 retracted papers, with 0 of
    10,000 false flags.
  - A 100,000-token handoff takes 3.5 s. A complete review takes 5.6 s.

## Is it genuinely useful to the scientific community?

**Yes, as middleware, for a specific audience.** The strongest use cases are
living systematic reviews and evidence maps run by agents, and long autonomous
literature investigations. A third is a guideline group that needs proof that no
retracted trial reached a synthesis. Few tools combine dependency-aware retraction
propagation, human resolution records and budgeted handoffs that keep disagreement
visible. The [VITALITY study](https://www.bmj.com/content/389/bmj-2024-082068.full)
shows the problem is real: retracted trials changed the direction of pooled effects
in 8.4% of meta-analyses it replicated.

**What still limits wide adoption:**

1. **Claim extraction is manual.** This is the largest barrier. Researchers will not
   hand-write JSON for hundreds of papers. An assisted extractor is the most valuable
   next step: a model drafts claims from abstracts, every draft is marked
   `unreviewed`, and the extractor is scored against double annotation.
2. **No integration surface for agents.** An MCP server or a LangGraph / LlamaIndex
   tool would let existing research agents call `compile`, `review` and `refresh`
   directly.
3. **Representatives show disagreement but do not weigh it.** Counts per direction
   help. A single call can still shift a pooled estimate, so statistics must use
   the complete local data or every batch.
4. **Notice coverage depends on upstream databases.** Notices without DOIs and very
   recent notices can be missed. An empty lookup proves nothing.
5. **Building a ledger one claim at a time is quadratic.** Validation repeats on
   every `append`: 1,500 single appends took 6 s. Batch the appends. A lighter
   append path is future work.

## Update for 0.4.0: the five limits

| Limit in 0.3.0 | What 0.4.0 does | Measured | Still open |
|---|---|---|---|
| Claim extraction is manual | `ctxbio extract`: a model drafts, code verifies quotes, numbers and significance, drafts stay unreviewed | On 529 double-annotated trial reports, the verifier accepted 98.8% of doctor-marked quotes and 99.84% of printed numbers, and caught 95.6% of altered decimals. Rules alone answered 52% of items | Measured in 0.5.0 with a local open-weights model: `qwen3:4b` labelled 80.7% of 529 items correctly. Verification blocks unprinted numbers but not misread directions, so researcher review stays mandatory ([extraction benchmark](../benchmarks/extraction/README.md)) |
| No agent integration | `ctxbio mcp`: four read tools, two optional write tools, route fixed by the host, no tool to resolve reviews | A real stdio session in the tests. Unavailable IDs are returned without reasons | No hosted HTTP transport yet |
| Disagreement shown, not weighed | `estimate`, `standard_error` and `measure` fields. Each call carries a REML `ctxbio_comparison` line over every sendable claim | Equals metafor at every budget on BCG and writing-to-learn. Refuses shared cohorts and mixed measures | Comparability and direction are still the curator's choice |
| Notice coverage gaps | PubMed and OpenAlex added. Every lookup is recorded. `max_check_age_days` gate | Each of 5 sources flagged 3 / 3 retracted papers, with 0 false flags | Notices that no database has indexed yet remain invisible |
| Quadratic appends | Incremental validation with a shared positional index | 22,000 single appends: 0.85 s, equal to building the ledger at once | — |

## To make the fixes public

The pepy.tech badge fix shows on GitHub once these changes are pushed to `main`.
The PyPI project page only refreshes its README when a new version is published.
Push a `v0.3.0` tag, then run the *Publish to PyPI* workflow with `tag: v0.3.0`.
pepy.tech then picks up the new release in its daily data.
