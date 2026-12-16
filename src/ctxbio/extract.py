"""Model-drafted claims from abstracts, verified against the source text.

A model reads an abstract and drafts one record per reported comparison. It
copies numbers and a supporting quote exactly as written. It never calculates.
Code then checks every draft:

- the quote must appear verbatim in the abstract;
- every number (estimate, CI limits, sample size, ages) must appear in the abstract;
- the stated significance must agree with the confidence interval.

Drafts that fail any check are returned with their problems and never become
claims automatically. Drafts that pass become ``Claim`` objects with
``evidence_status="unreviewed"`` and local-only routes. A researcher still
reviews them before any agent sees them.

``result_direction`` follows one fixed convention: the change in the outcome
under the intervention relative to the comparator. ``positive`` means the
outcome increased and ``negative`` that it decreased, whether or not that is a
benefit. ``null`` means no significant difference. Comparisons of the same
outcome are therefore consistent with each other.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Literal

from pydantic import BaseModel

from .schema import Claim, Population, Record
from .stats import from_ci

DEFAULT_MODEL = "claude-opus-5-5"

SYSTEM = """You extract structured trial evidence from a biomedical abstract for researchers.
Report only what the abstract states. Never infer, compute, convert or round.

For each distinct comparison of an intervention with a comparator on an outcome
that the abstract reports a result for, return one entry:
- Copy every number exactly as printed (point estimate, confidence limits, sample size, ages).
  Use null when the abstract does not state it.
- sample_size is the number of participants analysed in this comparison, if stated.
- evidence_quote is the exact sentence, or shortest exact span, that reports the result.
  Copy it character for character from the abstract.
- significance: "significant" only if the abstract says so, or gives P<0.05 or a 95% CI
  excluding the null; "not significant" if it says no significant difference or the CI
  includes the null; otherwise "not reported".
- outcome_change describes the outcome in the intervention group relative to the
  comparator: "increased", "decreased" or "no difference". It is not about benefit.
- inference: "causal" for randomized comparisons, "association" for observational ones,
  "descriptive" otherwise.
- limitations: only limitations the abstract itself states.
If a focus is given, return only the comparison that matches it, or none."""


class DraftComparison(BaseModel):
    """What the model may return for one comparison. Numbers are copied, not computed."""

    intervention: str
    comparator: str | None
    outcome: str
    population: str
    sample_size: int | None
    age_low: int | None
    age_high: int | None
    study_design: str
    follow_up: str | None
    effect_measure: str | None
    point_estimate: float | None
    ci_low: float | None
    ci_high: float | None
    ci_level_percent: float | None
    p_value_text: str | None
    significance: Literal["significant", "not significant", "not reported"]
    outcome_change: Literal["increased", "decreased", "no difference", "not reported"]
    inference: Literal["causal", "association", "descriptive"]
    limitations: list[str]
    evidence_quote: str


class DraftSet(BaseModel):
    comparisons: list[DraftComparison]


class Draft(Record):
    """One drafted comparison, its verification problems and, if clean, its claim."""

    comparison: dict[str, Any]
    problems: tuple[str, ...]
    claim: Claim | None = None
    model: str

    @property
    def accepted(self) -> bool:
        return self.claim is not None and not self.problems


_RATIO = re.compile(r"\b(?:ratio|odds|hazard|risk|RR|OR|HR|IRR|aOR|aHR)\b", re.I)
_NUMBER = re.compile(
    r"(?<![\w.])[-−]?\d{1,3}(?:[ ,  ]\d{3})+(?![\d])|(?<![\w.])[-−]?\d+(?:[.·]\d+)?"
)


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("−", "-").replace("–", "-").replace("—", "-")
    text = text.replace("·", ".")
    # PubMed renders some symbols as words. Treat both renderings as the same text.
    text = text.replace("±", "+/-").replace("°", " degrees")
    return re.sub(r"\s+", " ", text).strip().casefold()


def _squeeze(text: str) -> str:
    # Ignore whitespace only: "( p = 0.688)" and "(p=0.688)" are the same characters.
    return re.sub(r"\s+", "", _normalize(text))


def quote_found(quote: str, source: str) -> bool:
    """True when the quote's characters appear in order in the source, ignoring whitespace."""
    return bool(quote.strip()) and _squeeze(quote) in _squeeze(source)


