"""Append-only research snapshots and dependency-aware reassessment."""

from __future__ import annotations

import csv
import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from graphlib import TopologicalSorter
from typing import Literal
from urllib.parse import unquote

from pydantic import model_validator

from .schema import _PUBMED, Change, Claim, Notice, Protocol, Record, ResearchRun, Text

_DOI_URL = re.compile(r"https?://(?:dx\.)?doi\.org/([^?#]+)(?:[?#].*)?", re.I)


def _source(value: str) -> str:
    """Match explicit bibliographic identifiers without guessing from local IDs."""
    name = value.strip()
    if pmid := _PUBMED.fullmatch(name):
        return "PMID:" + pmid[1]
    if url := _DOI_URL.fullmatch(name):
        name = unquote(url[1], errors="strict")
    else:
        name = re.sub(r"^doi:\s*", "", name, flags=re.I)
        # Legacy SICI strings in the feed mix literal and URL-escaped brackets.
        # Preserve other literal percent sequences in bare DOI names.
        name = re.sub("%3c", "<", name, flags=re.I)
        name = re.sub("%3e", ">", name, flags=re.I)
    return name.casefold() if name.startswith("10.") and "/" in name else value


def _identifiers(claim: Claim) -> list[str]:
    sources = [_source(claim.source_id)]
    if claim.pubmed_id:
        sources.append(f"PMID:{claim.pubmed_id}")
    if claim.original_doi:
        sources.append(_source(claim.original_doi))
    return sources


class ReviewTask(Record):
    """Local review queue entry. Unaffected dependencies may still need appraisal."""

    claim_id: str
    triggers: tuple[Notice, ...]
    unaffected_inputs: tuple[str, ...]
    action: Literal["check_source", "reassess"]


