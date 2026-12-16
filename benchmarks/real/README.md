# CTXBio real-data evaluation · 0.3.0 and 0.4.0

**Verdict.** On real papers, CTXBio 0.2.0 sent nothing. Its privacy scanner read
DOIs and confidence intervals as phone numbers and long claim IDs as API keys.
CTXBio 0.3.0 sends every authorized record. On the same papers, Crossref,
Europe PMC and the Retraction Watch CSV each flagged exactly the three retracted
papers. All sound trials stayed available. In a meta-analysis where the studies
disagree, 0.2.0 refused every budget below the full review. 0.3.0 keeps the
disagreement visible in every call and reproduces the metafor estimate exactly
after batching.

This is an engineering evaluation. I curated the claims by hand from published
abstracts. No model answered questions and no clinical decision was scored.
[Machine-readable results](results.json) · [Evaluation script](evaluate.py)

## Reproduce

```bash
python -m pip install "ctxbio[tiktoken]==0.3.0"
curl -L -o retraction_watch.csv https://gitlab.com/crossref/retraction-watch-data/-/raw/main/retraction_watch.csv
python benchmarks/real/evaluate.py --watch retraction_watch.csv --scale
Rscript benchmarks/real/meta.R export benchmarks/real    # optional: regenerate the CSVs with metafor
```

Use `--offline` to skip every network call. The script then runs the
meta-analysis section, plus the scanner section if an abstract cache exists.
Online runs send only DOIs, PubMed IDs and one fixed Europe PMC search query.
Results below were measured on 16 December 2026 with CPython 3.14.4,
CTXBudgeter 0.4.1, tiktoken 0.14.0 and R 4 with metafor.

## A. Living evidence on real papers

[`evidence.json`](evidence.json) holds 13 nodes. Seven are evidence claims copied
from published abstracts: RECOVERY hydroxychloroquine and dexamethasone, WHO
Solidarity hydroxychloroquine, the two Surgisphere registry papers in *The Lancet*
and *NEJM*, and the 2013 and 2018 PREDIMED reports. The other six are an agent's
hypothesis, a planned experiment and four conclusions. The ground truth is public:
both Surgisphere papers and PREDIMED 2013 were retracted. PREDIMED was republished
in 2018.

| Check | 0.2.0 | 0.3.0 |
|---|---:|---:|
| Records passing the privacy scanner | **0 / 13** | 13 / 13 |
| Records sent to an `agent` route at 8,000 tokens | **0** | 13 |
| Shared cohorts reported (RECOVERY, Surgisphere, PREDIMED) | — | 3 / 3 |

`0` for 0.2.0 was confirmed with `pip install ctxbio==0.2.0` and `ctxbio compile`.
Every record was `scanner_denied`. One example is the DOI
`10.1016/S0140-6736(20)31180-6`, whose suffix the scanner read as a phone number.

| Notice source | Retracted papers flagged | False flags | Missed |
|---|---:|---:|---:|
| Crossref Retraction Watch CSV (74,684 rows) | 3 / 3 | 0 | 0 |
| Crossref REST API `updated-by` (live) | 3 / 3 | 0 | 0 |
| Europe PMC `Retracted Publication` (live) | 3 / 3 | 0 | 0 |
| PubMed type and linked notices (live, 0.4.0) | 3 / 3 | 0 | 0 |
| OpenAlex `is_retracted` (live, 0.4.0) | 3 / 3 | 0 | 0 |

After the notices, five downstream nodes were held for reassessment. The
hydroxychloroquine conclusion listed RECOVERY and Solidarity as its unaffected
inputs. RECOVERY, Solidarity, dexamethasone and PREDIMED 2018 stayed available.
The script then records a researcher exclusion for each held node. It appends two
revised conclusions that rest only on current evidence. The final handoff contains
seven records with no pending reviews, and the checkpoint restores identically.

At a 900-token budget, four records fit. The manifest line told the recipient that
three named authorized records were omitted and eight were excluded after review.

An early run recorded zero Europe PMC hits. A transient HTTP 503 caused them.
The script now retries and reports `lookup_failures` per source. **A failed or
empty lookup never shows that a paper is current.**

## B. The privacy scanner on real effect estimates

The script took every randomized controlled trial abstract that Europe PMC first
published in March 2022 (2,196 abstracts). It kept the 901 sentences, from 565
abstracts, that report a confidence interval. Each sentence became the
`effect_size` of a claim. Then it injected a phone number, an email address and a
card number into every sentence.

| Measure | 0.2.0 | 0.3.0 |
|---|---:|---:|
| CI sentences withheld as PII | 87 / 901 (9.7%) | 1 / 901 (0.11%) |
| Abstracts with at least one withheld estimate | 70 / 565 (12.4%) | 1 / 565 |
| Injected phone numbers blocked | — | 901 / 901 |
| Injected emails blocked | — | 901 / 901 |
| Injected card numbers blocked | — | 901 / 901 |