def numbers_in(text: str) -> set[float]:
    """Every number printed in the text, with thousands separators and middle dots handled."""
    out = set()
    for token in _NUMBER.findall(unicodedata.normalize("NFKC", text)):
        clean = re.sub(r"[ ,  ]", "", token).replace("−", "-").replace("·", ".")
        try:
            value = float(clean)
        except ValueError:
            continue
        out.update({value, abs(value)})
    return out


def is_ratio(measure: str | None) -> bool:
    return bool(measure and _RATIO.search(measure))


def verify(draft: DraftComparison, source: str) -> list[str]:
    """Check a draft against its abstract. An empty list means every check passed."""
    problems = []
    if not quote_found(draft.evidence_quote, source):
        problems.append("evidence_quote is not verbatim in the abstract")
    printed = numbers_in(source)
    for name in ("point_estimate", "ci_low", "ci_high", "sample_size", "age_low", "age_high"):
        value = getattr(draft, name)
        if value is not None and float(value) not in printed:
            problems.append(f"{name}={value} does not appear in the abstract")
    if draft.ci_low is not None and draft.ci_high is not None:
        if not draft.ci_low <= draft.ci_high:
            problems.append("confidence limits are not ordered")
        elif draft.point_estimate is not None and not (
            draft.ci_low <= draft.point_estimate <= draft.ci_high
        ):
            problems.append("point estimate lies outside its confidence interval")
        else:
            null = 1.0 if is_ratio(draft.effect_measure) else 0.0
            excludes = not draft.ci_low <= null <= draft.ci_high
            level = draft.ci_level_percent or 95.0
            if level == 95.0:
                if draft.significance == "significant" and not excludes:
                    problems.append("significance contradicts the 95% CI, which includes the null")
                if draft.significance == "not significant" and excludes:
                    problems.append("significance contradicts the 95% CI, which excludes the null")
            if (
                excludes
                and draft.point_estimate is not None
                and draft.outcome_change
                in (
                    "increased",
                    "decreased",
                )
            ):
                up = draft.point_estimate > null
                if up != (draft.outcome_change == "increased"):
                    problems.append("outcome_change contradicts the point estimate")
    if draft.significance == "not significant" and draft.outcome_change in (
        "increased",
        "decreased",
    ):
        problems.append("a non-significant result cannot have a direction")
    if draft.age_low is not None and draft.age_high is not None and draft.age_low > draft.age_high:
        problems.append("age range is not ordered")
    return problems


def to_claim(
    draft: DraftComparison, *, claim_id: str, source_id: str, pubmed_id: int | None, source: str
) -> Claim:
    """Build an unreviewed, local-only claim. Estimates are computed here, not by the model."""
    direction: Literal["positive", "negative", "null", "unknown"] = "unknown"
    if draft.significance == "not significant" or draft.outcome_change == "no difference":
        direction = "null"
    elif draft.significance == "significant":
        direction = {"increased": "positive", "decreased": "negative"}.get(
            draft.outcome_change, "unknown"
        )  # type: ignore[assignment]
    estimate = standard_error = None
    measure = None
    point, low, high = draft.point_estimate, draft.ci_low, draft.ci_high
    if point is not None and low is not None and high is not None and draft.effect_measure:
        ratio = is_ratio(draft.effect_measure)
        level = (draft.ci_level_percent or 95.0) / 100
        if low < high and (not ratio or min(point, low, high) > 0):
            estimate, standard_error = from_ci(point, low, high, ratio=ratio, level=level)
            measure = ("log " if ratio else "") + draft.effect_measure
    effect = None
    if draft.point_estimate is not None:
        effect = f"{draft.effect_measure or 'estimate'} {draft.point_estimate:g}"
    ci = None
    if draft.ci_low is not None and draft.ci_high is not None:
        ci = f"{(draft.ci_level_percent or 95):g}% CI {draft.ci_low:g} to {draft.ci_high:g}"
    uncertainty = "; ".join(x for x in (ci, draft.p_value_text) if x) or "not reported in abstract"
    ages = (
        (draft.age_low, draft.age_high)
        if draft.age_low is not None and draft.age_high is not None
        else None
    )
    return Claim(
        claim_id=claim_id,
        source_id=source_id,
        source_version=1,
        pubmed_id=pubmed_id if pubmed_id and not source_id.upper().startswith("PMID") else None,
        statement=draft.evidence_quote,
        population=Population(
            description=draft.population, sample_size=draft.sample_size or None, age_range=ages
        ),
        study_design=draft.study_design,
        intervention=draft.intervention,
        comparator=draft.comparator,
        outcome=draft.outcome,
        result_direction=direction,
        inference=draft.inference,
        effect_size=effect,
        uncertainty=uncertainty,
        estimate=estimate,
        standard_error=standard_error,
        measure=measure,
        follow_up=draft.follow_up,
        limitations=tuple(x for x in draft.limitations if x.strip()),
        evidence_status="unreviewed",
        routes=("local",),
        original=source,
    )


