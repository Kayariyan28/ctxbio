"""Immutable, caller-curated records. No extraction or scientific adjudication."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

_PUBMED = re.compile(
    r"(?:pmid:\s*|https?://pubmed\.ncbi\.nlm\.nih\.gov/)([1-9][0-9]*)/?(?:[?#].*)?", re.I
)
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Version = Annotated[int, Field(strict=True, ge=1)]
Route = Literal["local", "external", "agent"]
Change = Literal["corrected", "retracted", "superseded", "concern", "reinstated"]
ProtectedField = Literal[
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
    "cohort_id",
    "statement",
    "method",
    "sample_size",
    "age_range",
]


class Record(BaseModel):
    """Reject typos and revalidate nested records at trust boundaries."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        hide_input_in_errors=True,
        revalidate_instances="always",
        allow_inf_nan=False,
    )


class Population(Record):
    """Population as reported, including known eligibility and sample boundaries."""

    description: Text | None = None
    age_range: (
        tuple[Annotated[int, Field(strict=True, ge=0)], Annotated[int, Field(strict=True, ge=0)]]
        | None
    ) = None
    sample_size: Version | None = None

    @model_validator(mode="after")
    def check_population(self) -> Population:
        if self.age_range and self.age_range[0] > self.age_range[1]:
            raise ValueError("age_range must be ordered")
        if not (self.description or self.age_range or self.sample_size):
            raise ValueError("empty population")
        return self


class Claim(Record):
    """One immutable evidence or research node. Use a fresh ID for each revision."""

    claim_id: Text
    source_id: Text
    source_version: Version
    original_doi: Text | None = None
    pubmed_id: Version | None = None  # Optional local alias for original-paper matching.
    kind: Literal["evidence", "hypothesis", "experiment", "result", "conclusion"] = "evidence"
    statement: Text | None = None
    population: Population | None = None
    study_design: Text | None = None
    intervention: Text | None = None
    comparator: Text | None = None
    outcome: Text | None = None
    result_direction: Literal[
        "positive", "negative", "null", "mixed", "failed", "rejected", "unknown"
    ] = "unknown"
    inference: Literal["association", "causal", "descriptive", "unspecified"] = "unspecified"
    effect_size: Text | None = None
    uncertainty: Text | None = None
    # Optional numeric estimate on the analysis scale (log for ratios), for pooling.
    estimate: float | None = None
    standard_error: float | None = Field(default=None, gt=0)
    measure: Text | None = None
    limitations: tuple[Text, ...] = ()
    follow_up: Text | None = None
    method: Text | None = None
    evidence_status: Literal["unreviewed", "reviewed", "rejected"] = "unreviewed"
    source_integrity: Literal["current", "corrected", "retracted", "superseded", "concern"] = (
        "current"
    )
    protected_fields: tuple[ProtectedField, ...] = ()
    depends_on: tuple[Text, ...] = ()
    contradicts: tuple[Text, ...] = ()
    comparison_id: Text | None = None
    cohort_id: Text | None = None
    approach_id: Text | None = None
    retry_reason: Text | None = None
    required: bool = False
    routes: tuple[Route, ...] = ("local",)
    omission_risk: float = Field(default=1.0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0)
    # Original material is only recoverable locally, never serialized to model input.
    original: str | None = None

    def require_fields(self, fields: tuple[ProtectedField, ...]) -> None:
        """Missing protected information cannot be repaired by the compiler."""
        for field in fields:
            owner = self.population if field in ("age_range", "sample_size") else self
            value = getattr(owner, field, None)
            if (
                not value
                or (field == "inference" and value == "unspecified")
                or (field == "result_direction" and value == "unknown")
            ):
                raise ValueError(f"missing protected field {field}")

    @model_validator(mode="after")
    def check_claim(self) -> Claim:
        if (
            self.pubmed_id
            and (match := _PUBMED.fullmatch(self.source_id))
            and match[1] != str(self.pubmed_id)
        ):
            raise ValueError("conflicting PubMed identifiers")
        if self.original_doi and (
            not _PUBMED.fullmatch(self.source_id)
            or not re.fullmatch(r"10\.[0-9]+/\S+", self.original_doi)
        ):
            raise ValueError("original_doi requires a bare DOI and a PubMed source ID")
        if self.kind == "evidence":
            self.require_fields(("population", "study_design", "outcome", "uncertainty"))
        elif not self.statement:
            raise ValueError("derived nodes require a statement")
        if self.kind in ("result", "conclusion") and not self.depends_on:
            raise ValueError("results and conclusions require upstream references")
        if self.kind == "experiment" and not self.approach_id:
            raise ValueError("experiments require an approach_id")
        numeric = (self.estimate, self.standard_error, self.measure)
        if any(v is not None for v in numeric) and any(v is None for v in numeric):
            raise ValueError("estimate, standard_error and measure go together")
        if self.claim_id in self.contradicts:
            raise ValueError("a claim cannot contradict itself")
        self.require_fields(self.protected_fields)
        return self

    @property
    def negative(self) -> bool:
        """Historical outcomes worth consulting before retrying an approach."""
        return (
            self.result_direction in {"negative", "null", "failed", "rejected"}
            or self.evidence_status == "rejected"
        )


class Protocol(Record):
    """Hard requirements and soft costs for one research investigation.

    ``conflict_policy`` controls how comparable findings with different result
    directions travel together. ``representative`` (default) pairs every claim
    with the strongest live claim of each opposing direction, so disagreement is
    always visible and a bundle stays small. ``all`` reproduces the 0.2 behaviour,
    which joins every disagreeing claim in one indivisible group.
    """

    required_ids: tuple[Text, ...] = ()
    evidence_fields: tuple[ProtectedField, ...] = ()
    risk_weight: float = Field(default=512.0, ge=0)
    latency_weight: float = Field(default=0.0, ge=0)
    conflict_policy: Literal["representative", "all"] = "representative"
    # Withhold evidence whose DOI or PMID no live source has confirmed within N days.
    max_check_age_days: int | None = Field(default=None, ge=0)


class Notice(Record):
    """A conservative hold on a source, optionally limited to one version."""

    source_id: Text
    source_version: Version | None = None
    change: Change
    reference: Text
    watch_record_id: Text | None = None


class Resolution(Record):
    """A researcher's recorded decision about the review triggers of one claim.

    ``cleared`` releases the claim from the listed notices. ``excluded`` keeps it
    out of every compilation. Neither changes descendants, which need their own
    review. A later notice with a new reference holds the claim again.
    """

    claim_id: Text
    references: tuple[Text, ...] = Field(min_length=1)
    decision: Literal["cleared", "excluded"]
    reviewer: Text
    rationale: Text
    decided_on: Text | None = None


class SourceCheck(Record):
    """One lookup of one identifier in one bibliographic source.

    ``found`` means the source knows the paper. A found paper with no notice
    is evidence of currency as of ``checked_at``. A paper not found proves nothing.
    """

    identifier: Text
    source: Literal["crossref", "europe_pmc", "pubmed", "openalex"]
    checked_at: Text
    found: bool


class ResearchRun(Record):
    """Local reproducibility metadata, separate from model-routable evidence."""

    protocol_version: Text
    code_version: Text
    datasets: tuple[tuple[Text, Text], ...] = ()
    parameters: tuple[tuple[Text, Text], ...] = ()
    seed: int | None = None
    environment: Text | None = None
