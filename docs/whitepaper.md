# CTXBio · Preserving evidence under a context budget

**Technical whitepaper, version 0.1.0 · addendum for 0.3.0 in section 8** · Karan Chandra Dey · K28 Design Lab · December 2026

## Abstract

A long-running research agent can retain a numerical estimate while losing the
population, uncertainty or source that makes the estimate interpretable. CTXBio
represents selected scientific evidence as complete versioned records. It constrains
selection by recorded dependencies, competing findings, eligibility, destination
authorization and a token ceiling. A source update generates local review tasks.
We describe a deterministic greedy implementation and a reproducible synthetic
evaluation. The results establish behavior on the supplied cases. Clinical utility,
scientific truth and factual extraction accuracy remain open evaluation questions.

## 1. Design question

What information must accompany a result each time an agent uses it? The
[Cochrane Handbook on multiple reports](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-04)
motivates recording shared study populations. Its [guidance on certainty](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-14)
motivates preserving imprecision and study limitations. In the [VITALITY retrospective study](https://www.bmj.com/content/389/bmj-2024-082068.full),
excluding retracted trials changed pooled effect direction in 8.4% of replicated
meta-analyses. A system should identify affected downstream work while leaving room
for expert review. The estimate from that study is not a risk parameter in CTXBio.

## 2. Representation

Let a ledger contain a finite set of immutable claims V, source revisions, a
protocol, notices and optional run metadata. A directed dependency from a derived
record to each parent defines a directed acyclic graph. Validation rejects dangling
IDs, cycles and duplicate claim keys. A separate symmetric relation joins explicitly
conflicting live claims and comparable findings with different directions. Shared
cohort identifiers generate warnings, without assumptions about independence or
the statistical significance of disagreement.

A scope-limited notice targets a particular source version. An unversioned notice
targets every revision of the source. The review queue traverses claims in dependency
order. Each claim inherits its parents' triggers and adds its own. No propagation
occurs along the conflict relation. A conclusion with remaining inputs still needs review.
The [Retraction Watch adapter](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/)
matches the original paper DOI in a caller-supplied snapshot. No record of a notice
is insufficient evidence of source freshness.

## 3. Selection objective

Let S be the selected set, T the token count of the final JSON Lines, B the input
allowance after output reserve, r the curator-supplied omission weight and l the
estimated latency for each record. The optimization target is

$$
J(S) = T(S) + \lambda \sum_{i \in V \setminus S} r_i + \gamma \sum_{i \in S} l_i.
$$

The default weights are 512 tokens per risk unit and zero tokens per millisecond.
Unavoidable omissions contribute a constant term. The score is a prioritization
device with no calibrated clinical meaning. The latency term uses supplied estimates.
It does not measure wall time.

For each root, take the transitive closure of its dependencies, live conflict
neighbors and eligible historical retry links. Every included record must carry
all required members of this closure, satisfy destination and scanner checks,
and remain outside review holds. Require the closure of all mandatory roots and
enforce T(S) ≤ B. A missing protected value invalidates input. Insufficient room
or authorization for a mandatory group refuses compilation.

## 4. Algorithm and limits

1. Validate the graph, derive holds and project permitted fields. Exclude raw originals.
2. Compute the required closure and count its complete serialization.
3. Rank optional groups by weighted avoided omission cost less latency penalty,
   divided by estimated tokens. Break ties by ID. Charge shared records once.
4. Add a whole group only if its incremental estimated benefit exceeds cost and
   its estimated size fits. Recount the result. Pop whole additions in reverse
   order until it fits the selected counter.

The union of closed groups is closed. Reverse rollback restores an earlier union
because each addition records only newly included nodes. The required set already
fit before any optional addition. The final serialization is checked against the
selected tokenizer. Provider-specific wrapping can still require additional headroom.

The algorithm is heuristic. Even independent claims resemble 0–1 knapsack under
a token budget. A static ranking can miss a better combination when groups overlap.
For n nodes and m combined links, a single closure costs O(n+m). Computing and
retaining all closures can take O(n(n+m)) traversal time and O(n²) membership
storage, excluding sorting, notice paths, serialization and tokenization.
Dense comparison groups can themselves generate quadratically many links.

## 5. Architecture and interoperability

The host supplies curated records and versions. CTXBio owns validation, scientific
relationships, notices, routing and checkpoints. [CTXBudgeter](https://github.com/Kayariyan28/ctxbudgeter)
supplies counting, scanner and pack primitives. A guarded pack integration forks
the caller's pack, restores its policy, disables truncation and verifies the
returned evidence. Both synchronous and asynchronous paths are tested with
CTXBudgeter 0.4.1. Recompile after every relevant source change. Old prompts
and downstream caches remain the host's responsibility.

## 6. Reproducible experiment

Run `ctxbio bench --json` and `python examples/replay.py` using the
[reproduction protocol](../benchmarks/README.md). The fixture deliberately
mixes one cohort with conflicting analyses and an independent observation.
The initial 2,000-token agent context contained three records. Following
retraction it contained one. Three claims were suspended and four originals
remained recoverable. With the heuristic backend all 24 scenarios and six
additional checks passed. An empty compiler and a qualifier-altering compiler
both failed the regression benchmark. A second experiment added seven successive
conclusions, saved and restored each state, then applied a correction. Ten
records required review and the independent observation remained available.

These measurements are a regression baseline on synthetic fixtures. They do
not establish comparative superiority, safety on patient data or effectiveness
of any intervention. A useful next study would independently annotate a public
corpus, preregister acceptable qualifier loss, compare selection against an
exact small-graph solver and measure downstream errors under blinded review.

## 7. Reuse

Source code and fixtures are distributed under the [MIT license](../LICENSE).
See [CITATION.cff](../CITATION.cff) for versioned citation metadata and the
[security policy](../SECURITY.md) for trust assumptions.

## 8. Addendum for 0.3.0

**Conflict representatives.** Under the 0.1 relation, a comparison group of size k
with two or more directions forms one connected component. Every closure is the
whole group, so a 48-study review was indivisible. In 0.3.0 the default relation
is directed. For each claim c in a disagreeing group and each other direction d,
c links to one representative r(d). That is the sendable claim of direction d
with the highest omission risk, then the largest sample, then the smallest ID.
The closure of any claim therefore has at most one member per direction plus its
own dependencies. Any selected subset of the group still shows every direction.
Each line carries the count per direction, so the size of the disagreement is
visible even when a representative stands in for it. The undirected clique is
kept as `conflict_policy="all"`.

**Omission manifest.** The objective J(S) penalizes omitted risk, but in 0.1 the
recipient could not observe omission. With `manifest=True`, the serialized output
ends with a line naming omitted authorized IDs (up to 50) and counting withheld
records by reason. It is included in T(S) and in the rollback loop.

**Resolutions.** Let N(v) be the triggers of v after inheritance. A resolution
for v removes the triggers whose identity it names from v only. Descendants keep
N(v) through inheritance. Exclusion places v in a held set that propagates by the
existing closure rule. Identity is the Retraction Watch record ID and notice type
when present, otherwise the notice itself.

**Evaluation.** Section 6 used one synthetic fixture. The
[real-data evaluation](../benchmarks/real/README.md) uses 13 claims curated from
published papers, three independent notice sources, 783 confidence-interval
statements from 2,196 trial abstracts, two public meta-analyses checked against
metafor and a 22,000-node timing study.
