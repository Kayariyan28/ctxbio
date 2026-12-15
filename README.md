<p align="center">
  <img src="https://raw.githubusercontent.com/Kayariyan28/ctxbio/main/docs/ctxbio.svg" width="100%" alt="CTXBio · Scientific context integrity for AI research agents. A retraction affects a secondary analysis and synthesis while independent evidence stays available." />
</p>

# CTXBio

[![Install CTXBio from PyPI](https://img.shields.io/pypi/v/ctxbio?style=for-the-badge&logo=pypi&logoColor=white&label=PyPI&color=0073B7)](https://pypi.org/project/ctxbio/)
[![Look up CTXBio downloads on pepy.tech](https://img.shields.io/badge/pepy.tech-Downloads-137C65?style=for-the-badge)](https://pepy.tech/ "Search for ctxbio to see PyPI download statistics")

[![Tests](https://github.com/Kayariyan28/ctxbio/actions/workflows/test.yml/badge.svg)](https://github.com/Kayariyan28/ctxbio/actions/workflows/test.yml)
[![GitHub release](https://img.shields.io/github/v/release/Kayariyan28/ctxbio)](https://github.com/Kayariyan28/ctxbio/releases)
[![Python](https://img.shields.io/badge/python-3.10–3.14-blue)](https://github.com/Kayariyan28/ctxbio/blob/main/pyproject.toml)
[![MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/Kayariyan28/ctxbio/blob/main/LICENSE)
[![Powered by CTXBudgeter](https://img.shields.io/badge/Powered_by-CTXBudgeter-c1f78d)](https://github.com/Kayariyan28/ctxbudgeter)

**Scientific context integrity for autonomous AI research agents.** CTXBio helps an agent
remember what a study found, who participated, how uncertain the result was and which
conclusions depend on it. When a source changes, the agent can stop using affected claims
while a researcher reviews them.

[Run the demo](#run-the-demo) · [Batch a review](#batch-a-review) · [Research results](#research-results) · [Limitations](#limitations) · [Guide](https://github.com/Kayariyan28/ctxbio/blob/main/docs/guide.md) · [CTXBioBench](#ctxbiobench) · [Whitepaper](https://github.com/Kayariyan28/ctxbio/blob/main/docs/whitepaper.md) · [Roadmap](https://github.com/Kayariyan28/ctxbio/blob/main/ROADMAP.md)

## What's new in 0.2.0

**Use one call for a prioritized selection, or multiple calls for a complete review.**
`compile_scientific()` selects records for a single prompt. The new Python API
`compile_batches()` returns enough batches to cover every claim in the ledger.
If a record is unavailable or a required group cannot fit, it raises an error
before returning any batches.

- **Check both identifiers.** Match the original DOI and PubMed ID (PMID) on one claim. The Retraction Watch importer handles DOI resolver links and escaped angle brackets, and keeps separate record IDs when notices share a DOI.
- **Check a second source.** Import explicit retraction flags from saved Europe PMC MED search results. Affected claims and their downstream conclusions go into the review queue.
- **Keep aliases local.** Send a verified PMID as the source ID while keeping the DOI in the private ledger for matching. The scanner still checks the outgoing text.

[Release notes](https://github.com/Kayariyan28/ctxbio/releases/tag/v0.2.0) · [Use your own data](#use-your-own-data) · [Apply a real notice feed](#apply-a-real-notice-feed)

## Why use CTXBio?

Imagine a research agent compressing a week of notes into the next model call.
One sentence survives. *“Y improves X.”* What disappeared?

| The fictional study actually reported | Why the distinction matters |
|---|---|
| A two-point improvement in 240 adults aged 65–80 | The result concerns a specific population. |
| A wide confidence interval and six weeks of follow-up | The estimate is uncertain and the long-term effect is unknown. |
| An adjusted analysis of the same people found no difference | Two reports share participants and disagree. |
| A separate study of 90 adults aged 40–60 found an association | The observation alone cannot establish causation. |

CTXBio keeps these details together when selecting evidence. A **ledger** stores your
structured records and their relationships locally. The **compiler** chooses whole records
that fit a token budget and the intended recipient's permissions. The output is JSON Lines,
one record per line. No model account or vector database is required.

Use it for literature reviews, experiment tracking, evidence updates and handoffs between agents.
You supply the structured claims and source updates. Researchers still assess evidence quality.
CTXBio does not extract papers, establish medical truth or certify that data is safe to disclose.

## Run the demo

Use Python 3.10 or newer in a fresh virtual environment. Install [CTXBio from PyPI](https://pypi.org/project/ctxbio/) and run the built-in demo.

```bash
python -m pip install --upgrade ctxbio==0.2.0
ctxbio --version
ctxbio demo
```

If your shell cannot find the command, use `python -m ctxbio demo`.
For a source install, use the [v0.2.0 tag](https://github.com/Kayariyan28/ctxbio/tree/v0.2.0)
with `python -m pip install "ctxbio @ git+https://github.com/Kayariyan28/ctxbio.git@v0.2.0"`
or run `python -m pip install .` inside a local clone.

**Upgrading from 0.1.0?** Keep a copy of your old checkpoints. Version 0.2.0 reads them,
but 0.1.0 rejects the new fields. Reimporting a feed can keep an old DOI-only notice
alongside the newly identified record. To replay the original release, install
`ctxbio==0.1.0` and use the original checkpoints.

The demo uses the [bundled fictional study](https://github.com/Kayariyan28/ctxbio/blob/main/src/ctxbio/example.json).
It restores a checkpoint in memory, applies a retraction and compiles a second handoff.
No files are written. Here is the actual output.

```text
CTXBio | Fictional study | Agent handoff
Before    trial, independent, secondary
Cohort    synthetic-A shared by trial, secondary
Null      secondary
Event     Trial retracted after checkpoint restore
Review    trial (check_source)
Review    secondary (reassess)
Review    synthesis (reassess)
After     independent
Archive   4 original records retained locally
```

**Why do three records become one?** Before the notice, the agent can see the trial,
its secondary analysis and the independent observation. The synthesis is local only.
After the notice, the trial and both downstream records need review. The independent
observation stays available. A hold asks a researcher to reassess a claim without
declaring it false.

## What the compiler protects

| Capability | How to use it |
|---|---|
| Evidence-preserving compression | Mark fields such as age range and uncertainty as protected. Require a claim to refuse a budget that would lose it. |
| Scientific dependencies | Connect evidence, hypotheses, experiments, results and conclusions with `depends_on`. |
| Living evidence | Supply a correction, retraction or superseding notice. Inspect affected descendants and unaffected inputs. |
| Negative-result memory | Call `ledger.negatives()`. Repeating a failed approach with the same ID needs a reason. |
| Conflicting findings | Link contradictions, define comparable outcomes and mark shared cohorts. The compiler keeps linked live conflicts together. |
| Destination controls | Allow a record for `local`, `agent` or `external` use. An empty allowlist keeps it out of every model call. |
| Reproducible checkpoints | Capture source revisions, protocol, code, data versions, parameters and seed. Restore the graph and verify the checksum. |

## Walk through the CLI

Run in a fresh directory. The two redirects below create synthetic JSON files and
will replace files with the same names.

```bash
ctxbio example > study.json
ctxbio compile study.json --route agent --budget 2000 --reserve 300
ctxbio example --retracted > updated.json
ctxbio review updated.json --save day-7.json
ctxbio compile day-7.json --route agent --budget 2000 --reserve 300
```

The first compile prints three lines. The private review shows `"pending": 3`.
The last compile prints one line containing `"claim_id":"independent"`.
The checkpoint still contains all four original records. To replay the review, run
`ctxbio review day-7.json`. Saving to an existing path is refused.

| Command | Purpose | Output destination |
|---|---|---|
| `ctxbio demo` | Replay the retraction | Local terminal |
| `ctxbio example [--retracted]` | Print the synthetic ledger | Local file or terminal |
| `ctxbio review FILE [--watch CSV] [--save NEW_FILE]` | Apply notices and list review tasks | Private, even if a claim is public |
| `ctxbio compile FILE -b TOKENS [--reserve N] [--model MODEL] [--route ROUTE] [--watch CSV]` | Select eligible records for this request | Only the authorized recipient |
| `ctxbio bench [--json]` | Run the synthetic regression suite | Local report or CI |

Use `--help` on any command. Exit codes are 0 for success, 1 for a failed benchmark,
2 for invalid input or refusal, and 3 when `review --fail-on-hold` finds pending tasks.
An empty optional selection is valid. Choose `required=True` for evidence that must be present.

## Use your own data

Start with a short, curated record. This example is fictional. The ID denotes one immutable
claim revision. Use the original paper DOI or a prefixed PMID as `source_id` for real notice feeds.

```python
from ctxbio import Claim, Ledger, Population, ResearchRun, compile_scientific

study = Claim(
    claim_id="study-a-v1",
    source_id="fictional-paper-a",
    source_version=1,
    population=Population(age_range=(40, 60), sample_size=90),
    study_design="observational",
    intervention="Y",
    outcome="X",
    result_direction="positive",
    inference="association",
    effect_size="r=0.1",
    uncertainty="low precision",
    limitations=("possible confounding", "causation not established"),
    protected_fields=("age_range", "inference", "effect_size", "limitations"),
    required=True,
    routes=("local",),
)
run = ResearchRun(protocol_version="review-v1", code_version="analysis-v3",
                  datasets=(("synthetic-data", "v2"),), seed=17)
ledger = Ledger(claims=(study,), run=run)
selection = compile_scientific(ledger, token_budget=500, route="local")
print(selection.text)
assert selection.included == ("study-a-v1",)
```

Lower the budget to 10 to trigger `ctxbudgeter.BudgetExceededError`. Change the route
to `agent` to trigger `ctxbio.IntegrityError`. The claim is required and local only.
To keep the full study text for later retrieval, put it in `original`. The compiler
excludes that field from the model payload.

### Connect to a model or agent

Use `selection.text` as evidence for a **local** model in the example above. For an
existing CTXBudgeter prompt, pass the pack through the guarded integration.

```python
from ctxbudgeter import ContextPack

pack = ContextPack(model="claude-sonnet-4.6", token_budget=1500, reserved_output_tokens=300)
pack.add(name="task", content="Describe the association and its limits.", kind="task", required=True)
compiled = selection.compile_pack(pack)
assert selection.text in compiled.prompt
```

The integration copies the pack, preserves its policy, disables truncation on the copy
and checks the evidence text after compilation. Your original pack stays unchanged.
Use `await selection.acompile_pack(pack)` for async callers. CTXBio cannot authorize
other items you add to the pack. Keep them under your own application policy.

### Checkpoint and resume

```python
from pathlib import Path
from ctxbio import Notice, load_ledger, save_checkpoint

path = Path("review.checkpoint.json")
save_checkpoint(ledger, path)
restored = load_ledger(path)
updated = restored.update(Notice(source_id="fictional-paper-a", source_version=1,
                                 change="corrected", reference="erratum-1"))
assert updated.review_queue()[0].action == "check_source"
assert restored.review_queue() == ()
```

An update returns a new ledger. Use the returned state for all subsequent calls.
Keep originals for audit and recompile after a source changes. A previous prompt,
model memory or cache cannot be recalled automatically.

## Batch a review

Try three independent fictional studies with room for just one per call. The example
runs locally without a model. The output lists the claim IDs in each batch.

```python
from ctxbio import Claim, Ledger, Population, compile_batches

studies = tuple(
    Claim(
        claim_id=f"study-{i}", source_id=f"fictional-{i}", source_version=1,
        population=Population(sample_size=n), study_design="survey",
        outcome="reading score", uncertainty="standard error unavailable",
        routes=("agent",),
    )
    for i, n in enumerate((60, 90, 120), start=1)
)
pages = compile_batches(Ledger(claims=studies), route="agent",
                        token_budget=180, reserved_output_tokens=40)
for page in pages:
    print(page.included, page.used_tokens)
assert {key for page in pages for key in page.included} == {c.claim_id for c in studies}
```

Send only `page.text` to an authorized recipient. Dependencies, live conflicts and
required records stay together. Support can repeat across batches. Deduplicate by
`claim_id` before aggregation and check for studies that share participants.
An unavailable claim raises `IntegrityError`. A group too large for one call raises
`BudgetExceededError`. [See the batching rules](https://github.com/Kayariyan28/ctxbio/blob/v0.2.0/docs/guide.md#when-every-study-must-be-reviewed).

## Apply a real notice feed

Obtain a local [Crossref Retraction Watch CSV](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/).
Run `ctxbio review ledger.json --watch retraction_watch.csv --save reviewed.checkpoint.json`.
For a DOI as `source_id`, set `pubmed_id` to a positive integer. For a `PMID:123`
source ID, use `original_doi` for the bare DOI. Verify that the IDs refer to the
same paper. Only the chosen source ID appears in the compiled source field.

For a second check, apply a saved [Europe PMC](https://europepmc.org/RestfulWebService)
`lite` JSON search page to the checkpoint. Repeat for every downloaded page.

```python
import json
from pathlib import Path
from ctxbio import load_ledger

state = load_ledger(Path("reviewed.checkpoint.json"))
page = json.loads(Path("europe-pmc.json").read_text(encoding="utf-8"))
state = state.import_europe_pmc(page["resultList"]["result"])
print(len(state.review_queue()), "claims need review")
```

This reads the `Retracted Publication` label on MED records. A publication
marked `Retraction of Publication` is the notice itself. Both importers work
offline. Record feed versions and rerun them when you add sources. Reinstatements
still require review. [Identifier and refresh rules](https://github.com/Kayariyan28/ctxbio/blob/v0.2.0/docs/guide.md#refresh-sources-and-resume-safely).

Try the [small synthetic CSV](https://github.com/Kayariyan28/ctxbio/blob/main/examples/notices.csv)
with `study.json` from the CLI walkthrough in a cloned repository.

```bash
ctxbio review study.json --watch examples/notices.csv --fail-on-hold
```

Expect exit code 3. This gives a pipeline a way to pause before publishing a synthesis.

## Research results

We compared the two versions on a frozen [Crossref snapshot](https://gitlab.com/crossref/retraction-watch-data/-/tree/b927a7f52bbacbf371eb7135309c580b139f1219)
and 2,300 [Europe PMC records](https://github.com/Kayariyan28/ctxbio/blob/v0.2.0/benchmarks/field/europe-pmc.csv).
A **hold** means the source needs human review. The last two rows use Crossref alone,
before importing the Europe PMC labels.

| Check | 0.1.0 | 0.2.0 |
|---|---:|---:|
| Distinct original identifiers matched | 65,551 / 66,295 | 66,295 / 66,295 |
| Notice records retained for identifiable sources | 68,210 / 69,417 | 69,417 / 69,417 |
| Holds among records Europe PMC labeled retracted | 1,011 / 1,300 (77.8%) | 1,048 / 1,300 (80.6%) |
| Holds among comparison articles without that label | 0 / 1,000 | 0 / 1,000 |

Of the 74,615 notice rows, 5,198 lacked both usable identifiers. **Crossref alone
missed 252 labeled records.** Of the 1,048 holds, 1,047 had an explicit retraction
and one had another notice. Importing the supplied Europe PMC labels then added
252 holds. All 1,300 survived checkpoint restore and stayed out of the compiled
output. This second step tests ingestion of known labels.

**What happens when a review exceeds one context window?** We used the
[48-study writing-to-learn dataset](https://wviechtb.github.io/metadat/reference/dat.bangertdrowns2004.html)
and independently calculated an inverse-variance weighted mean of **0.165626** in R.
The table uses the o200k_base tokenizer and equal omission weights.

| Evidence tokens per call | Studies in one call | Mean from one call | Batches for all 48 | Mean after combining batches |
|---:|---:|---:|---:|---:|
| 512 | 3 | 0.249582 | 16 | 0.165626 |
| 1,024 | 7 | 0.107804 | 7 | 0.165626 |
| 2,048 | 15 | 0.130448 | 4 | 0.165626 |
| 4,096 | 30 | 0.178483 | 2 | 0.165626 |
| 8,192 | 48 | 0.165626 | 1 | 0.165626 |

Every estimate and variance survived batching. At 512 tokens, the complete
review required 16 batches totaling 6,459 evidence tokens before prompt and
response overhead. We calculated these means from the returned records locally.
No model was asked to compute them.

[Methods, baselines and reproduction commands](https://github.com/Kayariyan28/ctxbio/blob/v0.2.0/benchmarks/field/README.md) · [Machine-readable results](https://github.com/Kayariyan28/ctxbio/blob/v0.2.0/benchmarks/field/results.json)

## Limitations

- A missing notice cannot establish that a paper is current. These convenience samples helped develop the changes. Databases can share upstream sources, and no independent reviewers adjudicated the labels.
- A prioritized subset can shift a pooled estimate. Use the complete local data for statistics. Verify the tokenizer and allow for overhead. The heuristic counted 6,447 tokens for the full block, 12 fewer than o200k_base.
- The scanner withheld 194 of 1,000 comparison records when their DOIs resembled phone or card numbers. Using verified PMIDs with local DOI aliases allowed all 1,000 through in this sample. DOI-only records can still trigger false alarms.
- These tests measure software behavior. They do not establish extraction accuracy, improved model reasoning, clinical validity or time saved by researchers.

## CTXBioBench

```bash
ctxbio bench
ctxbio bench --json
```

The first version runs 24 scenarios across two source states, three destinations and
four budgets. Six additional checks cover mandatory refusal, propagation, replay and
negative history. The [reference run](https://github.com/Kayariyan28/ctxbio/blob/main/benchmarks/reference.json)
passed 24/24 scenarios and 6/6 checks using the heuristic counter. These are synthetic
software tests. They do not measure clinical accuracy or model reasoning.

- [Reproduce and interpret the benchmark](https://github.com/Kayariyan28/ctxbio/blob/main/benchmarks/README.md)
- [Run the seven-handoff experiment](https://github.com/Kayariyan28/ctxbio/blob/main/examples/replay.py)
- [Read the algorithm and limitations](https://github.com/Kayariyan28/ctxbio/blob/main/docs/whitepaper.md)

## Troubleshooting

| Symptom | What to check |
|---|---|
| No records selected | Inspect `selection.decisions` privately. Check the route, available budget, outstanding holds and linked evidence. |
| Required group unavailable | Check every supporting source and conflicting record. Resolve the review or authorization before retrying. |
| Budget exceeded | Reserve fewer output tokens or increase the input window. Required evidence stays intact. |
| Retry rejected | Supply a substantive `retry_reason` for a repeated `approach_id`. |
| Checkpoint refused | Include run metadata and choose a new path. Verify the checksum before restoring a backup. |
| Token count differs from the provider | Inspect `selection.tokenizer_backend`. Allow space for provider formatting. Optional `tiktoken` may download public encoding tables on first use. |

## Security, research and contributions

Keep ledgers, reports and checkpoints private. Route labels do not authenticate recipients.
The scanner may miss identifiers. Checksums detect corruption and provide no encryption.
Use synthetic or approved data and read the [security guidance](https://github.com/Kayariyan28/ctxbio/blob/main/SECURITY.md)
before integration. CTXBio is experimental research software.

[Contributor guide](https://github.com/Kayariyan28/ctxbio/blob/main/CONTRIBUTING.md) · [Changelog](https://github.com/Kayariyan28/ctxbio/blob/main/CHANGELOG.md) · [Cite this software](https://github.com/Kayariyan28/ctxbio/blob/main/CITATION.cff) · [Report an issue](https://github.com/Kayariyan28/ctxbio/issues)

For download statistics, search for `ctxbio` on [pepy.tech](https://pepy.tech/).
New releases may take time to appear in the daily PyPI data.

Built by **Karan Chandra Dey** at [K28 Design Lab](https://www.k28art.space).
Powered by [CTXBudgeter](https://github.com/Kayariyan28/ctxbudgeter) for token counting,
sensitive-content scanning and context packs. CTXBio is a separate Python distribution with
its own CLI, benchmarks and releases. [MIT license](https://github.com/Kayariyan28/ctxbio/blob/main/LICENSE).
