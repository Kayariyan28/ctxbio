"""Offline evaluation of identifier coverage, independent of claim extraction."""

import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

from ctxbio import Claim, Ledger, Notice, ResearchRun, compile_scientific


def probe(key, source):
    # Bibliographic probes only. Never assign a scientific result to a paper.
    return Claim(
        claim_id=key,
        source_id=source,
        source_version=1,
        kind="hypothesis",
        statement="Check bibliographic status.",
    )


def evaluate(feed, cohort):
    data = {}
    queries = {}
    with feed.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        for row in rows:
            doi = row["OriginalPaperDOI"].strip().lower()
            pmid = int(row["OriginalPaperPubMedID"] or 0)
            if doi.startswith("10."):
                key = "doi:" + unquote(doi)
            elif pmid:
                key = f"PMID:{pmid}"
            else:
                key = "unaddressable"
            data[row["Record ID"]] = key
    assert len(data) == 74615
    positives = set(data.values()) - {"unaddressable"}
    for name in sorted(positives):
        queries[name] = name
    for r in cohort:
        k = r["pmid"]
        queries["pmid-" + k] = "PMID:" + k
        if r["doi"]:
            queries["doi-" + k] = "https://doi.org/" + r["doi"]
    state = Ledger(claims=tuple(probe(k, v) for k, v in queries.items()))
    with feed.open(encoding="utf-8-sig", newline="") as f:
        updated = state.import_watch(f)
    tasks = {t.claim_id: t for t in updated.review_queue()}
    if "watch_record_id" in Notice.model_fields:
        expected = {(key, row_id) for row_id, key in data.items() if key != "unaddressable"}
        observed = {
            (k, n.watch_record_id) for k in positives if k in tasks for n in tasks[k].triggers
        }
        assert observed == expected
    by_group = {}
    for group in sorted({r["sample"] for r in cohort}):
        records = [r for r in cohort if r["sample"] == group]
        assert len(set(r["pmid"] for r in records)) == len(records)
        counts = Counter()
        for r in records:
            k = r["pmid"]
            doi = tasks.get("doi-" + k)
            pmid = tasks.get("pmid-" + k)
            events = [n for t in (doi, pmid) if t for n in t.triggers]
            counts.update(
                {
                    "records": 1,
                    "has_doi": int(bool(r["doi"])),
                    "doi_hold": int(bool(doi)),
                    "pmid_hold": int(bool(pmid)),
                    "either_hold": int(bool(events)),
                    "explicit_retraction": int(any(n.change == "retracted" for n in events)),
                }
            )
        by_group[group] = dict(counts)
    replay = {}
    # A single claim per record. The labels below never enter Crossref matching.
    papers = []
    for r in cohort:
        key = r["pmid"]
        item = probe(key, r["doi"] or "PMID:" + key)
        if "pubmed_id" in Claim.model_fields:
            item = Claim(**(item.model_dump() | {"pubmed_id": int(key)}))
        papers.append(item)
    ledger = Ledger(
        claims=tuple(papers), run=ResearchRun(protocol_version="field/1", code_version="field/1")
    )
    with feed.open(encoding="utf-8-sig", newline="") as stream:
        single = ledger.import_watch(stream)
    held = {t.claim_id for t in single.review_queue()}
    for group in by_group:
        by_group[group]["single_record_hold"] = sum(
            r["pmid"] in held for r in cohort if r["sample"] == group
        )
    if hasattr(single, "import_europe_pmc"):
        # Label ingestion test ONLY. Do not use this as the independent comparison.
        records = [
            {"source": "MED", "id": r["pmid"], "doi": r["doi"], "pubType": r["pubType"]}
            for r in cohort
        ]
        combined = single.import_europe_pmc(records)
        restored = Ledger.restore(combined.checkpoint())
        assert restored == combined and restored.import_europe_pmc(records) == restored
        known = {r["pmid"] for r in cohort if r["sample"].endswith("-retracted")}
        pending = {t.claim_id for t in restored.review_queue()}
        assert pending == held | known
        result = compile_scientific(restored, token_budget=500000)
        assert not pending.intersection(result.included)
        # Keep the DOI in the local index and route PMIDs instead. All
        # projected fields still pass through the same scanner.
        private_dois = tuple(
            Claim(
                **(
                    probe(r["pmid"], "PMID:" + r["pmid"]).model_dump()
                    | {"original_doi": r["doi"] or None}
                )
            )
            for r in cohort
        )
        alternate = Ledger(claims=private_dois, run=ledger.run)
        with feed.open(encoding="utf-8-sig", newline="") as stream:
            alternate = alternate.import_watch(stream)
        assert {t.claim_id for t in alternate.review_queue()} == held
        alternate = alternate.import_europe_pmc(records)
        output = compile_scientific(Ledger.restore(alternate.checkpoint()), token_budget=500000)
        assert set(output.included) == alternate.index().keys() - pending
        assert all(
            json.loads(line)["source_id"] == "PMID:" + json.loads(line)["claim_id"]
            for line in output.text.splitlines()
        )
        replay = {
            "pmid_projection": dict(Counter(dict(output.decisions).values())),
            "additional_holds": len(pending - held),
            "pending_after_replay": len(pending),
            "emitted_after_replay": len(result.included),
            "decisions": dict(Counter(dict(result.decisions).values())),
        }
    return {
        "label_ingestion_check": replay,
        "feed_rows": len(data),
        "unaddressable_rows": list(data.values()).count("unaddressable"),
        "unique_primary_keys": len(positives),
        "primary_keys_held": len(positives.intersection(tasks)),
        "primary_triggers": sum(len(tasks[k].triggers) for k in positives if k in tasks),
        "original_doi_rows": sum(v.startswith("doi:") for v in data.values()),
        "pmid_only_rows": sum(v.startswith("PMID:") for v in data.values()),
        "primary_keys_missed": dict(
            sorted(Counter(k.split(":")[0] for k in positives - tasks.keys()).items())
        ),
        "europe_pmc": by_group,
    }


if __name__ == "__main__":
    feed = Path(sys.argv[1])
    assert (
        hashlib.sha256(feed.read_bytes()).hexdigest()
        == "6ffe6c8a5bc37b604708788b54bde6b276595b1844b262672b15c6fcddd32d94"
    )
    sample = Path(sys.argv[2])
    assert (
        hashlib.sha256(sample.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        == "f8940323850cc93bcfe14ba032f83d8bd0ac5fb0bd5c00479d033af6f628844f"
    )
    with sample.open(encoding="utf-8") as f:
        print(json.dumps(evaluate(feed, list(csv.DictReader(f))), indent=2))
