"""CTXBio 0.3 real-data evaluation.

Three experiments on public scientific data, each comparing 0.2 behaviour with 0.3.

A. Living evidence on real papers. Thirteen claims curated from published abstracts
   (RECOVERY, WHO Solidarity, the two Surgisphere registry papers and both PREDIMED
   reports) plus agent hypotheses and conclusions. Notices come from three independent
   feeds: the Crossref Retraction Watch CSV, the Crossref REST API and Europe PMC.
B. Privacy scanning of real effect estimates. Confidence-interval sentences from
   randomized-trial abstracts in Europe PMC, scanned as claim effect sizes, then
   again with a phone number, email and card number injected.
C. Conflict-aware meta-analysis. The BCG vaccine trials (13) and the writing-to-learn
   studies (48) from metafor, with every study in one comparison group.

Usage:
    python benchmarks/real/evaluate.py [--watch retraction_watch.csv] [--offline]
                                       [--abstracts CACHE.json] [--out results.json]

Network use is limited to DOIs, PubMed IDs and a fixed Europe PMC search query.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
from pathlib import Path

from ctxbudgeter import BudgetExceededError, ContextScanner

import ctxbio
from ctxbio import (
    Claim,
    Ledger,
    Population,
    Protocol,
    compile_batches,
    compile_scientific,
    load_ledger,
    save_checkpoint,
)
from ctxbio.compiler import _render
from ctxbio.scan import findings
from ctxbio.sources import _get_json, clean_abstract, refresh

HERE = Path(__file__).parent
RETRACTED = {
    "mehra-registry-hydroxychloroquine-mortality",
    "mehra-registry-ace-inhibitor-mortality",
    "predimed-2013-mediterranean-diet-cardiovascular-events",
}
SOUND = {
    "recovery-hydroxychloroquine-28-day-mortality",
    "solidarity-hydroxychloroquine-mortality",
    "recovery-dexamethasone-28-day-mortality",
    "predimed-2018-mediterranean-diet-cardiovascular-events",
}
OLD_SCANNER = ContextScanner()


def old_scan(claim: Claim) -> bool:
    """0.2 scanned the rendered JSON line with the generic scanner."""
    return bool(OLD_SCANNER.scan(_render(claim, set(), ())).findings)


def flagged(state: Ledger) -> set[str]:
    return {t.claim_id for t in state.review_queue() if t.action == "check_source"}


# A. Living evidence ---------------------------------------------------------


def living_evidence(watch: Path | None, offline: bool) -> dict:
    base = load_ledger(HERE / "evidence.json")
    index = base.index()
    evidence = [c for c in base.claims if c.kind == "evidence"]
    result: dict = {
        "claims": len(base.claims),
        "evidence_claims": len(evidence),
        "claims_passing_0_2_scanner": sum(not old_scan(c) for c in base.claims),
        "withheld_by_0_2_scanner": sorted(c.claim_id for c in evidence if old_scan(c)),
        "withheld_by_0_3_scanner": sorted(
            c.claim_id for c in evidence if findings(_render(c, set(), ()))
        ),
    }
    before = compile_scientific(base, token_budget=8000, route="agent")
    result["before_included"] = len(before.included)
    result["before_shared_cohorts"] = [list(x) for x in before.shared_cohorts]

    feeds: dict[str, Ledger] = {}
    if watch:
        with watch.open(encoding="utf-8-sig", newline="") as rows:
            feeds["retraction_watch_csv"] = base.import_watch(rows)
    failures: dict[str, list[str]] = {}
    if not offline:
        for name, kwargs in (
            ("crossref_api", {"sources": ["crossref"]}),
            ("europe_pmc_api", {"sources": ["europe_pmc"]}),
            ("pubmed_api", {"sources": ["pubmed"]}),
            ("openalex_api", {"sources": ["openalex"]}),
        ):
            for attempt in range(3):
                feeds[name], report = refresh(base, **kwargs)
                failures[name] = list(report.failures)
                if not report.failures:
                    break
                time.sleep(5 * (attempt + 1))
    scores = {}
    for name, state in feeds.items():
        hits = flagged(state)
        scores[name] = {
            "lookup_failures": failures.get(name, []),
            "flagged": sorted(hits),
            "true_positive": len(hits & RETRACTED),
            "false_positive": len(hits - RETRACTED),
            "missed": sorted(RETRACTED - hits),
        }
    result["feeds"] = scores
    if not feeds:
        return result

    state = base
    for name in feeds:
        state = state.update(*feeds[name].notices)
    tasks = state.review_queue()
    result["review_queue"] = [
        {
            "claim_id": t.claim_id,
            "action": t.action,
            "changes": sorted({n.change for n in t.triggers}),
            "unaffected_inputs": list(t.unaffected_inputs),
        }
        for t in tasks
    ]
    after = compile_scientific(state, token_budget=8000, route="agent")
    result["after_included"] = list(after.included)
    assert SOUND <= set(after.included), "sound trials must stay available"
    assert not RETRACTED & set(after.included), "retracted sources must be held"

    # A researcher excludes the retracted sources and the conclusions built on them,
    # then records revised conclusions from the remaining randomized evidence.
    for key in [t.claim_id for t in tasks]:
        state = state.resolve_claim(
            key,
            decision="excluded",
            reviewer="evaluation script",
            rationale="source retracted; conclusion rebuilt from current evidence",
            decided_on="2026-12-16",
        )
    revised = (
        Claim(
            claim_id="conclusion-hydroxychloroquine-v2",
            source_id="agent-notes/day-8",
            source_version=1,
            kind="conclusion",
            statement="Two randomized trials found no mortality benefit from hydroxychloroquine "
            "in hospitalized Covid-19. The registry signal of harm was retracted.",
            depends_on=(
                "recovery-hydroxychloroquine-28-day-mortality",
                "solidarity-hydroxychloroquine-mortality",
            ),
            routes=("local", "agent"),
        ),
        Claim(
            claim_id="conclusion-mediterranean-diet-v2",
            source_id="agent-notes/day-8",
            source_version=1,
            kind="conclusion",
            statement="The republished PREDIMED analysis, which does not assume full "
            "randomization, reported fewer major cardiovascular events with olive oil.",
            depends_on=("predimed-2018-mediterranean-diet-cardiovascular-events",),
            routes=("local", "agent"),
        ),
    )
    state = state.append(*revised)
    final = compile_scientific(state, token_budget=8000, route="agent")
    small = compile_scientific(state, token_budget=900, route="agent", manifest=True)
    manifest = json.loads(small.text.splitlines()[-1])["ctxbio_manifest"]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "day-8.checkpoint.json"
        save_checkpoint(state, path)
        restored = load_ledger(path)
    result |= {
        "excluded_after_review": list(state.excluded()),
        "final_included": list(final.included),
        "final_pending": len(state.review_queue()),
        "small_budget": {
            "budget": 900,
            "sent": list(small.included),
            "manifest": manifest,
        },
        "checkpoint_round_trip": restored == state,
        "originals_retained": len(state.claims),
    }
    assert {"conclusion-hydroxychloroquine-v2", "conclusion-mediterranean-diet-v2"} <= set(
        final.included
    )
    assert index  # every original stays recoverable locally
    return result


# B. Scanner on real abstracts -------------------------------------------------

QUERY = (
    'PUB_TYPE:"Randomized Controlled Trial" AND HAS_ABSTRACT:y AND SRC:MED '
    "AND FIRST_PDATE:[2022-03-01 TO 2022-03-31]"
)


def abstracts(cache: Path, pages: int = 10) -> list[dict]:
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    out, cursor = [], "*"
    for _ in range(pages):
        params = {
            "query": QUERY,
            "resultType": "core",
            "format": "json",
            "pageSize": 100,
            "cursorMark": cursor,
        }
        url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search?"
        try:
            data = _get_json(url + urllib.parse.urlencode(params), timeout=90, retries=5)
        except OSError:
            break  # Keep the pages already retrieved. The count is reported.
        out += [
            {"pmid": r.get("pmid"), "abstractText": r.get("abstractText", "")}
            for r in data["resultList"]["result"]
        ]
        if data.get("nextCursorMark") in (None, cursor):
            break
        cursor = data["nextCursorMark"]
        time.sleep(1)
    unique = list({r["pmid"]: r for r in out if r["pmid"] and r["abstractText"]}.values())
    cache.write_text(json.dumps(unique), encoding="utf-8")
    return unique


def ci_sentences(text: str) -> list[str]:
    text = clean_abstract(text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(])", re.sub(r"\s+", " ", text))
    return [p.strip() for p in parts if re.search(r"\bCI\b|confidence interval", p)]


PII = {
    "phone": "Contact +1 (555) 123-4567.",
    "email": "Contact jane.doe@example.org.",
    "card": "Card 4111 1111 1111 1111.",
}


def scanner(cache: Path) -> dict:
    records = abstracts(cache)
    rows = [(r["pmid"], s) for r in records for s in ci_sentences(r["abstractText"])]

    def claim(i: int, text: str) -> Claim:
        return Claim(
            claim_id=f"rct-{i}",
            source_id="10.5555/eval",
            source_version=1,
            population=Population(sample_size=100),
            study_design="randomized controlled trial",
            outcome="primary outcome",
            effect_size=text,
            uncertainty="as reported",
            routes=("agent",),
        )

    old = [p for i, (p, s) in enumerate(rows) if old_scan(claim(i, s))]
    new = [p for i, (p, s) in enumerate(rows) if findings(_render(claim(i, s), set(), ()))]
    with_ci = {p for p, _ in rows}
    injected = {
        kind: sum(
            bool(findings(_render(claim(i, s + " " + text), set(), ())))
            for i, (_, s) in enumerate(rows)
        )
        for kind, text in PII.items()
    }
    return {
        "query": QUERY,
        "abstracts": len(records),
        "abstracts_reporting_ci": len(with_ci),
        "ci_sentences": len(rows),
        "withheld_0_2": len(old),
        "withheld_0_2_rate": round(len(old) / max(1, len(rows)), 4),
        "abstracts_affected_0_2": len(set(old)),
        "withheld_0_3": len(new),
        "withheld_0_3_rate": round(len(new) / max(1, len(rows)), 4),
        "injected_pii_blocked_0_3": {k: f"{v}/{len(rows)}" for k, v in injected.items()},
        "pmids": sorted(with_ci),
    }


# C. Conflict-aware meta-analysis ----------------------------------------------


def reml(yi: list[float], vi: list[float]) -> tuple[float, float, float]:
    """Random-effects REML estimate, SE and tau^2 by Fisher scoring."""
    k = len(yi)
    if k == 1:
        return yi[0], math.sqrt(vi[0]), 0.0
    tau2 = 0.0
    for _ in range(500):
        w = [1 / (v + tau2) for v in vi]
        mu = sum(wi * y for wi, y in zip(w, yi, strict=True)) / sum(w)
        sw, sw2 = sum(w), sum(wi * wi for wi in w)
        p_trace = sw - sw2 / sw
        resid = sum(wi * wi * (y - mu) ** 2 for wi, y in zip(w, yi, strict=True))
        score = resid - p_trace
        info = sum(wi**2 for wi in w) - 2 * sum(wi**3 for wi in w) / sw + (sw2 / sw) ** 2
        step = score / info
        new = max(0.0, tau2 + step)
        if abs(new - tau2) < 1e-12:
            tau2 = new
            break
        tau2 = new
    w = [1 / (v + tau2) for v in vi]
    mu = sum(wi * y for wi, y in zip(w, yi, strict=True)) / sum(w)
    return mu, math.sqrt(1 / sum(w)), tau2


def r_pool(rows: list[dict]) -> list[float] | None:
    if shutil.which("Rscript") is None:
        return None
    with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
        writer = csv.DictWriter(f, fieldnames=["yi", "vi"])
        writer.writeheader()
        writer.writerows({"yi": r["yi"], "vi": r["vi"]} for r in rows)
    out = subprocess.run(
        ["Rscript", str(HERE / "meta.R"), "pool", f.name], capture_output=True, text=True
    )
    Path(f.name).unlink()
    return [float(x) for x in out.stdout.split()[:3]] if out.returncode == 0 else None


EFFECT = re.compile(r"(-?\d+\.\d+)")


def meta(name: str, measure: str, benefit_below_zero: bool) -> dict:
    data = list(csv.DictReader((HERE / f"{name}.csv").open(encoding="utf-8")))

    def direction(y: float, v: float) -> str:
        lo, hi = y - 1.96 * math.sqrt(v), y + 1.96 * math.sqrt(v)
        if lo <= 0 <= hi:
            return "null"
        return "positive" if (hi < 0) == benefit_below_zero else "negative"

    claims = tuple(
        Claim(
            claim_id=f"{name}-{int(r['id']):02d}",
            source_id=f"metadat/{name}/{r['id']}",
            source_version=1,
            population=Population(description=r["label"], sample_size=int(r["n"])),
            study_design="comparative study",
            outcome=measure,
            result_direction=direction(float(r["yi"]), float(r["vi"])),
            effect_size=f"{measure} {r['yi']}",
            uncertainty=f"sampling variance {r['vi']}",
            comparison_id=name,
            routes=("agent",),
        )
        for r in data
    )
    full = reml([float(r["yi"]) for r in data], [float(r["vi"]) for r in data])
    out: dict = {
        "studies": len(claims),
        "directions": {
            d: sum(c.result_direction == d for c in claims)
            for d in ("positive", "null", "negative")
        },
        "reml_full": [round(x, 6) for x in full],
        "reml_full_metafor": r_pool(data),
        "single_call": [],
    }

    def rows(text: str) -> list[dict]:
        found = []
        for line in text.splitlines():
            row = json.loads(line)
            if "claim_id" in row:
                found.append(
                    {
                        "id": row["claim_id"],
                        "yi": float(EFFECT.search(row["effect_size"])[1]),
                        "vi": float(EFFECT.search(row["uncertainty"])[1]),
                        "dir": row["result_direction"],
                    }
                )
        return found

    for budget in (512, 1024, 2048, 4096):
        entry: dict = {"budget": budget}
        for policy in ("all", "representative"):
            state = Ledger(claims=claims, protocol=Protocol(conflict_policy=policy))
            got = rows(compile_scientific(state, token_budget=budget, route="agent").text)
            label = "0_2_all" if policy == "all" else "0_3_representative"
            entry[label] = {
                "studies": len(got),
                "directions": sorted({r["dir"] for r in got}),
                "reml": round(reml([r["yi"] for r in got], [r["vi"] for r in got])[0], 6)
                if got
                else None,
            }
        numeric = Ledger(
            claims=tuple(
                c.model_copy(
                    update={
                        "estimate": float(r["yi"]),
                        "standard_error": math.sqrt(float(r["vi"])),
                        "measure": measure,
                    }
                )
                for c, r in zip(claims, data, strict=True)
            )
        )
        text = compile_scientific(numeric, token_budget=budget, route="agent").text
        got = rows(text)
        pooled = [
            json.loads(x)["ctxbio_comparison"]
            for x in text.splitlines()
            if "ctxbio_comparison" in x
        ]
        entry["0_4_with_pooled_summary"] = {
            "studies": len(got),
            "reml_from_studies_sent": round(
                reml([r["yi"] for r in got], [r["vi"] for r in got])[0], 6
            )
            if got
            else None,
            "pooled_estimate_line": pooled[0]["pooled_estimate"] if pooled else None,
            "pooled_from_k": pooled[0]["k_with_estimates"] if pooled else None,
        }
        out["single_call"].append(entry)

    batching = []
    for budget in (512, 1024, 2048):
        entry = {"budget": budget}
        for policy in ("all", "representative"):
            state = Ledger(claims=claims, protocol=Protocol(conflict_policy=policy))
            label = "0_2_all" if policy == "all" else "0_3_representative"
            try:
                pages = compile_batches(state, token_budget=budget, route="agent")
            except BudgetExceededError as exc:
                entry[label] = {"error": str(exc)}
                continue
            seen: dict[str, dict] = {}
            for page in pages:
                for r in rows(page.text):
                    assert seen.setdefault(r["id"], r) == r
            source = {f"{name}-{int(r['id']):02d}": r for r in data}
            exact = all(
                seen[k]["yi"] == float(source[k]["yi"]) and seen[k]["vi"] == float(source[k]["vi"])
                for k in source
            )
            pooled = reml([r["yi"] for r in seen.values()], [r["vi"] for r in seen.values()])
            entry[label] = {
                "batches": len(pages),
                "studies_covered": len(seen),
                "every_batch_shows_disagreement": all(
                    len({r["dir"] for r in rows(p.text)}) > 1 for p in pages
                ),
                "estimates_exact": exact,
                "reml_after_batches": round(pooled[0], 6),
            }
        batching.append(entry)
    out["batches"] = batching
    return out


def scale(watch: Path, n: int = 10_000) -> dict:
    """Time the full pipeline on a ledger of n retracted and n unlisted DOIs."""
    import random

    rng = random.Random(7)
    with watch.open(encoding="utf-8-sig", newline="") as rows:
        dois = sorted(
            {
                r["OriginalPaperDOI"].strip()
                for r in csv.DictReader(rows)
                if r["OriginalPaperDOI"].strip().startswith("10.")
                and r["RetractionNature"] == "Retraction"
            }
        )
    listed = rng.sample(dois, n)

    def paper(i: int, doi: str) -> Claim:
        return Claim(
            claim_id=f"paper-{i}",
            source_id=doi,
            source_version=1,
            population=Population(sample_size=50 + i % 500),
            study_design="observational",
            outcome="outcome",
            effect_size=f"OR {1 + i % 97 / 100:.2f}",
            uncertainty=f"95% CI {0.5 + i % 37 / 100:.2f} to {1.5 + i % 41 / 100:.2f}",
            routes=("agent",),
        )

    papers = [paper(i, d) for i, d in enumerate(listed)]
    papers += [paper(n + i, f"10.99999/ctxbio-unlisted-{i}") for i in range(n)]
    conclusions = [
        Claim(
            claim_id=f"conclusion-{j}",
            source_id="agent-notes",
            source_version=1,
            kind="conclusion",
            statement=f"Synthesis {j}",
            depends_on=tuple(sorted({f"paper-{rng.randrange(2 * n)}" for _ in range(5)})),
            routes=("agent",),
        )
        for j in range(n // 5)
    ]
    timings = {}
    t = time.perf_counter()
    state = Ledger(claims=tuple(papers + conclusions))
    timings["build_s"] = time.perf_counter() - t
    t = time.perf_counter()
    grown = Ledger(claims=())
    for claim in papers + conclusions:
        grown = grown.append(claim)
    timings["append_one_at_a_time_s"] = time.perf_counter() - t
    assert grown == state
    t = time.perf_counter()
    with watch.open(encoding="utf-8-sig", newline="") as rows:
        state = state.import_watch(rows)
    timings["import_full_feed_s"] = time.perf_counter() - t
    t = time.perf_counter()
    tasks = state.review_queue()
    timings["review_queue_s"] = time.perf_counter() - t
    held = {k.claim_id for k in tasks}
    t = time.perf_counter()
    one = compile_scientific(state, token_budget=100_000, route="agent", manifest=True)
    timings["compile_100k_tokens_s"] = time.perf_counter() - t
    t = time.perf_counter()
    pages = compile_batches(state, token_budget=50_000, route="agent", skip_unavailable=True)
    timings["batches_50k_tokens_s"] = time.perf_counter() - t
    covered = {k for p in pages for k in p.included}
    return {
        "claims": len(state.claims),
        "feed_rows": "full Crossref Retraction Watch CSV",
        "retracted_papers_flagged": sum(f"paper-{i}" in held for i in range(n)),
        "unlisted_papers_flagged": sum(f"paper-{i}" in held for i in range(n, 2 * n)),
        "pending_reviews": len(tasks),
        "single_call_records": len(one.included),
        "batches": len(pages),
        "batch_records_covered": len(covered),
        "every_available_record_covered": covered == set(state.index()) - held,
        "timings": {k: round(v, 2) for k, v in timings.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch", type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument(
        "--scale", action="store_true", help="Run the timing study (needs --watch)."
    )
    parser.add_argument("--abstracts", type=Path, default=Path("europe-pmc-rct-2022-03.json"))
    parser.add_argument("--out", type=Path, default=HERE / "results.json")
    args = parser.parse_args()
    report = {
        "ctxbio": ctxbio.__version__,
        "living_evidence": living_evidence(args.watch, args.offline),
        "meta_analysis": {
            "bcg": meta("bcg", "log risk ratio", benefit_below_zero=True),
            "bangertdrowns2004": meta("bangertdrowns2004", "SMD", benefit_below_zero=False),
        },
    }
    if args.scale and args.watch:
        report["scale"] = scale(args.watch)
        print(report["scale"])
    if not args.offline or args.abstracts.exists():
        report["scanner"] = scanner(args.abstracts)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "scanner"}, indent=1)[:6000])
    if "scanner" in report:
        print({k: v for k, v in report["scanner"].items() if k != "pmids"})


if __name__ == "__main__":
    main()
