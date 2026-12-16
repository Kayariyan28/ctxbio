"""Opt-in live refresh of source notices from Crossref, Europe PMC, PubMed and OpenAlex.

This is the only CTXBio module that uses the network, and only when called.
It sends bibliographic identifiers (DOIs and PubMed IDs) from the ledger, never
claim text, originals or run metadata. Responses go through the same offline
importers as saved files, so a refresh can be replayed from the saved JSON.

Every lookup is recorded as a ``SourceCheck``: which source knew the paper and
when. A paper that no source knows, or a failed lookup, never shows currency.
Use ``Protocol(max_check_age_days=N)`` to withhold evidence not confirmed recently.
"""

from __future__ import annotations

import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from typing import Any

from pydantic import Field

from . import __version__
from .ledger import Ledger, _identifiers, _source
from .schema import Record, SourceCheck

USER_AGENT = f"ctxbio/{__version__} (+https://github.com/Kayariyan28/ctxbio)"
CROSSREF = "https://api.crossref.org/works/"
EUROPE_PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
PUBMED = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
OPENALEX = "https://api.openalex.org/works"
SOURCES = ("crossref", "europe_pmc", "pubmed", "openalex")

Fetch = Callable[[str], Any]


class RefreshReport(Record):
    """Private record of what was queried, what was found and what failed."""

    retrieved_at: str
    queried: dict[str, int] = Field(default_factory=dict)
    found: dict[str, int] = Field(default_factory=dict)
    flagged: dict[str, int] = Field(default_factory=dict)
    notices_added: int = 0
    failures: tuple[str, ...] = ()
    raw: dict[str, tuple[Any, ...]] = Field(default_factory=dict)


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


