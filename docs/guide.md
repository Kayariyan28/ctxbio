# CTXBio · Scientific context integrity

**CTXBio helps research agents remember what a study actually showed, who it studied
and when its findings need another look.** Use it when a review spans many model calls,
when someone needs to repeat an analysis or when the next agent has a smaller context window.

[Try the example](#try-a-fictional-investigation) · [Follow a retraction](#how-a-notice-propagates) · [Python API](#use-in-an-agent-loop) · [Budget rules](#allocate-context) · [Checkpoints](#refresh-sources-and-resume-safely) · [Evaluation](#research-rationale-and-evaluation)

## What CTXBio protects

Imagine handing off a week of research. Your agent has room for one short note.
In the fictional trial below, a summary like *“Y improves X”* loses the age range,
follow-up and uncertainty. A useful handoff would read more like this.

> The trial reported a two-point improvement in X after six weeks among 240 adults
> aged 65–80. The confidence interval was wide. An adjusted analysis of the same
> participants found no difference. The long-term effect is unknown.

That paragraph illustrates the meaning to preserve. CTXBio sends structured records,
one JSON object per line, so another program can check the fields directly.

| Research problem | What you provide | What CTXBio does |
|---|---|---|
| A short summary loses the study population or effect size | Study details, protected fields and required claim IDs | Keeps supplied scientific fields together. Refuses a required group that cannot fit. |
| A conclusion loses its sources | Versioned source IDs and `depends_on` links | Traces the path from evidence through hypotheses, experiments and results to conclusions. |
| A source changes | A notice or local Retraction Watch CSV | Holds the affected records for review and lists the inputs that remain unaffected. |
| An agent repeats an unsuccessful approach | A stable `approach_id` and recorded outcomes | Recalls prior negative findings and requires a reason to retry the same approach. |
| Reports disagree or reuse participants | Comparison groups, conflict links and cohort IDs | Sends each claim with the strongest claim of every opposing direction and the count per direction. Flags shared cohorts. |
| A handoff could expose restricted data | The destinations allowed for each record | Checks permissions and scans the selected fields without blocking statistics, DOIs or registry IDs. Original text stays in the local ledger. |
| A handoff leaves evidence out | `manifest=True` | Appends a line naming omitted authorized records and counting withheld ones. |
| A researcher has reviewed a hold | A reviewer, decision and rationale | Clears or excludes the claim, keeps the decision in the checkpoint and still holds descendants for their own review. |
| Another researcher needs to resume the work | Protocol, code and data versions, parameters and seed | Saves a checkpoint with the evidence history and checks its integrity on restore. |

### Where it fits

A **ledger** is your local collection of findings and the links between them. For each
model call, the **compiler** selects a set of whole records for the requested destination
and token budget. You can send that text directly or add it to a `ContextPack` as one
required item. The ledger stays available for the next call, even when a record is omitted.

If you already use CTXBudgeter for general prompts, tools or memory, keep your current
setup. Opt into `ctxbio` when you have structured research records to manage.
Your application still extracts claims, verifies the science, authorizes recipients and
refreshes the source feed. CTXBio cannot infer missing study details or validate a clinical decision.

## Try a fictional investigation

Install [CTXBio from PyPI](https://pypi.org/project/ctxbio/) in a virtual environment with
Python 3.10 or newer. Use an empty working directory so redirects do not replace existing files.
If you already installed CTXBio from a local clone, skip the first command.

```bash
python -m pip install --upgrade ctxbio
ctxbio demo
ctxbio example > study.json
ctxbio compile study.json --budget 2000 --reserve 300 --route agent
ctxbio example --retracted > updated.json
ctxbio review updated.json --save day-7.json
ctxbio compile day-7.json --budget 2000 --reserve 300 --route agent
```

The first compile returns three records. The second returns just the independent observation.
The private report identifies the source to check, two downstream records to reassess and
the remaining unaffected input. Look for `"pending": 3` in the review and
`"claim_id":"independent"` in the final output. The checkpoint still contains all four
original records. Only three were authorized for the agent before the notice.

The [example ledger](../src/ctxbio/example.json) contains a trial, a secondary analysis of the same participants, a separate observational study and a local synthesis. The [demo](../examples/retraction.py) restores a checkpoint, applies a synthetic retraction and prints the review queue.

| Record | Agent handoff before update | Local use after update |
|---|---|---|
| Trial, ages 65–80 | Included with follow-up and uncertainty | Check source |
| Secondary null analysis | Included with the trial, marked as sharing its cohort | Reassess because it used the trial |
| Observational study, ages 40–60 | Included as an association | Still available |
| Synthesis | Local only | Reassess with the unaffected input identified |

## How a notice propagates

```mermaid
flowchart LR
    N[Retraction notice] --> A[Trial]
    A --> B[Secondary analysis]
    A --> D[Synthesis]
    B --> D
    C[Independent observation] --> D
    classDef hold fill:#fce6d7,stroke:#9c3406,color:#532207
    classDef available fill:#e1f5e7,stroke:#237341,color:#0c4424
    class A,B,D hold
    class C available
```

Arrows show where the evidence was used. A hold travels downstream. It does not flow
backward through the synthesis to the independent observation.

| Operation | Python API | CLI and output |
|---|---|---|
| Load a fixture | `example_ledger(retracted=True)` | `ctxbio example --retracted` writes fictional JSON |
| Open ledger or checkpoint | `load_ledger(path, watch=csv_path)` | `ctxbio review` and `ctxbio compile` accept `--watch` |
| Inspect holds | `state.review_queue()` | `ctxbio review FILE` prints private JSON including negative result IDs |
| Save a snapshot | `save_checkpoint(state, path)` | `ctxbio review FILE --save NEW_PATH` refuses to overwrite files |
| Prepare model input | `compile_scientific(state, token_budget=2000)` | `ctxbio compile FILE -b 2000` writes only authorized JSON Lines |

A successful command exits with code 0. An empty optional selection produces empty stdout.
A refused mandatory bundle or invalid input exits with code 2. For a pipeline gate,
`ctxbio review day-7.json --fail-on-hold` exits with code 3 if any review task
remains, after writing the report and any requested checkpoint. Keep these logs private.
The checkpoint file requests owner-only permissions on POSIX. Use access-controlled
directories on all platforms.

## Use in an agent loop

### Start with your own evidence

This self-contained example builds one fictional record. The compiler must keep it
intact because the record is required. Reduce the budget to 10 to see the refusal.

```python
from ctxbio import Claim, Ledger, Population, compile_scientific

finding = Claim(
    claim_id="obs-1", source_id="fictional-study", source_version=1,
    population=Population(age_range=(40, 60), sample_size=90),
    study_design="observational", outcome="X", intervention="Y",
    inference="association", result_direction="positive", effect_size="r=0.1",
    uncertainty="low precision", limitations=("possible confounding",),
    protected_fields=("age_range", "inference", "effect_size", "limitations"),
    required=True, routes=("local",),
)
local = compile_scientific(Ledger(claims=(finding,)), token_budget=500, route="local")
assert local.included == ("obs-1",)
print(local.text)
```

### Add the bundled investigation to a ContextPack

```python
from ctxbudgeter import ContextPack
from ctxbio import compile_scientific, example_ledger

state = example_ledger()
selection = compile_scientific(state, model="gpt-4.1", token_budget=2000,
                               reserved_output_tokens=300, route="agent")
pack = ContextPack(model="gpt-4.1", token_budget=2000, reserved_output_tokens=300)
assert selection.compile_pack(pack).prompt == selection.text
```

Compile again for every destination, after any change to the ledger, and before reusing a cached context. Replace previous excerpts in the host's active context and caches. CTXBio cannot revoke a copy that has already left the compiler. Keep the ledger and local audit outside any free-form summarization loop. For a live runtime, build the evidence block fresh for the next call.

### Represent the science

- Use a unique immutable `claim_id` per revision. Record `source_id` and a positive `source_version`. Use the original paper DOI as the source ID for automatic matching. Each evidence record requires population information, design, outcome and uncertainty. Mark unreported details explicitly in your inputs. An empty limitations list makes no claim about the absence of limitations.
- Use `protected_fields` for additional mandatory values on a claim or `Protocol.evidence_fields` for all evidence. For example, require age range, sample size, inference, effect size, follow-up and limitations when the protocol depends on them. Values such as `unknown` for direction or `unspecified` for inference fail if explicitly protected. All supplied scientific fields survive selection. The full `original` stays local.
- Record hypotheses, experiments, results and conclusions as distinct nodes with statements. Results and conclusions need upstream IDs in `depends_on`. The graph rejects unknown references, duplicate IDs and dependency cycles.
- Assign a shared `cohort_id` when participant reuse is known. The output warns against counting those records independently. The local audit groups selected IDs by repeated cohort. CTXBio neither infers overlap from text nor calculates pooled effects.
- Connect conflicting findings with `contradicts` in either direction. An explicit link always travels both ways. Assign the same `comparison_id` only to results that merit joint interpretation. When directions differ within the group, each claim brings the strongest sendable claim of every other direction: the highest `omission_risk`, then the largest sample, then the claim ID. Each line reports the count per direction in `comparison_directions`. Set `Protocol(conflict_policy="all")` to make the whole disagreeing group indivisible instead, as in 0.2.0. This is a conservative display rule. A null and a positive estimate may be statistically compatible.
- Append records in the order learned with `state = state.append(claim)`. An append validates only the new claims, so 10,000 single appends take under a second. Compilation and checkpoint restore still revalidate the whole graph. Give every experiment a stable `approach_id`. A later experiment using the same ID after a failed, null, negative or rejected finding needs a nonempty `retry_reason`. Results inherit approach IDs from their directly linked experiments. Use `state.negatives(approach_id)` for local history. An included retry brings prior live negative findings with it. Rejected records describe history and retain their status.

### Allocate context

1. Mark notice-affected claims and their descendants as pending review. Apply per-record destination permissions and scan the projected text with the existing ContextScanner. Any detection blocks that row, avoiding partial redaction of scientific values.
2. Start with `required=True` records and `Protocol.required_ids`. Recursively include dependencies, live conflict peers and prior live negative results for retries. If any mandatory member is unavailable, raise `IntegrityError`. If the resulting text cannot fit after the output reserve, raise `BudgetExceededError`.
3. For optional bundles, rank estimated benefit per token, breaking ties by claim ID. A bundle's benefit is the weighted omission risk avoided minus the weighted estimated latency. Charge shared records only once. Skip additions whose marginal estimated cost outweighs their benefit or exceeds the remaining budget.
4. Recount the final serialized block and undo whole optional additions in reverse order if necessary. The guarded `compile_pack()` and `acompile_pack()` methods disable truncation on a copy and check the evidence before returning.

The reported objective is `used_tokens + risk_weight × omitted_risk + latency_weight × latency_ms`. Risk is summed over all omitted records, including those made unavailable by hard constraints. Defaults are 512 tokens per risk unit and zero latency weight. The caller assigns risk units and latency estimates. These are policy inputs with no clinical calibration. Greedy selection may miss a better combination. The local `decisions` audit maps every claim ID to an inclusion or exclusion reason. Recover its full record with `state.index()[claim_id]`.

Token limits apply to the evidence block under the selected TokenCounter backend. Allow separately for prompts, tools and provider formatting. Check `tokenizer_backend` because the heuristic and proxy tokenizers can differ from actual model usage. An installed tiktoken may fetch public encoding tables on first use. Pre-cache them for disconnected runs. No evidence is submitted to a model or lookup service by CTXBio.

### When every study must be reviewed

`compile_batches` covers every record. By default it refuses if any record is
held or not authorized for the destination. Pass `skip_unavailable=True` to cover
everything that can travel. Each batch's local `withheld` field lists the rest.
The synthetic example below uses the local route.

```python
import json
from ctxbio import compile_batches, example_ledger

ledger = example_ledger()
pages = compile_batches(ledger, token_budget=2500, reserved_output_tokens=200)
records = {}
for page in pages:
    # Send only page.text to the authorized recipient for this call.
    for line in page.text.splitlines():
        row = json.loads(line)
        key = row["claim_id"]
        assert records.setdefault(key, row) == row
assert records.keys() == ledger.index().keys()
```

The compiler works from downstream claims toward their supporting records. Each batch
includes required anchors, dependencies, live conflicts and relevant retry history.
Order inside a batch is dependency-first. Shared inputs can appear repeatedly, so
deduplicate by claim ID and review shared cohorts separately. The compiler returns
all batches together. An unavailable record raises `IntegrityError`. An indivisible
bundle that exceeds the remaining budget raises `BudgetExceededError`. An empty
ledger yields no batches. The planner does not minimize call count. Allow for prompt
overhead and verify the tokenizer before submitting text. Use the complete local
data for statistical analysis, even when individual batches are sent to a model.

### Tell the recipient what was left out

```python
from ctxbio import compile_scientific, example_ledger

selection = compile_scientific(example_ledger(), token_budget=300, route="agent", manifest=True)
print(selection.text.splitlines()[-1])   # {"ctxbio_manifest": {...}}
```

The manifest lists up to 50 omitted claim IDs, but only for records already
authorized and scanned for this route. Pending reviews, exclusions, denied routes
and scanner holds appear only as counts. The manifest counts toward the token
budget. Without `manifest=True`, the output is unchanged from 0.2.0.

## Draft claims from abstracts

Writing claims by hand does not scale past a few dozen papers. `ctxbio.extract`
asks a model to draft them, then checks every draft in code. Which model drafts
is your choice. Verification is the same for all of them.

| Backend | Runs where | Needs | Use when |
|---|---|---|---|
| `ollama` (default) | Your machine | [Ollama](https://ollama.com) and a pulled model, for example `ollama pull qwen3:4b` | Text must not leave the machine, or you want no per-call cost |
| `openai` | A local server (llama.cpp `llama-server`, LM Studio, vLLM) or any hosted OpenAI-compatible API | `--base-url`. For a hosted API, `--api-key-env NAME` | You already serve a model, or prefer another provider |
| `claude` | Anthropic API | `pip install "ctxbio[claude]"` and `ant auth login` or `ANTHROPIC_API_KEY` | You want Claude, with refusal fallbacks for biomedical text |

```bash
ollama pull qwen3:4b
ctxbio extract --pmid 33031652 --pmid 32678530 --out drafts.json \
    --into review.checkpoint.json --save review-2.checkpoint.json

# llama.cpp, LM Studio or vLLM on this machine
ctxbio extract --backend openai --base-url http://localhost:8080/v1 --model local --pmid 33031652 --out drafts.json

# Claude
ctxbio extract --backend claude --pmid 33031652 --out drafts.json
```

Every backend gets the same instructions and the same JSON schema, enforced by
the backend where it can be: Ollama's `format`, OpenAI-style `response_format`,
or Claude's structured output. The model copies numbers and a supporting quote
exactly as printed and never calculates. Code then rejects any draft whose quote
is not verbatim in the abstract (whitespace and PubMed's `+/-` and `degrees`
renderings aside), whose estimate, confidence limits, sample size or ages are
not printed there, or whose significance or direction contradicts its 95%
interval. Code also computes `estimate` and `standard_error` on the analysis
scale (log for ratios) from the copied interval.

Verified drafts become claims with `evidence_status="unreviewed"` and
`routes=("local",)`. No agent sees them until a researcher reviews them and grants
a route. Rejected drafts stay in `drafts.json` with their problems. A backend that
returns malformed JSON is reported for that paper, and the rest continue.
`result_direction` describes the outcome under the intervention: `positive`
means it increased, `negative` that it decreased and `null` that the difference
was not significant, whether or not that is a benefit.

In Python, pass any object with a `name` and a `draft(abstract, focus)` method:

```python
from ctxbio.drafters import OllamaDrafter, OpenAICompatibleDrafter, ClaudeDrafter
from ctxbio.extract import draft_claims

drafts = draft_claims(abstract, source_id="10.1056/NEJMoa2022926", pubmed_id=33031652,
                      drafter=OllamaDrafter("qwen3:4b"))
```

Reasoning models run with thinking off by default. On `qwen3:4b` this took about
10 s per abstract, against about 8 minutes with thinking on. Pass
`OllamaDrafter(model, think=True)` to compare. Pass `comparisons=` to verify saved
output again without a new call. The
[extraction benchmark](../benchmarks/extraction/README.md) scores each backend
against double-annotated trial reports.

## Pool a comparison locally

Give comparable claims a numeric `estimate`, `standard_error` and `measure`
(use `ctxbio.stats.from_ci(1.09, 0.97, 1.23, ratio=True)` for a reported ratio
and interval). Every compilation that sends any member of a `comparison_id` also
sends one `ctxbio_comparison` line. That line holds a random-effects REML estimate,
a 95% interval, τ² and I², computed from every sendable claim with an estimate,
not only those that fit. Pooling is refused, and the line says why, when claims
share a `cohort_id` or use different measures. The estimator matches metafor.

## Connect an agent over MCP

```bash
python -m pip install "ctxbio[mcp]"
claude mcp add ctxbio -- ctxbio mcp review.checkpoint.json --route agent --max-budget 16000
```

Any MCP client works, including LangGraph through `langchain-mcp-adapters` and
LlamaIndex through `llama-index-tools-mcp`.

| Tool | What it does |
|---|---|
| `compile_evidence(token_budget, manifest=True)` | The evidence this route may see, with manifest and comparison summaries |
| `get_records(claim_ids, token_budget)` | Records named in a manifest, with the dependencies and conflicts they need |
| `review_status()` | Holds, exclusions and sources no database has confirmed, for this route only |
| `negative_results(approach_id=None)` | Null, negative, failed or rejected results |
| `propose_claim(claim)` | Only with `--allow-append`. Stored as unreviewed in a new checkpoint |
| `refresh_sources()` | Only with `--allow-refresh`. Queries the four notice sources |

The host fixes the route and the budget ceiling when it starts the server. No
tool accepts a route, and no tool resolves a review. Unavailable IDs come back
without a reason, so the reply cannot reveal private records.



```python
from ctxbio import Ledger, Notice, example_ledger

state = example_ledger()

# A manual hold scoped to one source revision
updated = state.update(Notice(source_id="synthetic-observation", source_version=2,
                              change="superseded", reference="review-17"))
for task in updated.review_queue():
    original = updated.index()[task.claim_id]
    print(task.action, task.claim_id, task.unaffected_inputs)  # trusted local log only

# Preserve this private JSON in trusted storage
checkpoint = updated.checkpoint()
restored = Ledger.restore(checkpoint)
assert restored == updated
```

For bulk updates, refresh a local copy of the [Crossref Retraction Watch CSV](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/) on a schedule controlled by the host. Record its version alongside the run's datasets. Supply it at compilation with `--watch retraction_watch.csv` or persist the resulting snapshot in Python.

```python
from ctxbio import example_ledger

state = example_ledger()  # Substitute your ledger with real source DOIs.
with open("retraction_watch.csv", encoding="utf-8-sig", newline="") as rows:
    state = state.import_watch(rows)
```

Version 0.2.0 accepts original paper DOIs,
`PMID:123` and standard PubMed URLs. Use a DOI as `source_id` with an optional
positive integer `pubmed_id`. Alternatively use a PubMed source ID and supply
`original_doi` as a bare DOI. Both aliases stay in the private checkpoint.
The compiler always sends the chosen source ID through the scanner. The second
form helps when a DOI's numeric suffix looks like contact information. Verify
that both identifiers refer to the same work before linking them.

The CSV needs `RetractionNature` and at least one of `OriginalPaperDOI` or
`OriginalPaperPubMedID`. Zero, bare local numbers and notice identifiers are
never used as original PubMed IDs. Distinct record IDs are preserved.
Corrections, expressions of concern, retractions and reinstatements trigger
review across versions. Rerun the import for new sources. Repeating the same
feed is idempotent. No update automatically clears an earlier hold.

Crossref can miss known records. CTXBio 0.2.0 can also import downloaded
[Europe PMC](https://europepmc.org/RestfulWebService) JSON search results in
`lite` format. For each saved page use the following code.

```python
import json
from pathlib import Path

page = json.loads(Path("europe-pmc.json").read_text(encoding="utf-8"))
state = state.import_europe_pmc(page["resultList"]["result"])
```

The adapter checks MED records with an explicit `Retracted Publication` type.
It distinguishes the affected paper from a notice labeled `Retraction of Publication`.
Other databases are ignored. Keep a record of query scope, pagination and retrieval
date. Neither source proves that an unflagged paper is current. Keep original
0.1.0 checkpoints for rollback. New snapshots include fields that 0.1.0 rejects.

A review task lists its triggering notices and unaffected immediate inputs. Suspension does not assign a false truth value. After human appraisal, record the decision.

```python
state = state.resolve_claim("trial", decision="cleared", reviewer="A. Researcher",
                            rationale="Correction changes an author affiliation only.")
```

`cleared` releases the claim from the notices that held it at that moment.
`excluded` keeps it out of every compilation, with reason `excluded_after_review`.
Descendants inherit every ancestor trigger, even after the ancestor is cleared,
so each derived claim needs its own decision. A notice with a new reference holds
a cleared claim again. To rebuild a conclusion, append a new claim with a fresh
ID and explicit new dependencies, and exclude the old one. `ctxbio resolve`
does the same from the command line and always writes a new checkpoint.

### Refresh from live sources

`ctxbio refresh FILE --save NEW` queries four sources: Crossref's `updated-by`
metadata, Europe PMC, PubMed and OpenAlex. Use `--source` to choose. PubMed reads the
`Retracted Publication` type and the linked retraction, erratum, expression-of-concern,
update and republication records, so papers without a DOI are covered. OpenAlex
reads `is_retracted`. The command sends only the DOIs and PubMed IDs listed by `--dry-run`.

Each lookup is stored as a `SourceCheck`: the identifier, the source, the time and
whether the source knows the paper. A source that failed records nothing.
`ledger.coverage()` and `ctxbio review` list claims that no source has confirmed.
Set `Protocol(max_check_age_days=30)` to withhold evidence that no source has
confirmed within 30 days (`source_unverified`, `source_check_stale`). Evidence
without a DOI or PMID is then withheld as `source_unverifiable`. Pass `as_of=` to
`compile_scientific` for a reproducible clock.
Crossref types map conservatively: retraction, withdrawal, removal and partial
retraction hold as `retracted`. Correction, erratum, corrigendum, addendum and
clarification hold as `corrected`. An expression of concern holds as `concern`,
`new_version` as `superseded`, and any unknown type as `concern`. Every failed
lookup is reported, and the command exits with code 4. Save the report.
An empty answer never shows that a paper is current.

### Trust boundaries

| Material | Handling |
|---|---|
| `selection.text` | Only for the requested route. Default permission is local model use. Explicitly authorize `external` or `agent` per record. Use `routes=()` for archive only. |
| Ledger, checkpoint, review queue, audit and errors | Private. They can contain original text, restricted IDs, parameters and notices. Store with access control and encryption. Never forward the complete compilation object as model input. |
| Research run | Supply protocol and code versions to checkpoint. Include immutable dataset references, parameters, seed and environment for replay. Source data, code and runtime dependencies must remain separately accessible. |

A checkpoint uses a versioned JSON envelope and SHA-256 to detect accidental corruption. Authenticate its origin separately. Restoration verifies the checksum and revalidates the graph. For untrusted callers, the host must control both route selection and record permissions. The scanner can miss identifiers or flag benign strings. Route labels do not authenticate recipients, de-identify patient data or establish regulatory compliance. Use synthetic or appropriately approved research data.

## Research rationale and evaluation

- The [longitudinal health agent framework](https://pmc.ncbi.nlm.nih.gov/articles/PMC13367785/) motivates preserving provenance and uncertainty as state changes over time.
- [Cochrane Handbook chapter 4](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-04) distinguishes studies from their multiple reports. [Chapter 14](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-14) motivates carrying effect estimates, precision and population boundaries together. The compiler does not perform GRADE assessment.
- In the [VITALITY retrospective study](https://www.bmj.com/content/389/bmj-2024-082068.full), removing retracted trials changed pooled effect direction in 8.4% of replicated meta-analyses. This motivates targeted reassessment of downstream dependencies. [Cochrane's update process](https://www.cochrane.org/about-us/news/cochrane-strengthens-systems-manage-retracted-publications-its-published-reviews) also calls for assessing effects on the synthesis.
- From the CTXBio checkout with development dependencies installed, run [the regression suite](../tests/test_bio.py) with `pytest -q tests/test_bio.py` for synthetic integrity checks. These include seven checkpoint cycles, multiple budgets, a late retraction, conflict closure, retry history, privacy leakage checks and replay after corruption. They test software behavior. Evaluating factual extraction, downstream model behavior and scientific decision quality requires a separate curated benchmark and expert review.
