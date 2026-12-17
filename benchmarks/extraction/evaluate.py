"""Score claim extraction against double-annotated Evidence Inference 2.0 labels.

Gold set: test-split prompts (intervention, comparator, outcome) in which at least
two doctors gave the same validated label and the evidence lies in the abstract.
Labels: significantly increased, significantly decreased, no significant difference.

Methods:
- ``rules``: a deterministic keyword and statistics baseline. No model.
- ``--model``: a ``ctxbio.drafters`` backend drafts with the given focus, then code
  verifies. ``--backend ollama`` (default, local), ``openai`` (any compatible
  server) or ``claude``. Raw output is cached per backend and model, so scoring
  can be rerun for free and audited. Results for each backend accumulate.

Usage:
    python benchmarks/extraction/evaluate.py --data DIR [--limit 200] [--model]
        [--backend ollama|openai|claude] [--model-name NAME] [--base-url URL]

DIR must contain annotations_merged.csv, prompts_merged.csv and test_article_ids.txt
from https://github.com/jayded/evidence-inference/tree/master/annotations.
"""

from __future__ import annotations

import argparse
import collections
import csv
import html
import json
import random
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ctxbio.drafters import make_drafter
from ctxbio.extract import (
    DraftComparison,
    draft_comparisons,
    ei_label,
    numbers_in,
    quote_found,
    verify,
)
from ctxbio.sources import EUROPE_PMC, _get_json, clean_abstract

LABELS = ("significantly increased", "significantly decreased", "no significant difference")
HERE = Path(__file__).parent


def gold(data: Path) -> tuple[list[dict], dict]:
    test = {x.strip() for x in (data / "test_article_ids.txt").read_text().split() if x.strip()}
    prompts = {
        r["PromptID"]: r
        for r in csv.DictReader((data / "prompts_merged.csv").open(encoding="utf-8"))
    }
    by: dict[str, list[dict]] = collections.defaultdict(list)
    for a in csv.DictReader((data / "annotations_merged.csv").open(encoding="utf-8")):
        if a["PMCID"] in test and a["Valid Label"] == "True" and a["Valid Reasoning"] == "True":
            by[a["PromptID"]].append(a)
    multi = {k: v for k, v in by.items() if len({x["UserID"] for x in v}) >= 2}
    agree = {k: v for k, v in multi.items() if len({x["Label"] for x in v}) == 1}
    items = []
    for key, anns in sorted(agree.items(), key=lambda kv: int(kv[0])):
        evidence = [x["Annotations"] for x in anns if x["In Abstract"] == "True"]
        if not evidence:
            continue
        p = prompts[key]
        items.append(
            {
                "prompt_id": key,
                "pmcid": p["PMCID"],
                "intervention": p["Intervention"],
                "comparator": p["Comparator"],
                "outcome": p["Outcome"],
                "label": anns[0]["Label"],
                "evidence": evidence,
            }
        )
    stats = {
        "prompts_with_two_or_more_annotators": len(multi),
        "annotators_agree": len(agree),
        "agreement_rate": round(len(agree) / max(1, len(multi)), 4),
        "gold_with_evidence_in_abstract": len(items),
    }
    return items, stats


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


# Deterministic baseline -------------------------------------------------------

_NULL = re.compile(
    r"no (?:statistically )?significant|not (?:statistically )?significant|did not (?:differ|change)|"
    r"no (?:significant )?differences?|similar|comparable|\bns\b|p\s*[>=≥]\s*0\.(?:0[5-9]|[1-9])",
    re.I,
)
_SIG = re.compile(r"significant|p\s*[<≤]\s*0\.0|p\s*=\s*0\.0[0-4]|p\s*<\s*\.0", re.I)
_UP = re.compile(r"increas|higher|greater|more|improv|elevat|rose|longer|larger|gain", re.I)
_DOWN = re.compile(r"decreas|lower|reduc|less|fewer|declin|shorter|smaller|drop|fell", re.I)