def _chunks(items: list[str], size: int) -> Iterable[list[str]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def fetch_crossref(
    dois: Iterable[str], *, fetch: Fetch = _get_json
) -> tuple[list[Any], list[str], set[str]]:
    """Fetch Crossref work metadata, including ``updated-by``, one DOI at a time."""
    works, failures, found = [], [], set()
    for doi in dois:
        url = CROSSREF + urllib.parse.quote(doi, safe="")
        try:
            data = fetch(url)
        except Exception as exc:  # every failure is reported, none hidden
            failures.append(f"crossref {doi}: {type(exc).__name__}")
            continue
        if data is None:
            continue  # Not a Crossref DOI. Recorded as not found.
        if isinstance(data, dict) and isinstance(data.get("message"), dict):
            works.append(data["message"])
            found.add(_source(doi))
        else:
            failures.append(f"crossref {doi}: unexpected response")
    return works, failures, found


def fetch_europe_pmc(
    dois: Iterable[str], pmids: Iterable[str], *, batch: int = 25, fetch: Fetch = _get_json
) -> tuple[list[Any], list[str], set[str]]:
    """Fetch Europe PMC MED ``lite`` records for the given identifiers in batches."""
    terms = [f"EXT_ID:{p}" for p in pmids if re.fullmatch("[1-9][0-9]*", p)]
    terms += ['DOI:"' + d.replace('"', "") + '"' for d in dois]
    records, failures, found = [], [], set()
    for number, chunk in enumerate(_chunks(terms, batch), start=1):
        query = "(" + " OR ".join(chunk) + ") AND SRC:MED"
        params = {"query": query, "resultType": "lite", "format": "json", "pageSize": 1000}
        try:
            data = fetch(EUROPE_PMC + "?" + urllib.parse.urlencode(params))
            rows = data["resultList"]["result"]
        except Exception as exc:  # every failure is reported, none hidden
            failures.append(f"europe_pmc batch {number}: {type(exc).__name__}")
            continue
        records.extend(rows)
        for r in rows:
            if r.get("pmid"):
                found.add("PMID:" + str(r["pmid"]))
            if r.get("doi"):
                found.add(_source(str(r["doi"])))
    return records, failures, found


def fetch_pubmed(
    pmids: Iterable[str], *, batch: int = 200, fetch: Fetch = _get_json
) -> tuple[dict[str, Any], list[str], set[str]]:
    """Fetch PubMed esummary records, including retraction and erratum links."""
    ids = [p for p in pmids if re.fullmatch("[1-9][0-9]*", p)]
    result: dict[str, Any] = {}
    failures, found = [], set()
    for number, chunk in enumerate(_chunks(ids, batch), start=1):
        params = {"db": "pubmed", "id": ",".join(chunk), "retmode": "json", "tool": "ctxbio"}
        try:
            data = fetch(PUBMED + "?" + urllib.parse.urlencode(params))["result"]
        except Exception as exc:  # every failure is reported, none hidden
            failures.append(f"pubmed batch {number}: {type(exc).__name__}")
            continue
        for uid in data.get("uids", []):
            row = data.get(uid)
            if isinstance(row, dict) and "error" not in row:
                result[uid] = row
                found.add("PMID:" + uid)
        time.sleep(0.34)  # NCBI allows three requests per second without a key
    return result, failures, found


def fetch_openalex(
    dois: Iterable[str], pmids: Iterable[str], *, fetch: Fetch = _get_json
) -> tuple[list[Any], list[str], set[str]]:
    """Fetch OpenAlex works by DOI and PMID, 50 identifiers per request."""
    works, failures, found = [], [], set()
    select = "id,doi,ids,is_retracted"
    for kind, values in (("doi", [d for d in dois if "|" not in d]), ("pmid", list(pmids))):
        for number, chunk in enumerate(_chunks(values, 50), start=1):
            params = {"filter": f"{kind}:" + "|".join(chunk), "select": select, "per-page": 200}
            try:
                data = fetch(OPENALEX + "?" + urllib.parse.urlencode(params, safe=":|/()"))
                rows = data["results"]
            except Exception as exc:  # every failure is reported, none hidden
                failures.append(f"openalex {kind} batch {number}: {type(exc).__name__}")
                continue
            works.extend(rows)
            for r in rows:
                if r.get("doi"):
                    found.add(_source(str(r["doi"])))
                pmid = str((r.get("ids") or {}).get("pmid") or "").rsplit("/", 1)[-1]
                if pmid:
                    found.add("PMID:" + pmid)
    return works, failures, found


def refresh(
    ledger: Ledger,
    *,
    sources: Iterable[str] = SOURCES,
    crossref: bool = True,
    europe_pmc: bool = True,
    fetch: Fetch = _get_json,
) -> tuple[Ledger, RefreshReport]:
    """Query live sources for the ledger's identifiers, apply notices, record checks.

    Successful lookups become ``SourceCheck`` records. Failed lookups record
    nothing and are listed in ``RefreshReport.failures``. ``run.datasets`` gains
    the retrieval time of each source when run metadata exists.
    """
    chosen = [
        s
        for s in sources
        if s in SOURCES and (s != "crossref" or crossref) and (s != "europe_pmc" or europe_pmc)
    ]
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    dois, pmids = identifiers(ledger)
    asked = {
        "crossref": [_source(d) for d in dois],
        "europe_pmc": [_source(d) for d in dois] + [f"PMID:{p}" for p in pmids],
        "pubmed": [f"PMID:{p}" for p in pmids],
        "openalex": [_source(d) for d in dois] + [f"PMID:{p}" for p in pmids],
    }
    state, before = ledger, len(ledger.notices)
    report: dict[str, Any] = {"queried": {}, "found": {}, "flagged": {}, "raw": {}}
    failures: list[str] = []
    checks: list[SourceCheck] = []
    for name in chosen:
        if name == "crossref":
            items, failed, found = fetch_crossref(dois, fetch=fetch)
            state = state.import_crossref(items)
            flagged = sum(bool(w.get("updated-by")) for w in items)
            raw: tuple[Any, ...] = tuple(items)
        elif name == "europe_pmc":
            items, failed, found = fetch_europe_pmc(dois, pmids, fetch=fetch)
            state = state.import_europe_pmc(items)
            flagged = sum(
                "retracted publication" in str(r.get("pubType", "")).casefold() for r in items
            )
            raw = tuple(items)
        elif name == "pubmed":
            summary, failed, found = fetch_pubmed(pmids, fetch=fetch)
            state = state.import_pubmed(summary)
            flagged = sum(
                "Retracted Publication" in (r.get("pubtype") or []) for r in summary.values()
            )
            raw = (summary,)
        else:
            items, failed, found = fetch_openalex(dois, pmids, fetch=fetch)
            state = state.import_openalex(items)
            flagged = len({w.get("id") for w in items if w.get("is_retracted") is True})
            raw = tuple(items)
        failures += failed
        report["queried"][name] = len(asked[name])
        report["found"][name] = len(found)
        report["flagged"][name] = flagged
        report["raw"][name] = raw
        if not failed:
            # Only a source that answered every request can say a paper is unknown.
            checks += [
                SourceCheck(identifier=i, source=name, checked_at=stamp, found=i in found)  # type: ignore[arg-type]
                for i in asked[name]
            ]
        else:
            checks += [
                SourceCheck(identifier=i, source=name, checked_at=stamp, found=True)  # type: ignore[arg-type]
                for i in asked[name]
                if i in found
            ]
    state = state.record_checks(*checks)
    if state.run is not None and chosen:
        feeds = tuple((f"{name}-notices", stamp) for name in chosen)
        run = state.run.model_copy(update={"datasets": state.run.datasets + feeds})
        state = state._with(run=run)
    report |= {
        "retrieved_at": stamp,
        "notices_added": len(state.notices) - before,
        "failures": tuple(failures),
    }
    return state, RefreshReport(**report)


_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>]*)?/?>")


def clean_abstract(text: str) -> str:
    """Remove markup only. A literal "<" in "p < 0.001" is text, not a tag."""
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", text or ""))).strip()


def fetch_abstracts(
    pmids: Iterable[str] = (), pmcids: Iterable[str] = (), *, fetch: Fetch = _get_json
) -> dict[str, dict[str, str]]:
    """Fetch titles and abstracts from Europe PMC, keyed by ``PMID:n`` or ``PMC:n``."""
    out: dict[str, dict[str, str]] = {}
    terms = [f"EXT_ID:{p} AND SRC:MED" for p in pmids] + [
        "PMCID:PMC" + str(p).upper().removeprefix("PMC") for p in pmcids
    ]
    for term in terms:
        params = {"query": term, "resultType": "core", "format": "json", "pageSize": 1}
        data = fetch(EUROPE_PMC + "?" + urllib.parse.urlencode(params))
        rows = (data or {}).get("resultList", {}).get("result", [])
        if not rows:
            continue
        row = rows[0]
        text = clean_abstract(row.get("abstractText") or "")
        key = term.split(":", 1)[1].split()[0]
        out[("PMID:" if term.startswith("EXT_ID") else "PMC:") + key.removeprefix("PMC")] = {
            "title": row.get("title", ""),
            "abstract": text,
            "doi": row.get("doi", ""),
            "pmid": row.get("pmid", ""),
            "pubTypes": "; ".join((row.get("pubTypeList") or {}).get("pubType", [])),
        }
    return out
