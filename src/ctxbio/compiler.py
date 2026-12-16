"""Constraint-first selection of complete, route-authorized evidence bundles."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass

from ctxbudgeter import (
    BudgetExceededError,
    CompiledPack,
    ContextItem,
    ContextPack,
    TokenCounter,
)
from pydantic import StrictInt

from .ledger import Ledger
from .scan import findings
from .schema import Claim, Record, Route


class IntegrityError(ValueError):
    """Mandatory evidence is unavailable or cannot be routed intact."""


class Compilation(Record):
    """Only text is for the destination. The audit stays local."""

    text: str
    used_tokens: int
    tokenizer_backend: str
    route: Route
    included: tuple[str, ...]
    decisions: tuple[tuple[str, str], ...]
    shared_cohorts: tuple[tuple[str, tuple[str, ...]], ...]
    omitted_risk: float
    latency_ms: float
    objective: float

    def _prepare(self, pack: ContextPack, name: str) -> ContextPack:
        """Isolate evidence compilation from caller settings that permit truncation."""
        if not self.text:
            raise IntegrityError("no evidence selected")
        # CTXBudgeter 0.4.1 can truncate even a non-compressible required item.
        # Its fork copies the compiler config but does not inherit the policy.
        child = pack.fork()
        if pack.policy is not None:
            child.set_policy(pack.policy)
        child.config.allow_truncation = False
        child.add_item(
            ContextItem(
                name=name,
                content=self.text,
                kind="data",
                required=True,
                compressible=False,
                compressed_content=None,
                sensitivity="internal",
                source="ctxbio",
                priority=100,
                freshness=1.0,
                relevance=1.0,
                cache_policy="dynamic",
                metadata={"ctxbudgeter.atomic": True, "route": self.route},
            )
        )
        return child

    def _verify(self, compiled: CompiledPack, name: str) -> CompiledPack:
        items = [item for item in compiled.included_items if item.name == name]
        if len(items) != 1 or items[0].effective_content() != self.text:
            raise IntegrityError("evidence changed during pack compilation")
        return compiled

    def compile_pack(
        self, pack: ContextPack, *, name: str = "ctxbio", task: str | None = None
    ) -> CompiledPack:
        """Compile a copy with truncation disabled and verify the final evidence bytes."""
        return self._verify(self._prepare(pack, name).compile(task=task), name)

    async def acompile_pack(
        self, pack: ContextPack, *, name: str = "ctxbio", task: str | None = None
    ) -> CompiledPack:
        """Async equivalent of compile_pack, including the same integrity check."""
        return self._verify(await self._prepare(pack, name).acompile(task=task), name)


class _Request(Record):
    route: Route
    budget: StrictInt
    reserved: StrictInt


_DIRECTIONS = ("positive", "negative", "null", "mixed")


def _peers(
    index: dict[str, Claim], live: set[str], preferred: set[str], policy: str
) -> tuple[dict[str, set[str]], dict[str, dict[str, int]]]:
    """Symmetric links among live claims. Only the curator defines comparability.

    Returns the links and, for each comparison group that disagrees, how many
    sendable claims point in each direction, so a recipient sees the full split.
    """
    peers: dict[str, set[str]] = defaultdict(set)
    groups: dict[str, dict[str, list[Claim]]] = defaultdict(lambda: defaultdict(list))
    for key, c in index.items():
        if key not in live:
            continue
        for peer in c.contradicts:
            if peer in live:
                peers[key].add(peer)
                peers[peer].add(key)
        if c.comparison_id and c.result_direction in _DIRECTIONS:
            groups[c.comparison_id][c.result_direction].append(c)
    summary: dict[str, dict[str, int]] = {}
    for comparison, by_direction in groups.items():
        if len(by_direction) < 2:
            continue
        summary[comparison] = {
            d: sum(c.claim_id in preferred for c in claims)
            for d, claims in sorted(by_direction.items())
        }
        if policy == "all":
            reps = dict(by_direction)
        else:
            # The most informative sendable claim speaks for each direction.
            reps = {
                d: [
                    min(
                        claims,
                        key=lambda c: (
                            c.claim_id not in preferred,
                            -c.omission_risk,
                            -((c.population and c.population.sample_size) or 0),
                            c.claim_id,
                        ),
                    )
                ]
                for d, claims in by_direction.items()
            }
        # Links are directed: including a claim requires the opposing
        # representatives, but a representative does not require every claim
        # that points to it. Under ``all`` every pair links both ways.
        for direction, claims in by_direction.items():
            for c in claims:
                for other, chosen in reps.items():
                    if other != direction:
                        peers[c.claim_id].update(r.claim_id for r in chosen)
    return peers, summary


# Only scientific fields can reach the destination. New local fields stay private by default.
_FIELDS = {
    "claim_id",
    "source_id",
    "source_version",
    "kind",
    "statement",
    "population",
    "study_design",
    "intervention",
    "comparator",
    "outcome",
    "result_direction",
    "inference",
    "effect_size",
    "uncertainty",
    "limitations",
    "follow_up",
    "method",
    "evidence_status",
    "source_integrity",
    "cohort_id",
    "depends_on",
    "comparison_id",
    "approach_id",
    "retry_reason",
}


def _render(
    c: Claim,
    peers: set[str],
    history: tuple[str, ...],
    directions: dict[str, int] | None = None,
) -> str:
    row = c.model_dump(mode="json", include=_FIELDS, exclude_none=True)
    if peers:
        row["conflicting_claims"] = sorted(peers)
    if directions:
        row["comparison_directions"] = directions
    if history:
        row["prior_negative_results"] = history
    if c.cohort_id:
        row["independence"] = "do not count matching cohort IDs independently"
    return json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _closure(roots: set[str], links: dict[str, set[str]]) -> set[str]:
    pending = list(roots)
    result = set()
    while pending:
        key = pending.pop()
        if key not in result:
            result.add(key)
            pending.extend(links[key])
    return result


@dataclass(frozen=True)
class _Candidate:
    root: str
    bundle: set[str]
    density: float


@dataclass
class _Plan:
    state: Ledger
    order: tuple[str, ...]
    available: int
    counter: TokenCounter
    required: set[str]
    links: dict[str, set[str]]
    lines: dict[str, str]
    reasons: dict[str, str]


def _prepare(
    ledger: Ledger, token_budget: int, reserved_output_tokens: int, model: str, route: Route
) -> _Plan:
    request = _Request(route=route, budget=token_budget, reserved=reserved_output_tokens)
    if request.budget <= 0 or not 0 <= request.reserved <= request.budget:
        raise ValueError("invalid token budget or output reserve")
    available = request.budget - request.reserved
    state = Ledger.model_validate(ledger)
    index = state.index()
    order = state.order()
    held = state.held()
    reasons: dict[str, str] = dict(held)
    for key, claim in index.items():
        if key in reasons:
            continue
        if request.route not in claim.routes:
            reasons[key] = "route_denied"
        elif findings(_render(claim, set(), ())):
            reasons[key] = "scanner_denied"
    preferred = set(index).difference(reasons)
    live = set(index).difference(held)
    peers, summary = _peers(index, live, preferred, state.protocol.conflict_policy)
    history = {
        k: tuple(i for i in ids if i not in held) for k, ids in state.retry_history().items()
    }
    links = {k: peers[k].union(c.depends_on, history.get(k, ())) for k, c in index.items()}
    counter = TokenCounter(model)
    required = set(state.protocol.required_ids)
    lines: dict[str, str] = {}
    for key, claim in index.items():
        if claim.required:
            required.add(key)
        if key not in preferred:
            continue
        group = summary.get(claim.comparison_id) if claim.comparison_id else None
        line = _render(claim, peers[key], history.get(key, ()), group)
        if findings(line):
            reasons[key] = "scanner_denied"
        else:
            lines[key] = line

    return _Plan(state, order, available, counter, required, links, lines, reasons)


def _withheld(plan: _Plan) -> dict[str, str]:
    """Records that cannot travel, including those whose bundle cannot travel."""
    blocked = dict(plan.reasons)
    for key in plan.order:
        if key not in blocked and not _closure({key}, plan.links).issubset(plan.lines):
            blocked[key] = "unavailable_support_or_conflict"
    return blocked


_MANIFEST_IDS = 50


def _manifest(plan: _Plan, selected: set[str], reasons: dict[str, str]) -> str:
    """A routable note that more evidence exists, so omission is never silent.

    Only IDs already authorized and scanned for this route are listed. Records
    withheld for review, permissions or scanning appear only as counts.
    """
    omitted = [k for k in plan.order if k in plan.lines and k not in selected]
    withheld: dict[str, int] = defaultdict(int)
    for key in plan.order:
        if key not in plan.lines:
            withheld[reasons.get(key, "unavailable")] += 1
    body: dict[str, object] = {
        "records_in_ledger": len(plan.order),
        "records_sent": len(selected),
    }
    if omitted:
        body["omitted_sendable"] = omitted[:_MANIFEST_IDS]
    if len(omitted) > _MANIFEST_IDS:
        body["omitted_sendable_more"] = len(omitted) - _MANIFEST_IDS
    if withheld:
        body["withheld"] = dict(sorted(withheld.items()))
    if omitted or withheld:
        body["note"] = (
            "Incomplete selection. Do not treat it as all available evidence. "
            "Request omitted records by claim_id."
        )
    return json.dumps(
        {"ctxbio_manifest": body}, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


class EvidenceBatch(Record):
    """One complete handoff in an exhaustive review. Only text goes to the recipient.

    ``withheld`` is a local audit of records skipped with ``skip_unavailable``.
    """

    text: str
    included: tuple[str, ...]
    used_tokens: int
    tokenizer_backend: str
    route: Route
    withheld: tuple[tuple[str, str], ...] = ()


def compile_batches(
    ledger: Ledger,
    *,
    token_budget: int,
    reserved_output_tokens: int = 0,
    model: str = "claude-sonnet-4.6",
    route: Route = "local",
    skip_unavailable: bool = False,
) -> tuple[EvidenceBatch, ...]:
    """Cover every record or refuse before returning any text.

    Repeat mandatory records and supporting evidence as needed. Aggregate by
    claim ID across batches to avoid counting repeated context as new findings.
    With ``skip_unavailable=True``, cover every record that can travel, for
    example after a retraction, and list the rest in each batch's ``withheld``.
    """
    plan = _prepare(ledger, token_budget, reserved_output_tokens, model, route)
    blocked = _withheld(plan)
    if blocked and not skip_unavailable:
        raise IntegrityError("complete review requires every record to be available for this route")
    rank = {k: i for i, k in enumerate(plan.order)}
    anchors = _closure(plan.required, plan.links)
    if not anchors.isdisjoint(blocked):
        raise IntegrityError("mandatory evidence bundle unavailable for this route")
    audit = tuple((k, blocked[k]) for k in plan.order if k in blocked)

    def batch(keys: set[str]) -> EvidenceBatch:
        ids = tuple(sorted(keys, key=rank.__getitem__))
        text = "\n".join(plan.lines[k] for k in ids)
        return EvidenceBatch(
            text=text,
            included=ids,
            route=route,
            tokenizer_backend=plan.counter.backend,
            used_tokens=plan.counter.count(text),
            withheld=audit,
        )

    # Counting the whole growing batch for every root is quadratic. Estimate from
    # per-line counts and recount exactly only near the limit or at a page break.
    costs = {k: plan.counter.count(line + "\n") for k, line in plan.lines.items()}

    def size(keys: set[str]) -> int:
        estimate = sum(costs[k] for k in keys)
        if estimate + 2 * len(keys) + 8 <= plan.available:
            return estimate
        return batch(keys).used_tokens

    pages = []
    covered: set[str] = set()
    current: set[str] | None = None
    # Start at downstream roots so a long chain is considered as one unit,
    # rather than repeatedly sending increasingly long prefixes of the chain.
    sendable = [c for c in plan.state.claims if c.claim_id not in blocked]
    parents = {p for c in sendable for p in c.depends_on}
    roots = [c.claim_id for c in sendable if c.claim_id not in parents]
    for key in roots:
        if key in covered:
            continue
        group = _closure({key}, plan.links) | anchors
        candidate = (current or anchors) | group
        used = size(candidate)
        if used > plan.available and current is not None:
            pages.append(batch(current))
            candidate = group
            used = size(candidate)
        if used > plan.available:
            raise BudgetExceededError(
                f"complete review needs at least {used} tokens for one bundle, {plan.available} available"
            )
        current = candidate
        covered.update(group)
    if current is not None:
        pages.append(batch(current))
    if any(page.used_tokens > plan.available for page in pages):
        raise BudgetExceededError("token estimate exceeded the budget; reduce the budget slightly")
    return tuple(pages)


def compile_scientific(
    ledger: Ledger,
    *,
    token_budget: int,
    reserved_output_tokens: int = 0,
    model: str = "claude-sonnet-4.6",
    route: Route = "local",
    manifest: bool = False,
) -> Compilation:
    """Compile JSON Lines for one destination. Refuse unsafe mandatory compression.

    With ``manifest=True`` a final ``ctxbio_manifest`` line tells the recipient
    which authorized records were left out and how many were withheld, so an
    incomplete handoff is never mistaken for all of the evidence.
    """
    plan = _prepare(ledger, token_budget, reserved_output_tokens, model, route)
    state, order, available, counter = plan.state, plan.order, plan.available, plan.counter
    required, links, lines, reasons = plan.required, plan.links, plan.lines, plan.reasons
    index = state.index()
    protocol = state.protocol

    def render(keys: set[str]) -> str:
        body = "\n".join(lines[k] for k in order if k in keys)
        if not manifest:
            return body
        note = _manifest(plan, keys, reasons)
        return body + "\n" + note if body else note

    selected = _closure(required, links)
    if not selected.issubset(lines):
        raise IntegrityError("mandatory evidence bundle unavailable for this route")
    text = render(selected)
    used = counter.count(text)
    if used > available:
        raise BudgetExceededError(f"mandatory evidence needs {used} tokens, {available} available")
    for key in selected:
        reasons[key] = "required" if key in required else "required_support_or_conflict"

    # Tokenizing the whole prompt for every candidate is quadratic even for
    # independent papers. Estimate marginal cost once per JSON line instead.
    costs = {k: counter.count(v + "\n") for k, v in lines.items()}

    def benefit(keys: set[str]) -> float:
        return sum(
            protocol.risk_weight * index[k].omission_risk
            - protocol.latency_weight * index[k].latency_ms
            for k in sorted(keys)
        )

    candidates = []
    for key in order:
        if key in reasons:
            continue
        bundle = _closure({key}, links) - selected
        if not bundle.issubset(lines):
            reasons[key] = "unavailable_support_or_conflict"
            continue
        density = benefit(bundle) / max(1, sum(costs[k] for k in bundle))
        candidates.append(_Candidate(key, bundle, density))

    accepted: list[set[str]] = []
    # With a manifest, the required set was charged together with its note,
    # which is close to its largest when little else is selected.
    estimated = used
    for candidate in sorted(candidates, key=lambda c: (-c.density, c.root)):
        if candidate.root in selected:
            continue
        new = candidate.bundle - selected
        cost = sum(costs[k] for k in new)
        if not selected and len(new) == 1 and not manifest:
            cost = counter.count(lines[candidate.root])
        if estimated + cost > available:
            reasons[candidate.root] = "budget"
        elif benefit(new) <= cost:
            reasons[candidate.root] = "cost_exceeds_benefit"
        else:
            selected.update(new)
            accepted.append(new)
            estimated += cost
            for key in new:
                reasons[key] = "risk_selected" if key == candidate.root else "support_or_conflict"

    # Token boundaries can change across lines. Roll back whole additions
    # in reverse order so every remaining dependency and conflict is intact.
    text = render(selected)
    used = counter.count(text)
    while used > available and accepted:
        removed = accepted.pop()
        selected.difference_update(removed)
        for key in removed:
            reasons[key] = "budget"
        text = render(selected)
        used = counter.count(text)
    if used > available:
        raise BudgetExceededError(f"mandatory evidence needs {used} tokens, {available} available")

    cohorts: dict[str, list[str]] = defaultdict(list)
    for key in order:
        cohort = index[key].cohort_id
        if key in selected and cohort:
            cohorts[cohort].append(key)
    risk = sum(c.omission_risk for k, c in index.items() if k not in selected)
    latency = sum(c.latency_ms for k, c in index.items() if k in selected)
    return Compilation(
        text=text,
        used_tokens=used,
        tokenizer_backend=counter.backend,
        route=route,
        included=tuple(k for k in order if k in selected),
        decisions=tuple((k, reasons[k]) for k in order),
        shared_cohorts=tuple((k, tuple(v)) for k, v in cohorts.items() if len(v) > 1),
        omitted_risk=risk,
        latency_ms=latency,
        objective=used + protocol.risk_weight * risk + protocol.latency_weight * latency,
    )
