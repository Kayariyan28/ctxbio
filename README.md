<p align="center">
  <img src="https://raw.githubusercontent.com/Kayariyan28/ctxbio/main/docs/ctxbio.svg" width="100%" alt="CTXBio · Scientific context integrity for AI research agents. A retraction affects a secondary analysis and synthesis while independent evidence stays available." />
</p>

# CTXBio

[![Install CTXBio from PyPI](https://img.shields.io/pypi/v/ctxbio?style=for-the-badge&logo=pypi&logoColor=white&label=PyPI&color=0073B7)](https://pypi.org/project/ctxbio/)
[![Total CTXBio downloads on pepy.tech](https://img.shields.io/pepy/dt/ctxbio?style=for-the-badge&label=pepy.tech%20downloads&color=137C65)](https://pepy.tech/projects/ctxbio)
[![Monthly CTXBio downloads on pepy.tech](https://static.pepy.tech/badge/ctxbio/month)](https://pepy.tech/projects/ctxbio)
[![Supported Python versions on PyPI](https://img.shields.io/pypi/pyversions/ctxbio)](https://pypi.org/project/ctxbio/)

[![Tests](https://github.com/Kayariyan28/ctxbio/actions/workflows/test.yml/badge.svg)](https://github.com/Kayariyan28/ctxbio/actions/workflows/test.yml)
[![GitHub release](https://img.shields.io/github/v/release/Kayariyan28/ctxbio)](https://github.com/Kayariyan28/ctxbio/releases)
[![Python](https://img.shields.io/badge/python-3.10–3.14-blue)](https://github.com/Kayariyan28/ctxbio/blob/main/pyproject.toml)
[![MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/Kayariyan28/ctxbio/blob/main/LICENSE)
[![Powered by CTXBudgeter](https://img.shields.io/badge/Powered_by-CTXBudgeter-c1f78d)](https://github.com/Kayariyan28/ctxbudgeter)

**Scientific context integrity for autonomous AI research agents.** CTXBio helps an agent
remember what a study found, who participated, how uncertain the result was and which
conclusions depend on it. When a source changes, the agent can stop using affected claims
while a researcher reviews them.

[Run the demo](#run-the-demo) · [Batch a review](#batch-a-review) · [Resolve a review](#resolve-a-review) · [Refresh live sources](#refresh-from-live-sources) · [Real-data results](#real-data-results) · [Limitations](#limitations) · [Guide](https://github.com/Kayariyan28/ctxbio/blob/main/docs/guide.md) · [CTXBioBench](#ctxbiobench) · [Whitepaper](https://github.com/Kayariyan28/ctxbio/blob/main/docs/whitepaper.md) · [Roadmap](https://github.com/Kayariyan28/ctxbio/blob/main/ROADMAP.md)

## What's new in 0.5.0

**Claim drafting runs on a local open-weights model by default.** `ctxbio extract`
uses Ollama unless you choose another backend, so abstracts never leave your machine
and there is no per-call cost. Any OpenAI-compatible server or hosted API
(`--backend openai`) and Claude (`--backend claude`) are optional. On 529 trial
results labelled by two or more doctors, local `qwen3:4b` read 80.7% correctly,
against 42.7% for keyword rules. The verifier blocked every draft with a number not
printed in the abstract (26% of drafts). It cannot tell a correct reading from a
wrong one, so drafts stay unreviewed until a researcher checks them.
[Extraction benchmark](https://github.com/Kayariyan28/ctxbio/blob/main/benchmarks/extraction/README.md)

## What's new in 0.4.0

**From hand-written JSON to an agent workflow.** 0.4.0 addresses the five limits
named in the [0.3.0 audit](https://github.com/Kayariyan28/ctxbio/blob/main/docs/audit-0.3.0.md).

- **Claims drafted by a model, checked by code.** `ctxbio extract --pmid ...` fetches abstracts and asks `claude-opus-5-5` for structured comparisons. Code then rejects any draft whose quote is not verbatim in the abstract, whose numbers are not printed there, or whose significance contradicts its confidence interval. On double-annotated trial reports, the verifier accepted 98.8% of the evidence quotes doctors marked and 99.84% of printed numbers, and caught 95.6% of altered decimals. Verified drafts enter the ledger as `unreviewed` and local-only. [Extraction benchmark](https://github.com/Kayariyan28/ctxbio/blob/main/benchmarks/extraction/README.md)
- **An MCP server for existing agents.** `ctxbio mcp ledger.json --route agent` works with Claude Code, Claude Desktop, LangGraph and LlamaIndex. The host fixes the route and the budget, and no tool can resolve a review.
- **Disagreement is weighed.** Add `estimate` and `standard_error` to comparable claims. Every handoff then carries a REML pooled estimate computed from all of them, even when only a few fit. On 48 real studies, the four that fit in 1,024 tokens pool to 0.059. The summary line carries 0.2219, metafor's estimate from all 48.
- **Four notice sources and a freshness gate.** `ctxbio refresh` adds PubMed and OpenAlex, both of which cover papers without a DOI, and records which source confirmed each paper and when. `Protocol(max_check_age_days=30)` withholds evidence that no source has confirmed recently.
- **Appends are incremental.** 22,000 single appends take 0.85 s. In 0.3.0, 1,500 took 6 s.

<details><summary>What 0.3.0 changed</summary>

Real papers reached the model for the first time. The 0.2.0 scanner had read DOIs
and confidence intervals as phone numbers. The release also added conflict
representatives, omission manifests, review resolutions, live Crossref and Europe
PMC refresh, and batches that continue after a retraction. See the
[changelog](https://github.com/Kayariyan28/ctxbio/blob/main/CHANGELOG.md).
</details>

[Use your own data](#use-your-own-data) · [Draft claims](#draft-claims-from-abstracts) · [Connect an agent](#connect-an-agent-over-mcp) · [Apply a real notice feed](#apply-a-real-notice-feed)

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
python -m pip install --upgrade ctxbio==0.5.0
ctxbio --version
ctxbio demo
```

If your shell cannot find the command, use `python -m ctxbio demo`.
For a source install, use the [v0.5.0 tag](https://github.com/Kayariyan28/ctxbio/tree/v0.5.0)
with `python -m pip install "ctxbio @ git+https://github.com/Kayariyan28/ctxbio.git@v0.5.0"`
or run `python -m pip install .` inside a local clone.

**Upgrading?** Every version reads earlier ledgers and checkpoints. Earlier
versions reject checkpoints written by newer ones, so keep old checkpoints if you
may need to roll back. In 0.5.0, `ctxbio extract` drafts with a local Ollama model
unless you pass `--backend claude` or `--backend openai`. Optional extras are
`ctxbio[claude]` (Anthropic SDK, also available as `ctxbio[extract]`),
`ctxbio[mcp]` (MCP server) and `ctxbio[tiktoken]`.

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
| Conflicting findings | Link contradictions, define comparable outcomes and mark shared cohorts. Every sent claim brings the strongest claim of each opposing direction and the full count. |
| Destination controls | Allow a record for `local`, `agent` or `external` use. An empty allowlist keeps it out of every model call. A science-aware scanner blocks contact details and secrets without blocking statistics. |
| Reproducible checkpoints | Capture source revisions, protocol, code, data versions, parameters, seed and feed retrieval dates. Restore the graph and verify the checksum. |
| Recoverable omissions | Add `manifest=True`. The recipient learns which authorized records were left out and how many were withheld. |
| Review resolution | Record who cleared or excluded a held claim and why. Each decision stays in the checkpoint. |
| Drafted claims | `ctxbio extract` drafts from abstracts with a model. Code verifies quotes, numbers and significance, and stores drafts as unreviewed. |
| Pooled comparisons | Give claims `estimate`, `standard_error` and `measure`. Each handoff carries a REML estimate over all of them. |
| Agent integration | `ctxbio mcp` serves the ledger over MCP with a route the host fixes. |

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
| `ctxbio compile FILE -b TOKENS [--reserve N] [--model MODEL] [--route ROUTE] [--watch CSV] [--manifest]` | Select eligible records for this request | Only the authorized recipient |
| `ctxbio batches FILE -b TOKENS --out NEW_DIR [--route ROUTE] [--skip-unavailable]` | Write a complete review as numbered JSONL batches | Only the authorized recipient |
| `ctxbio resolve FILE --claim ID --decision cleared\|excluded --reviewer NAME --rationale TEXT --save NEW_FILE` | Record a researcher decision on a held claim | Private checkpoint |
| `ctxbio refresh FILE --save NEW_FILE [--source NAME ...] [--dry-run]` | Query Crossref, Europe PMC, PubMed and OpenAlex with DOIs and PMIDs only | Private checkpoint and report |
| `ctxbio extract --pmid ID ... --out NEW_JSON [--backend ollama\|openai\|claude] [--into FILE --save NEW_FILE]` | Draft claims from abstracts with a local or hosted model, and verify them in code | Private drafts and checkpoint |
| `ctxbio mcp FILE --route ROUTE [--max-budget N] [--allow-append] [--allow-refresh]` | Serve the ledger to an agent over MCP (stdio) | Only the fixed route |
| `ctxbio bench [--json]` | Run the synthetic regression suite | Local report or CI |

Use `--help` on any command. Exit codes are 0 for success, 1 for a failed benchmark,
2 for invalid input or refusal, 3 when `review --fail-on-hold` finds pending tasks,
and 4 when `refresh` saved a checkpoint but some lookups failed.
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

Send only `page.text` to an authorized recipient. Dependencies, opposing-direction
representatives and required records stay together. After a retraction, pass
`skip_unavailable=True` to cover every record that can still travel. Each batch's
local `withheld` audit lists the rest. Support can repeat across batches. Deduplicate by
`claim_id` before aggregation and check for studies that share participants.
An unavailable claim raises `IntegrityError`. A group too large for one call raises
`BudgetExceededError`. [See the batching rules](https://github.com/Kayariyan28/ctxbio/blob/main/docs/guide.md#when-every-study-must-be-reviewed).

## Resolve a review

A hold asks a researcher to look. It does not decide the outcome. Record the decision
so the next agent sees the claim again, or never sees it.

```python
from ctxbio import Claim, Ledger, Notice, Population, compile_scientific

paper = Claim(claim_id="trial", source_id="10.5555/fictional-trial", source_version=1,
              population=Population(sample_size=200), study_design="randomized_trial",
              outcome="X", uncertainty="95% CI 0.71 to 0.98", routes=("agent",))
review = Claim(claim_id="summary", source_id="lab/notes", source_version=1, kind="conclusion",
               statement="Y lowered X.", depends_on=("trial",), routes=("agent",))
state = Ledger(claims=(paper, review)).update(
    Notice(source_id="10.5555/fictional-trial", change="corrected", reference="erratum-1"))

state = state.resolve_claim("trial", decision="cleared", reviewer="A. Researcher",
                            rationale="Erratum fixes an affiliation only.")
assert [t.claim_id for t in state.review_queue()] == ["summary"]   # still needs its own review
state = state.resolve_claim("summary", decision="cleared", reviewer="A. Researcher",
                            rationale="Conclusion does not depend on the corrected text.")
assert compile_scientific(state, token_budget=2000, route="agent").included == ("trial", "summary")
```

Use `decision="excluded"` to keep a claim out of every compilation. Resolutions are
stored in checkpoints. A later notice with a new reference holds the claim again.
From the CLI, run `ctxbio resolve day-7.json --claim trial --decision cleared --reviewer "A. Researcher" --rationale "..." --save day-8.json`.

## Draft claims from abstracts

By default a local open-weights model drafts, so no text leaves your machine.

```bash
ollama pull qwen3:4b                # once; https://ollama.com
ctxbio extract --pmid 33031652 --pmid 32678530 --out drafts.json \
    --into day-9.json --save day-10.json
```

Any OpenAI-compatible server or hosted API works through `--backend openai`, and
Claude through `--backend claude`:

```bash
ctxbio extract --backend openai --base-url http://localhost:8080/v1 --model local --pmid 33031652 --out drafts.json
ctxbio extract --backend openai --base-url https://api.example.com/v1 --model NAME --api-key-env EXAMPLE_API_KEY --pmid 33031652 --out drafts.json
python -m pip install "ctxbio[claude]" && ctxbio extract --backend claude --pmid 33031652 --out drafts.json
```

Whichever model drafts, it copies numbers and a supporting quote for each
comparison, and never calculates. Code rejects any draft whose quote or numbers are not printed in the
abstract, or whose significance or direction contradicts its confidence interval.
Code also computes the analysis-scale estimate and standard error. Rejected drafts
stay in `drafts.json` with the reasons. Verified ones join the ledger as
`unreviewed`, with `routes=("local",)`, until a researcher reviews them and grants
a route. With Claude, server-side refusal fallbacks are on, because biomedical
text can trigger safety screening. [Backend details](https://github.com/Kayariyan28/ctxbio/blob/main/docs/guide.md#draft-claims-from-abstracts)

## Connect an agent over MCP

```bash
python -m pip install "ctxbio[mcp]"
claude mcp add ctxbio -- ctxbio mcp day-10.json --route agent --max-budget 16000
```

The agent gets `compile_evidence`, `get_records`, `review_status` and
`negative_results`. `get_records` fetches the records a manifest says were left out.
`--allow-append` adds `propose_claim`, which always stores drafts as unreviewed,
and `--allow-refresh` adds `refresh_sources`. The route and budget ceiling are set
by the host, and no tool resolves a review. LangGraph and LlamaIndex connect
through their MCP adapters.

## Refresh from live sources

```bash
ctxbio refresh day-8.json --dry-run                 # shows the DOIs and PMIDs that would be sent
ctxbio refresh day-8.json --save day-9.json         # Crossref, Europe PMC, PubMed, OpenAlex
```

PubMed adds the `Retracted Publication` type and the linked retraction, erratum,
expression-of-concern, update and republication records, including papers
without a DOI. OpenAlex adds `is_retracted`. Every lookup is stored with its time,
and `ctxbio review` lists papers that no source has confirmed. Add
`Protocol(max_check_age_days=30)` to withhold evidence not confirmed in 30 days.
Crossref's `updated-by` metadata includes Retraction Watch records and
publisher-deposited corrections, expressions of concern and retractions.
Records with a Retraction Watch ID deduplicate against the CSV. Unknown update
types hold conservatively as a concern. The retrieval time goes into
`run.datasets`. A failed lookup exits with code 4 and is listed in the report.
In Python, use `from ctxbio.sources import refresh` and then
`state, report = refresh(state)`. Only `ctxbio.sources`, `ctxbio extract` and
`ctxbio mcp --allow-refresh` use the network, and only when called.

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
still require review. [Identifier and refresh rules](https://github.com/Kayariyan28/ctxbio/blob/main/docs/guide.md#refresh-sources-and-resume-safely).

Try the [small synthetic CSV](https://github.com/Kayariyan28/ctxbio/blob/main/examples/notices.csv)
with `study.json` from the CLI walkthrough in a cloned repository.

```bash
ctxbio review study.json --watch examples/notices.csv --fail-on-hold
```

Expect exit code 3. This gives a pipeline a way to pause before publishing a synthesis.

## Real-data results

[Full methods, tables and reproduction commands](https://github.com/Kayariyan28/ctxbio/blob/main/benchmarks/real/README.md) · [results.json](https://github.com/Kayariyan28/ctxbio/blob/main/benchmarks/real/results.json)

| Real-data check | 0.2.0 | 0.3.0 and later |
|---|---:|---:|
| Records sent from 13 real COVID-19 and PREDIMED claims | **0** | 13 |
| Retracted papers flagged by the RW CSV, Crossref, Europe PMC, PubMed and OpenAlex | 3 / 3 (CSV only) | 3 / 3 in each of 5 sources, 0 false flags |
| Confidence-interval statements wrongly withheld (901 from 2,196 RCT abstracts) | 87 (9.7%) | 1 (0.11%) |
| Injected phone, email and card numbers blocked | — | 901 / 901 each |
| BCG meta-analysis (13 disagreeing trials) sent at 512 / 1,024 / 2,048 tokens | 0 / 0 / 0 | 3 / 6 / 13 |
| Complete 48-study review at 2,048 tokens per batch | refused | 6 batches, REML equals metafor |
| Complete review of 22,000 nodes against the full feed | — | 6.6 s, 10,000 / 10,000 flagged, 0 false |
| Pooled estimate in a 1,024-token call (48 studies, 4 fit) | — | 0.2219, equal to metafor on all 48 (0.4.0) |
| Doctor-marked quotes / printed numbers accepted by the extraction verifier | — | 98.8% / 99.84%, with 95.6% of altered decimals caught (0.4.0) |

Both Surgisphere papers and PREDIMED 2013 were held. The agent's hydroxychloroquine
conclusion was held with RECOVERY and Solidarity listed as unaffected inputs.
Dexamethasone and the republished PREDIMED report stayed available. After a
recorded review, the revised conclusions were compiled with no pending holds.

### Earlier field evaluation (0.2.0)

The [0.2.0 field evaluation](https://github.com/Kayariyan28/ctxbio/blob/v0.2.0/benchmarks/field/README.md)
matched 66,295 of 66,295 distinct original identifiers in a frozen Crossref snapshot.
It also tested 2,300 Europe PMC records and batching of the 48-study writing-to-learn
dataset. Those results still apply to identifier matching. Its probes used placeholder
text, which is why they did not expose the scanner problem fixed in 0.3.0.

## Limitations

- A missing notice cannot establish that a paper is current. These convenience samples helped develop the changes. Databases can share upstream sources, and no independent reviewers adjudicated the labels.
- A prioritized subset can shift a pooled estimate. Use the complete local data for statistics. Verify the tokenizer and allow for overhead. The heuristic counted 6,447 tokens for the full block, 12 fewer than o200k_base.
- The scanner is a safety net, not de-identification. It still blocks integer sequences shaped like phone numbers, such as a drug code followed by a dose. It can miss identifiers in unusual formats.
- Representatives make disagreement visible. They do not weigh it. Each record reports the count per direction, but a single call can still shift a pooled estimate.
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

Download statistics: [pepy.tech/projects/ctxbio](https://pepy.tech/projects/ctxbio).
New releases can take a day to appear in PyPI's download data.

Built by **Karan Chandra Dey** at [K28 Design Lab](https://www.k28art.space).
Powered by [CTXBudgeter](https://github.com/Kayariyan28/ctxbudgeter) for token counting,
sensitive-content scanning and context packs. CTXBio is a separate Python distribution with
its own CLI, benchmarks and releases. [MIT license](https://github.com/Kayariyan28/ctxbio/blob/main/LICENSE).