class ExtractionRefused(RuntimeError):
    """The model declined this abstract, after any fallback."""


def draft_comparisons(
    abstract: str,
    *,
    focus: dict[str, str] | None = None,
    client: Any = None,
    model: str = DEFAULT_MODEL,
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium",
) -> list[DraftComparison]:
    """Ask the model for comparisons. Needs ``pip install "ctxbio[extract]"`` and credentials."""
    if client is None:
        import anthropic

        client = anthropic.Anthropic()
    task = "Abstract:\n<abstract>\n" + abstract + "\n</abstract>"
    if focus:
        task += "\nFocus on this comparison only:\n" + "\n".join(
            f"{k}: {v}" for k, v in focus.items() if v
        )
    response = client.beta.messages.parse(
        model=model,
        max_tokens=16000,
        system=SYSTEM,
        messages=[{"role": "user", "content": task}],
        output_format=DraftSet,
        output_config={"effort": effort},
        # Opus 5.5 screens biomedical text. Route a policy decline to a fallback model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise ExtractionRefused(
            str(getattr(response, "stop_details", None) or response.stop_reason)
        )
    return list(response.parsed_output.comparisons)


def draft_claims(
    abstract: str,
    *,
    source_id: str,
    pubmed_id: int | None = None,
    claim_prefix: str | None = None,
    focus: dict[str, str] | None = None,
    client: Any = None,
    model: str = DEFAULT_MODEL,
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium",
    comparisons: list[DraftComparison] | None = None,
) -> list[Draft]:
    """Draft and verify claims for one abstract. Pass ``comparisons`` to verify saved output."""
    found = (
        comparisons
        if comparisons is not None
        else draft_comparisons(abstract, focus=focus, client=client, model=model, effort=effort)
    )
    prefix = claim_prefix or re.sub(r"[^a-z0-9]+", "-", source_id.casefold()).strip("-")
    drafts = []
    for number, comparison in enumerate(found, start=1):
        problems = verify(comparison, abstract)
        claim = None
        if not problems:
            try:
                claim = to_claim(
                    comparison,
                    claim_id=f"{prefix}-draft-{number}",
                    source_id=source_id,
                    pubmed_id=pubmed_id,
                    source=abstract,
                )
            except ValueError as exc:
                problems.append(f"not a valid claim: {type(exc).__name__}")
        drafts.append(
            Draft(
                comparison=comparison.model_dump(),
                problems=tuple(problems),
                claim=claim,
                model=model,
            )
        )
    return drafts


def ei_label(draft: DraftComparison) -> str | None:
    """Map a draft to the Evidence Inference label set used for scoring."""
    if draft.significance == "not significant" or draft.outcome_change == "no difference":
        return "no significant difference"
    if draft.significance == "significant" and draft.outcome_change == "increased":
        return "significantly increased"
    if draft.significance == "significant" and draft.outcome_change == "decreased":
        return "significantly decreased"
    return None