class Ledger(Record):
    """Validated research state. Each edit returns a new snapshot."""

    claims: tuple[Claim, ...]
    notices: tuple[Notice, ...] = ()
    protocol: Protocol = Protocol()
    run: ResearchRun | None = None

    @model_validator(mode="after")
    def validate_graph(self) -> Ledger:
        index = self.index()
        if len(index) != len(self.claims):
            raise ValueError("duplicate claim ID")
        if set(self.protocol.required_ids).difference(index):
            raise ValueError("unknown protocol reference")
        for claim in self.claims:
            if set(claim.depends_on + claim.contradicts).difference(index):
                raise ValueError("unknown research reference")
            if claim.kind == "evidence":
                claim.require_fields(self.protocol.evidence_fields)
        for key in self.retry_history():
            if not index[key].retry_reason:
                raise ValueError("repeating an unsuccessful approach requires a retry_reason")
        # Detect cycles without recursion, even for long-running investigations.
        self.order()
        return self

    def index(self) -> dict[str, Claim]:
        """Resolve local audit references, including suspended and private records."""
        return {c.claim_id: c for c in self.claims}

    def order(self) -> tuple[str, ...]:
        """Return a stable dependency-first order."""
        return tuple(
            TopologicalSorter({c.claim_id: c.depends_on for c in self.claims}).static_order()
        )

    @staticmethod
    def _approaches(claim: Claim, index: dict[str, Claim]) -> set[str]:
        keys = {claim.approach_id} if claim.approach_id else set()
        if claim.kind == "result":
            for parent in claim.depends_on:
                experiment = index[parent]
                if experiment.kind == "experiment" and experiment.approach_id:
                    keys.add(experiment.approach_id)
        return keys

    def retry_history(self) -> dict[str, tuple[str, ...]]:
        """Link retries to prior negative outcomes in ledger ingestion order."""
        index = self.index()
        history: dict[str, list[str]] = defaultdict(list)
        retries = {}
        for claim in self.claims:
            if claim.kind == "experiment" and claim.approach_id in history:
                retries[claim.claim_id] = tuple(history[claim.approach_id])
            if claim.negative:
                for approach in self._approaches(claim, index):
                    history[approach].append(claim.claim_id)
        return retries

    def negatives(self, approach_id: str | None = None) -> tuple[Claim, ...]:
        """Recall original null, negative, failed or rejected records locally."""
        index = self.index()
        return tuple(
            c
            for c in self.claims
            if c.negative and (approach_id is None or approach_id in self._approaches(c, index))
        )

    def append(self, *claims: Claim) -> Ledger:
        """Record new observations without rewriting previous evidence."""
        return Ledger(
            claims=self.claims + claims, notices=self.notices, protocol=self.protocol, run=self.run
        )

    def update(self, *notices: Notice) -> Ledger:
        """Accumulate holds idempotently. No notice automatically clears a hold."""
        return Ledger(
            claims=self.claims,
            notices=tuple(dict.fromkeys((*self.notices, *notices))),
            protocol=self.protocol,
            run=self.run,
        )

    def review_queue(self) -> tuple[ReviewTask, ...]:
        """Propagate all applicable notices through dependency edges, never conflict edges."""
        index = self.index()
        by_source: dict[str, list[Notice]] = defaultdict(list)
        for notice in self.notices:
            by_source[_source(notice.source_id)].append(notice)
        for c in self.claims:
            if c.source_integrity != "current":
                by_source[_source(c.source_id)].append(
                    Notice(
                        source_id=c.source_id,
                        source_version=c.source_version,
                        change=c.source_integrity,
                        reference=c.claim_id,
                    )
                )
        tasks: dict[str, ReviewTask] = {}
        for key in self.order():
            claim = index[key]
            sources = _identifiers(claim)
            direct = [
                n
                for source in dict.fromkeys(sources)
                for n in by_source[source]
                if n.source_version in (None, claim.source_version)
            ]
            upstream = [n for p in claim.depends_on if p in tasks for n in tasks[p].triggers]
            if direct or upstream:
                # One feed row may arrive through DOI, PMID and several parents.
                # Preserve distinct records even when the publisher reused a notice DOI.
                unique: dict[Notice | tuple[str, Change, str], Notice] = {}
                for n in direct + upstream:
                    identity = (
                        (n.watch_record_id, n.change, n.reference) if n.watch_record_id else n
                    )
                    unique.setdefault(identity, n)
                tasks[key] = ReviewTask(
                    claim_id=key,
                    triggers=tuple(unique.values()),
                    unaffected_inputs=tuple(p for p in claim.depends_on if p not in tasks),
                    action="check_source" if direct else "reassess",
                )
        return tuple(tasks.values())

    def _source_map(self) -> dict[str, set[str]]:
        targets: dict[str, set[str]] = defaultdict(set)
        for c in self.claims:
            source = _source(c.source_id)
            for identifier in _identifiers(c):
                targets[identifier].add(source)
        return targets

    @staticmethod
    def _targets(targets: dict[str, set[str]], doi: str, pmid: str) -> list[str]:
        keys: set[str] = set()
        name = _source(doi.strip())
        if name.startswith("10.") and "/" in name:
            keys.update(targets.get(name, ()))
        if re.fullmatch("[1-9][0-9]*", pmid.strip()):
            keys.update(targets.get("PMID:" + pmid.strip(), ()))
        return sorted(keys)

    def import_europe_pmc(self, records: Iterable[Mapping[str, object]]) -> Ledger:
        """Apply explicit 'Retracted Publication' flags from Europe PMC MED lite results."""
        targets = self._source_map()
        changes = []
        for row in records:
            if not isinstance(row, Mapping) or not isinstance(row.get("source"), str):
                raise ValueError("invalid Europe PMC result")
            if row["source"] != "MED":
                continue
            pmid, doi, types = row.get("id"), row.get("doi", ""), row.get("pubType")
            if (
                not isinstance(pmid, str)
                or not re.fullmatch("[1-9][0-9]*", pmid)
                or not isinstance(doi, str)
                or not isinstance(types, str)
                or not types.strip()
            ):
                raise ValueError("invalid Europe PMC MED lite result")
            labels = {label.strip().casefold() for label in types.split(";")}
            if "retracted publication" not in labels:
                continue
            for source in self._targets(targets, doi, pmid):
                changes.append(
                    Notice(
                        source_id=source,
                        change="retracted",
                        reference=f"https://europepmc.org/article/MED/{pmid}",
                    )
                )
        return self.update(*changes)

    def import_watch(self, lines: Iterable[str]) -> Ledger:
        """Stream a local Crossref Retraction Watch CSV and match original DOIs and PMIDs."""
        kinds: dict[str, Change] = {
            "retraction": "retracted",
            "correction": "corrected",
            "expression of concern": "concern",
            "reinstatement": "reinstated",
        }
        reader = csv.DictReader(lines, strict=True)
        fields = list(reader.fieldnames or ())
        if fields:
            fields[0] = fields[0].removeprefix("\ufeff")
        if len(fields) != len(set(fields)):
            raise ValueError("duplicate Retraction Watch columns")
        if "RetractionNature" not in fields or not {
            "OriginalPaperDOI",
            "OriginalPaperPubMedID",
        }.intersection(fields):
            raise ValueError("missing Retraction Watch columns")
        reader.fieldnames = fields
        targets = self._source_map()
        changes = []
        for row in reader:
            if None in row or None in row.values():
                raise ValueError("malformed Retraction Watch row")
            sources = self._targets(
                targets, row.get("OriginalPaperDOI", ""), row.get("OriginalPaperPubMedID", "")
            )
            if not sources:
                continue
            kind = kinds.get(row["RetractionNature"].strip().casefold())
            if kind is None:
                raise ValueError("unrecognized Retraction Watch notice")
            record = row.get("Record ID", "").strip() or row.get("RecordID", "").strip()
            ref = row.get("RetractionDOI", "").strip()
            if ref.casefold() == "unavailable":
                ref = ""
            if record:
                ref = f"{ref} / record {record}" if ref else record
            for source in sources:
                changes.append(
                    Notice(
                        source_id=source,
                        change=kind,
                        reference=f"Retraction Watch/{ref or source}",
                        watch_record_id=record or None,
                    )
                )
        return self.update(*changes)

    def checkpoint(self) -> str:
        """Return private JSON for trusted storage only. Includes unfiltered originals."""
        if self.run is None:
            raise ValueError("a checkpoint requires research run metadata")
        payload = self.model_dump_json()
        return _Checkpoint(
            format="ctxbio/1", payload=payload, sha256=_digest(payload)
        ).model_dump_json()

    @classmethod
    def restore(cls, data: str) -> Ledger:
        """Verify the checksum and revalidate the complete graph before resuming."""
        envelope = _Checkpoint.model_validate_json(data)
        if _digest(envelope.payload) != envelope.sha256:
            raise ValueError("checkpoint checksum mismatch")
        state = cls.model_validate_json(envelope.payload)
        if state.run is None:
            raise ValueError("checkpoint missing run metadata")
        return state


def _digest(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


class _Checkpoint(Record):
    format: Literal["ctxbio/1"]
    payload: Text
    sha256: Text