def rules(abstract: str, item: dict) -> str | None:
    words = {w for w in re.findall(r"[a-z0-9]{3,}", item["outcome"].casefold())}
    best, score = None, 0.0
    for sentence in re.split(r"(?<=[.;])\s+", abstract):
        hits = len(words & set(re.findall(r"[a-z0-9]{3,}", sentence.casefold())))
        cue = bool(_NULL.search(sentence) or _SIG.search(sentence))
        value = hits + (0.5 if cue else 0)
        if value > score:
            best, score = sentence, value
    if best is None:
        return None
    if _NULL.search(best):
        return "no significant difference"
    if _SIG.search(best):
        up, down = len(_UP.findall(best)), len(_DOWN.findall(best))
        if up != down:
            return "significantly increased" if up > down else "significantly decreased"
    return None


# Scoring ------------------------------------------------------------------------


def score(pairs: list[tuple[str, str | None]]) -> dict:
    n = len(pairs)
    answered = [(g, p) for g, p in pairs if p is not None]
    correct = sum(g == p for g, p in pairs)
    f1s = []
    for label in LABELS:
        tp = sum(g == label and p == label for g, p in pairs)
        fp = sum(g != label and p == label for g, p in pairs)
        fn = sum(g == label and p != label for g, p in pairs)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    return {
        "items": n,
        "answered": len(answered),
        "accuracy": round(correct / max(1, n), 4),
        "accuracy_when_answered": round(
            sum(g == p for g, p in answered) / max(1, len(answered)), 4
        ),
        "macro_f1": round(sum(f1s) / len(f1s), 4),
    }


