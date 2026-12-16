"""Opt-in live refresh of source notices from Crossref and Europe PMC.

This is the only CTXBio module that uses the network, and only when called.
It sends bibliographic identifiers (DOIs and PubMed IDs) from the ledger, never
claim text, originals or run metadata. Responses go through the same offline
importers as saved files, so a refresh can be replayed from the saved JSON.

A failed or empty lookup never proves that a paper is current. Inspect
``RefreshReport.failures`` and keep the report with the checkpoint.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from typing import Any

from . import __version__
from .ledger import Ledger, _identifiers
from .schema import Record

USER_AGENT = f"ctxbio/{__version__} (+https://github.com/Kayariyan28/ctxbio)"
CROSSREF = "https://api.crossref.org/works/"
EUROPE_PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

Fetch = Callable[[str], Any]


class RefreshReport(Record):
    """Private record of what was queried, what was found and what failed."""

    retrieved_at: str
    crossref_queried: int = 0
    crossref_with_updates: int = 0
    europe_pmc_queried: int = 0
    europe_pmc_retracted: int = 0
    notices_added: int = 0
    failures: tuple[str, ...] = ()
    crossref_works: tuple[dict[str, Any], ...] = ()
    europe_pmc_records: tuple[dict[str, Any], ...] = ()


def _get_json(url: str, *, timeout: float = 30.0, retries: int = 3) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            if exc.code not in (429, 500, 502, 503, 504) or attempt == retries - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries - 1:
                raise
        time.sleep(2**attempt)
    return None


def identifiers(ledger: Ledger) -> tuple[list[str], list[str]]:
    """Return the DOIs and PubMed IDs a refresh would send, for review beforehand."""
    dois: dict[str, None] = {}
    pmids: dict[str, None] = {}
    for claim in ledger.claims:
        for name in _identifiers(claim):
            if name.startswith("PMID:"):
                pmids[name[5:]] = None
            elif name.startswith("10.") and "/" in name:
                dois[name] = None
    return list(dois), list(pmids)


def fetch_crossref(dois: Iterable[str], *, fetch: Fetch = _get_json) -> tuple[list[Any], list[str]]:
    """Fetch Crossref work metadata, including ``updated-by``, one DOI at a time."""
    works, failures = [], []
    for doi in dois:
        url = CROSSREF + urllib.parse.quote(doi, safe="")
        try:
            data = fetch(url)
        except Exception as exc:  # every failure is reported, none hidden
            failures.append(f"crossref {doi}: {type(exc).__name__}")
            continue
        if data is None:
            failures.append(f"crossref {doi}: not found")
        elif isinstance(data, dict) and isinstance(data.get("message"), dict):
            works.append(data["message"])
        else:
            failures.append(f"crossref {doi}: unexpected response")
    return works, failures


def fetch_europe_pmc(
    dois: Iterable[str], pmids: Iterable[str], *, batch: int = 25, fetch: Fetch = _get_json
) -> tuple[list[Any], list[str]]:
    """Fetch Europe PMC MED ``lite`` records for the given identifiers in batches."""
    terms = [f"EXT_ID:{p}" for p in pmids if re.fullmatch("[1-9][0-9]*", p)]
    terms += ['DOI:"' + d.replace('"', "") + '"' for d in dois]
    records, failures = [], []
    for start in range(0, len(terms), batch):
        chunk = terms[start : start + batch]
        query = "(" + " OR ".join(chunk) + ") AND SRC:MED"
        params = {"query": query, "resultType": "lite", "format": "json", "pageSize": 1000}
        try:
            data = fetch(EUROPE_PMC + "?" + urllib.parse.urlencode(params))
            records.extend(data["resultList"]["result"])
        except Exception as exc:  # every failure is reported, none hidden
            failures.append(f"europe_pmc batch {start // batch + 1}: {type(exc).__name__}")
    return records, failures


def refresh(
    ledger: Ledger,
    *,
    crossref: bool = True,
    europe_pmc: bool = True,
    fetch: Fetch = _get_json,
) -> tuple[Ledger, RefreshReport]:
    """Query live sources for the ledger's identifiers and apply any notices.

    Records the retrieval in ``run.datasets`` when run metadata exists, so a
    checkpoint states which feeds it reflects.
    """
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    dois, pmids = identifiers(ledger)
    state, failures = ledger, []
    report: dict[str, Any] = {"retrieved_at": stamp}
    before = len(ledger.notices)
    feeds = []
    if crossref:
        works, failed = fetch_crossref(dois, fetch=fetch)
        state = state.import_crossref(works)
        failures += failed
        feeds.append(("crossref-updated-by", stamp))
        report |= {
            "crossref_queried": len(dois),
            "crossref_with_updates": sum(bool(w.get("updated-by")) for w in works),
            "crossref_works": tuple(works),
        }
    if europe_pmc:
        records, failed = fetch_europe_pmc(dois, pmids, fetch=fetch)
        state = state.import_europe_pmc(records)
        failures += failed
        feeds.append(("europe-pmc-retracted-publication", stamp))
        report |= {
            "europe_pmc_queried": len(dois) + len(pmids),
            "europe_pmc_retracted": sum(
                "retracted publication" in str(r.get("pubType", "")).casefold() for r in records
            ),
            "europe_pmc_records": tuple(records),
        }
    if state.run is not None and feeds:
        run = state.run.model_copy(update={"datasets": state.run.datasets + tuple(feeds)})
        state = state._with(run=run)
    report["notices_added"] = len(state.notices) - before
    report["failures"] = tuple(failures)
    return state, RefreshReport(**report)