These figures were remeasured in 0.4.0. The 0.3.0 run had cleaned markup with
`<[^>]+>`, which also deleted text after a literal `<`, as in `p < 0.001`. It found
783 sentences, of which 0.2.0 withheld 70 and 0.3.0 withheld 1. The conclusion is
unchanged.

0.3.0 masks only strictly formatted scientific tokens: decimals (including
*Lancet* middle-dot decimals), DOIs, PubMed IDs, trial registry numbers and
lowercase word slugs. The generic phone, card and long-token detectors then scan
the masked text. Provider keys, emails, private keys and secret assignments are
always checked on the raw text. The one remaining hold is a drug code followed by
a dose (`BAY 2433334 75 mg`). It is indistinguishable from a phone number, so it
stays blocked.

## C. Conflict-aware meta-analysis

Every study in the BCG vaccine trials (13) and the writing-to-learn studies (48)
from metafor shares one `comparison_id`. The direction comes from the study's own
95% interval. The Python REML estimate matches metafor: BCG log RR −0.714532
(SE 0.179782, τ² 0.313243). Writing-to-learn SMD 0.221929 matches metafor's
0.22193 to five decimals.

| Studies sent in one call (BCG, 13 studies, 8 positive and 5 null) | 512 | 1,024 | 2,048 | 4,096 |
|---|---:|---:|---:|---:|
| 0.2.0 (`conflict_policy="all"`) | 0 | 0 | 0 | 13 |
| 0.3.0 (`representative`) | 3 | 6 | 13 | 13 |

| Studies sent in one call (writing-to-learn, 48 studies, 3 directions) | 512 | 1,024 | 2,048 | 4,096 |
|---|---:|---:|---:|---:|
| 0.2.0 | 0 | 0 | 0 | 0 |
| 0.3.0 | 0 | 5 | 11 | 22 |

Every non-empty 0.3.0 selection contained every direction. Every record also
carried the full split, such as `{"null": 5, "positive": 8}`.

| Complete review with `compile_batches` | 0.2.0 | 0.3.0 |
|---|---|---|
| BCG at 512 / 1,024 / 2,048 tokens | refused at each budget (needs 2,280) | 11 / 3 / 1 batches |
| Writing-to-learn at 1,024 / 2,048 tokens | refused at each budget (needs 17,854) | 23 / 6 batches |
| Estimates and variances returned exactly | — | yes, every study |
| REML after combining batches | — | equals the full-data estimate |
| Every batch shows the disagreement | — | yes |

At 512 tokens the writing-to-learn bundle still could not fit. One study plus a
representative of each of the other two directions needs 717 tokens. Partial
single-call selections shift the pooled estimate. For example, the six BCG studies
sent at 1,024 tokens pool to −0.81. The manifest flags the selection as
incomplete. Run statistics on the complete local data, or on every batch.

## C2. Pooled summaries in small calls (0.4.0)

With `estimate`, `standard_error` and `measure` on each study, every call carries
one `ctxbio_comparison` line pooled over all sendable studies.

| Writing-to-learn (48 studies), tokens per call | 1,024 | 2,048 | 4,096 |
|---|---:|---:|---:|
| Studies that fit | 4 | 9 | 19 |
| REML from only the studies sent | 0.059 | 0.176 | 0.167 |
| `ctxbio_comparison` pooled estimate | **0.2219** | **0.2219** | **0.2219** |

| BCG (13 trials), tokens per call | 512 | 1,024 | 2,048 |
|---|---:|---:|---:|
| Studies that fit | 2 | 5 | 11 |
| REML from only the studies sent | −0.152 | −0.681 | −0.798 |
| `ctxbio_comparison` pooled estimate | **−0.7145** | **−0.7145** | **−0.7145** |

The full-data metafor estimates are 0.2219 and −0.7145. A subset of the right size
can still pool far from the truth. The summary line removes that error from every call.

## D. Scale

A ledger of 22,000 nodes was used. Timings are from the 0.4.0 run. It held 10,000 papers sampled from the
retracted DOIs in the feed, 10,000 unlisted DOIs and 2,000 conclusions, each
depending on five random papers.

| Step | Result | Time |
|---|---|---:|
| Build and validate the ledger | 22,000 nodes | 0.15 s |
| Import the full Retraction Watch CSV | 10,000 / 10,000 retracted flagged, 0 / 10,000 unlisted | 0.83 s |
| Review queue | 11,940 pending, conclusions included | 0.17 s |
| One 100,000-token handoff with manifest | 931 records | 3.5 s |
| Complete review at 50,000 tokens per batch | 22 batches covering all 10,060 available records | 6.6 s (57 s before the 0.3.0 estimate cache) |
| The same 22,000 nodes appended one at a time (0.4.0) | Equal to the ledger built at once | 0.85 s |

## Limitations

- Thirteen hand-curated claims and two public meta-analyses are small. They show
  failures and fixes on real inputs. They do not estimate rates across fields.
- Claim extraction is still manual. CTXBio does not read papers.
- Lookups only reflect what Crossref, Retraction Watch and Europe PMC have recorded.
- Comparability and result direction are the curator's choices. CTXBio does not
  test statistical heterogeneity.