def verifier_check(sample: list[dict], abstracts: dict[str, str]) -> dict:
    """Does the verifier accept what doctors marked, and catch a changed number?"""
    quotes = quotes_ok = 0
    printed = printed_ok = 0
    perturbed = caught = 0
    for item in sample:
        text = abstracts[item["pmcid"]]
        found = numbers_in(text)
        for raw_span in item["evidence"]:
            # The dataset stores full-text spans with HTML entities such as &lt;.
            span = html.unescape(raw_span)
            if not span.strip() or _norm(span)[:60] not in _norm(text):
                continue
            quotes += 1
            quotes_ok += quote_found(span, text)
            for value in numbers_in(span):
                printed += 1
                printed_ok += value in found
            for token in re.findall(r"(?<![\w.])\d+\.\d+(?![\w.])", span):
                perturbed += 1
                changed = float(token[:-1] + str((int(token[-1]) + 1) % 10))
                caught += changed not in found
    return {
        "counts": {
            "quotes": [quotes_ok, quotes],
            "numbers": [printed_ok, printed],
            "changes": [caught, perturbed],
        },
        "doctor_quotes_checked": quotes,
        "accepted_verbatim": round(quotes_ok / max(1, quotes), 4),
        "numbers_in_doctor_quotes": printed,
        "numbers_accepted": round(printed_ok / max(1, printed), 4),
        "decimals_changed_by_one_last_digit": perturbed,
        "changes_caught": round(caught / max(1, perturbed), 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--model", action="store_true", help="Run a drafter on every item.")
    parser.add_argument("--backend", default="ollama", choices=["ollama", "openai", "claude"])
    parser.add_argument(
        "--model-name", default=None, help="Defaults to qwen3:4b or claude-opus-5-5."
    )
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--api-key-env", default=None)
    parser.add_argument("--effort", default="medium", help="Claude only.")
    parser.add_argument("--workers", type=int, default=1, help="Concurrent requests.")
    parser.add_argument("--out", type=Path, default=HERE / "results.json")
    args = parser.parse_args()

    items, stats = gold(args.data)
    cache = args.data / "abstracts.json"
    abstracts = json.loads(cache.read_text()) if cache.exists() else {}
    missing = sorted({i["pmcid"] for i in items} - abstracts.keys())
    for start in range(0, len(missing), 25):
        chunk = missing[start : start + 25]
        query = " OR ".join(f"PMCID:PMC{c}" for c in chunk)
        params = {"query": query, "resultType": "core", "format": "json", "pageSize": 100}
        try:
            data = _get_json(
                EUROPE_PMC + "?" + urllib.parse.urlencode(params), timeout=90, retries=5
            )
        except OSError:
            continue  # Left out of the cache. A rerun fetches only what is missing.
        for row in data["resultList"]["result"]:
            pmcid = str(row.get("pmcid", "")).removeprefix("PMC")
            abstracts[pmcid] = clean_abstract(row.get("abstractText") or "")
        for c in chunk:
            abstracts.setdefault(c, "")
        cache.write_text(json.dumps(abstracts))
        time.sleep(0.5)
    # Keep items whose annotated evidence is in the abstract text we retrieved.
    usable = [
        i
        for i in items
        if abstracts.get(i["pmcid"])
        and any(
            _norm(html.unescape(e))[:60] in _norm(abstracts[i["pmcid"]])
            for e in i["evidence"]
            if e.strip()
        )
    ]
    random.Random(args.seed).shuffle(usable)
    sample = usable[: args.limit]
    stats |= {"usable_with_retrieved_abstract": len(usable), "sample": len(sample)}
    report: dict = {"dataset": "Evidence Inference 2.0 test split", "gold": stats}
    report["label_counts"] = dict(collections.Counter(i["label"] for i in sample))
    report["rules"] = score([(i["label"], rules(abstracts[i["pmcid"]], i)) for i in sample])

    report["verifier_on_real_evidence"] = verifier_check(sample, abstracts)

    previous = json.loads(args.out.read_text()) if args.out.exists() else {}
    report["drafters"] = previous.get("drafters", {})
    if args.model:
        drafter = make_drafter(
            args.backend,
            model=args.model_name,
            base_url=args.base_url,
            api_key_env=args.api_key_env,
            effort=args.effort,
        )
        slug = re.sub(r"[^A-Za-z0-9.]+", "-", drafter.name)
        raw_path = args.data / f"drafts-{slug}.json"
        raw = json.loads(raw_path.read_text()) if raw_path.exists() else {}
        seconds: list[float] = []
        lock = threading.Lock()

        def run(item: dict) -> None:
            focus = {k: item[k] for k in ("intervention", "comparator", "outcome")}
            started = time.perf_counter()
            try:
                found = draft_comparisons(abstracts[item["pmcid"]], focus=focus, drafter=drafter)
                result: object = [c.model_dump() for c in found]
            except Exception as exc:  # recorded and scored as unanswered
                result = {"error": type(exc).__name__}
            with lock:
                raw[item["prompt_id"]] = result
                seconds.append(time.perf_counter() - started)
                raw_path.write_text(json.dumps(raw))

        todo = [i for i in sample if i["prompt_id"] not in raw]
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(run, todo))
        pairs, verified, unsafe, problems = [], [], 0, collections.Counter()
        errors = collections.Counter()
        for item in sample:
            out = raw.get(item["prompt_id"])
            label = None
            ok = False
            if isinstance(out, dict):
                errors[out.get("error", "unknown")] += 1
            elif isinstance(out, list) and out:
                draft = DraftComparison(**out[0])
                label = ei_label(draft)
                issues = verify(draft, abstracts[item["pmcid"]])
                problems.update(p.split("=")[0].split(" does")[0] for p in issues)
                ok = not issues
            pairs.append((item["label"], label))
            if ok:
                verified.append((item["label"], label))
                unsafe += label is not None and label != item["label"]
        report["drafters"][drafter.name] = {
            "local": args.backend == "ollama"
            or bool(
                args.base_url and re.match(r"https?://(localhost|127\.0\.0\.1)", args.base_url)
            ),
            "all_drafts": score(pairs),
            "verified_drafts": score(verified),
            "verification_pass_rate": round(len(verified) / max(1, len(sample)), 4),
            "wrong_but_verified": unsafe,
            "verification_problems": dict(problems.most_common()),
            "errors": dict(errors),
            "median_seconds_per_item_this_run": round(sorted(seconds)[len(seconds) // 2], 1)
            if seconds
            else None,
            "workers": args.workers,
        }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
