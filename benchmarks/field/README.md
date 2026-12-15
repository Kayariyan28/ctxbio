# CTXBio field evaluation 1

**Verdict** — CTXBio is useful for routing structured evidence, tracking review
holds and distributing a complete review across calls. A single budgeted handoff
can materially shift a pooled estimate. A single retraction feed leaves gaps.
Neither should be the sole basis for a literature review.

This is an engineering evaluation using public bibliographic metadata and published
effect estimates. It compares CTXBio 0.1.0 with 0.2.0. The changes were developed
on these data. No human review, model answering, clinical decisions or automated
claim extraction were scored. [Machine-readable results](results.json).

## 1. Can a real notice feed be imported faithfully?

The [Crossref Retraction Watch snapshot](https://gitlab.com/crossref/retraction-watch-data/-/tree/b927a7f52bbacbf371eb7135309c580b139f1219)
contained 74,615 rows. The evaluator built bibliographic probes from the original
DOI, using an original PMID only when the DOI was missing. It independently
compared the expected (identifier, record ID) pairs against the actual review queue.
The probes have placeholder statements and make no scientific claims.

| Feed measure | PyPI 0.1.0 | 0.2.0 |
|---|---:|---:|
| Distinct original keys held, out of 66,295 | 65,551 | 66,295 |
| Triggers retained, out of 69,417 addressable rows | 68,210 | 69,417 |
| Rows without either usable identifier | 5,198 | 5,198 |

The original importer missed 730 distinct PMID-only keys and 14 DOI keys with
escaped brackets. It also merged distinct record IDs when notices shared a DOI.
The fix preserves record IDs and matches explicitly supplied identifiers.
These are feed consistency checks. A shared identifier may refer to a collection.
A hold asks for review of the source. It does not establish which underlying
study was affected or whether a result is false.

## 2. Does Crossref catch independently labeled records?

We used the [Europe PMC REST service](https://europepmc.org/RestfulWebService)
on 15 December 2026. [Frozen input](europe-pmc.csv) contains only the group,
PMID, DOI and publication types. We ran three MED searches with the default
ordering and kept the first page of each. These are convenience samples.
The two databases can share upstream sources. There was no manual adjudication.

| Europe PMC group | n | DOI-first 0.1.0 | Updated PMID alone | Updated dual identifiers |
|---|---:|---:|---:|---:|
| Retracted publication, 2010 | 300 | 260 | 274 | 275 |
| Retracted publication, 2020 | 1,000 | 751 | 765 | 773 |
| Journal article without that label, 2020 | 1,000 | 0 | 0 | 0 |

The exact queries were `SRC:MED AND PUB_YEAR:2010 AND PUB_TYPE:"Retracted Publication"`
(page size 300), the same query with 2020 (1,000), and
`SRC:MED AND PUB_YEAR:2020 AND PUB_TYPE:"Journal Article" NOT PUB_TYPE:"Retracted Publication"`
(1,000). The separate 2010 comparison query timed out and was excluded.
The comparison group may itself contain unlabelled updates.

**Crossref alone** placed 1,011/1,300 (77.8%) on hold initially and
1,048/1,300 (80.6%) after the change. The improvement is 37 records.
Of the 1,048 holds, 1,047 had an explicit retraction. One had another type of
notice. The remaining 252 lacked matching holds in this snapshot. Do not infer
their status from that absence. This test cannot assign the gaps to particular
publishers, delays or metadata errors.

**Separate import check.** Only after scoring Crossref did we supply Europe PMC
publication types. The import added 252 holds. All 1,300 persisted across
checkpoint restore and none reached the compiled output. This verifies ingestion
of supplied labels. It supplies no independent evidence of perfect recall.

With DOI-first routing, 194/1,000 comparison records triggered a scanner
warning on a DOI (190 phone-like, four card-like). Routing the PMID while
retaining the DOI as a local alias preserved every hold and delivered 1,000/1,000
comparison records. Scanning remained enabled. This option requires a verified PMID.
DOI-only users still need to examine withheld records.

## 3. Does context selection distort a quantitative result?

We used all 48 estimates in [metadat's Bangert-Drowns et al. dataset](https://wviechtb.github.io/metadat/reference/dat.bangertdrowns2004.html)
from the [writing-to-learn meta-analysis](https://doi.org/10.3102/00346543074001029).
We mapped study ID, author, year, population, school level, subject, sample size,
standardized mean difference and sampling variance to independent evidence rows.
Equal omission weights were used. No conflict links or notice labels were supplied.
The reference is a fixed inverse-variance weighted mean, sum(yi/vi) divided by
sum(1/vi), independently checked in R as 0.1656263592089. This is a numerical
preservation test. It does not attempt to reproduce the paper's inferential model.
The source documents corrected effect sizes and approximate sampling variances.

| Input tokens | Studies in one call | CTXBio mean | File-order mean | Median shuffled absolute error | Batches for all 48 |
|---:|---:|---:|---:|---:|---:|
| 512 | 3 | 0.249582 | -0.036207 | 0.104774 | 16 |
| 1,024 | 7 | 0.107804 | 0.047112 | 0.070839 | 7 |
| 2,048 | 15 | 0.130448 | 0.098191 | 0.039432 | 4 |
| 4,096 | 30 | 0.178483 | 0.131315 | 0.022229 | 2 |
| 8,192 | 48 | 0.165626 | 0.165626 | 0 | 1 |

The table uses tiktoken o200k_base. We independently counted each returned
block and compared it with first-fit packing of the same serialized records
in file order and under 100 seeded shuffles per budget (seeds 0–99). The two
versions returned identical one-call results. These measurements do not
establish general superiority. Switching to the heuristic changed the
512-token estimate to 0.091698. It counted the full block as 6,447 tokens,
12 fewer than o200k_base.

Requiring all records in one call correctly refused the four smaller budgets.
The new exhaustive mode returned all 48 studies exactly once at every budget
with both counters. Every estimate, variance and population survived. The
pooled mean returned to 0.165626. At 512 tokens, this required **16 calls**
and 6,459 evidence tokens in total before prompt and response overhead.
Ordinary file-order pagination can also cover independent rows. The additional
constraint here is preserving dependencies, conflicts and authorization, covered
separately in [graph tests](../../tests/test_batches.py). In linked research,
a shared record can repeat. Deduplicate by claim ID before aggregation and
review any shared cohorts. Use the local complete dataset for statistical work.

## Reproduce

Use the [v0.2.0 checkout](https://github.com/Kayariyan28/ctxbio/tree/v0.2.0) and an isolated environment. Reference versions were
Python 3.13.11, CTXBudgeter 0.4.1, Pydantic 2.14.4, tiktoken 0.14.0 and R 4.5.2.
Run from the repository root. The evaluation scripts read local files only.
The optional tokenizer may download its public encoding table on first use.
The data remain subject to their respective providers' terms.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install ctxbio==0.1.0 ctxbudgeter==0.4.1 pydantic==2.14.4
FIELD=benchmarks/field
curl -fLsS https://gitlab.com/crossref/retraction-watch-data/-/raw/b927a7f52bbacbf371eb7135309c580b139f1219/retraction_watch.csv -o retraction_watch.csv
curl -fLsS https://raw.githubusercontent.com/wviechtb/metadat/143503b13d2310bf323b4f4e75a9bc74c909fc8b/data/dat.bangertdrowns2004.rda -o studies.rda
python -c 'import hashlib,pathlib; assert hashlib.sha256(pathlib.Path("studies.rda").read_bytes()).hexdigest()=="3067af08a40ed500ee48373fc720743eb32bec5ebd6d8f32787be02603a3a8c0"'
Rscript --vanilla -e 'load("studies.rda"); d=dat.bangertdrowns2004; print(weighted.mean(d$yi, 1/d$vi),digits=13); write.csv(d,"studies.csv",row.names=FALSE)'
python "$FIELD/notices.py" retraction_watch.csv "$FIELD/europe-pmc.csv"
python "$FIELD/selection.py" studies.csv
python -m pip install ctxbio==0.2.0
python "$FIELD/notices.py" retraction_watch.csv "$FIELD/europe-pmc.csv"
python "$FIELD/selection.py" studies.csv
python -m pip install tiktoken==0.14.0
python "$FIELD/selection.py" studies.csv
```

Check that the last result reports `tiktoken`. Compare against [results.json](results.json).
The scripts check input hashes for the feed and sample, validate the full-set
reference and assert record-level invariants. Run without Python optimization
so assertions remain active. Do not commit downloaded datasets.
