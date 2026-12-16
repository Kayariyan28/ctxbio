"""CTXBio 0.3 behaviour. Identifiers in notice fixtures are real; claims are minimal."""

import json

import pytest
from ctxbudgeter import TokenCounter
from typer.testing import CliRunner

from ctxbio import (
    Claim,
    IntegrityError,
    Ledger,
    Notice,
    Population,
    Protocol,
    ResearchRun,
    Resolution,
    compile_batches,
    compile_scientific,
    load_ledger,
    save_checkpoint,
)
from ctxbio.cli import app
from ctxbio.scan import findings
from ctxbio.sources import identifiers, refresh

RUN = ResearchRun(protocol_version="p1", code_version="c1")


def study(key, direction="positive", **kw):
    data = dict(
        claim_id=key,
        source_id=f"10.5555/{key}",
        source_version=1,
        population=Population(sample_size=100 + len(key)),
        study_design="randomized_trial",
        outcome="mortality",
        result_direction=direction,
        effect_size="rate ratio 1.09 (95% CI 0.97 to 1.23)",
        uncertainty="P = 0.15",
        routes=("agent",),
    )
    return Claim(**(data | kw))


def rows(text):
    return [json.loads(line) for line in text.splitlines()]


# Scanner -----------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "HR 1.335, 95% CI 1.223-1.457",
        "rate ratio 1.09 (0.97 to 1.23); P = 0.15",
        "OR 2.70 (2.08 to 3.51) 10.2% vs 5.2%",
        "geometric mean ratio 1.117 (1.034, 1.205)",
        "Median follow-up was 35\u00b72 months (IQR 31\u00b75-41\u00b73). 16 (50% [95% CI 32-68])",
        "10.1016/S0140-6736(20)31180-6",
        "ISRCTN50189673 NCT04381936 PMID: 32450107",
        "recovery-hydroxychloroquine-28-day-mortality",
        "mean difference −0.25 (−0.41 to −0.09)",  # noqa: RUF001 - real minus signs
    ],
)
def test_scientific_notation_is_not_pii(text):
    assert findings(text) == ()


@pytest.mark.parametrize(
    "text",
    [
        "call +1 (555) 123-4567",
        "555.123.4567",
        "020 7946 0958",
        "card 4111 1111 1111 1111",
        "contact jane@example.org",
        "sk-ant-abcdefghijklmnop1234",
        "ghp_abcdefghijklmnopqrstuvwxyz12",
        "a3F9kLm2Qx8vZ1pR7tY4wE6uI0oP5sDg",
        "PASSWORD=hunter2hunter",
    ],
)
def test_real_identifiers_and_secrets_still_block(text):
    assert findings(text)


def test_confidence_intervals_reach_the_recipient():
    ci = study("recovery", effect_size="HR 1.335, 95% CI 1.223-1.457", required=True)
    leak = study("leak", statement="call +1 (555) 123-4567", kind="evidence")
    result = compile_scientific(Ledger(claims=(ci, leak)), token_budget=4000, route="agent")
    assert result.included == ("recovery",)
    assert dict(result.decisions)["leak"] == "scanner_denied"


# Conflicts ---------------------------------------------------------------


def meta(n=30, policy="representative"):
    claims = tuple(
        study(f"t{i:02d}", "null" if i % 3 == 0 else "positive", comparison_id="bcg")
        for i in range(n)
    )
    return Ledger(claims=claims, protocol=Protocol(conflict_policy=policy))


def test_representatives_keep_disagreement_visible_in_small_bundles():
    state = meta()
    result = compile_scientific(state, token_budget=1200, route="agent")
    directions = {state.index()[k].result_direction for k in result.included}
    assert directions == {"positive", "null"}
    first = rows(result.text)[0]
    assert first["comparison_directions"] == {"null": 10, "positive": 20}
    assert len(first["conflicting_claims"]) == 1
    pages = compile_batches(state, token_budget=1200, route="agent")
    assert {k for p in pages for k in p.included} == set(state.index())
    for page in pages:
        assert {state.index()[k].result_direction for k in page.included} == {"positive", "null"}


def test_all_policy_keeps_the_previous_indivisible_group():
    state = meta(policy="all")
    assert compile_scientific(state, token_budget=1200, route="agent").included == ()
    full = compile_scientific(state, token_budget=20000, route="agent")
    assert len(full.included) == 30


def test_representative_prefers_a_sendable_claim():
    a = study("a", comparison_id="g")
    b = study("b", "null", comparison_id="g", population=Population(sample_size=9999), routes=())
    c = study("c", "null", comparison_id="g")
    result = compile_scientific(Ledger(claims=(a, b, c)), token_budget=4000, route="agent")
    assert set(result.included) == {"a", "c"}
    assert rows(result.text)[0]["conflicting_claims"] == ["c"]


# Manifest ----------------------------------------------------------------


def test_manifest_names_omitted_sendable_records_and_counts_the_rest():
    claims = (*(study(f"s{i}") for i in range(12)), study("private", routes=("local",)))
    state = Ledger(claims=claims).update(
        Notice(source_id="10.5555/s0", change="retracted", reference="n1")
    )
    result = compile_scientific(state, token_budget=700, route="agent", manifest=True)
    note = rows(result.text)[-1]["ctxbio_manifest"]
    assert result.used_tokens == TokenCounter().count(result.text) <= 700
    assert note["records_in_ledger"] == 13
    assert note["records_sent"] == len(result.included) < 11
    assert note["withheld"] == {"pending_review": 1, "route_denied": 1}
    assert set(note["omitted_sendable"]) == {f"s{i}" for i in range(1, 12)} - set(result.included)
    assert "private" not in result.text and '"s0"' not in result.text
    complete = compile_scientific(
        Ledger(claims=claims[:2]), token_budget=4000, route="agent", manifest=True
    )
    assert rows(complete.text)[-1] == {
        "ctxbio_manifest": {"records_in_ledger": 2, "records_sent": 2}
    }


# Batches -----------------------------------------------------------------


def test_skip_unavailable_covers_everything_that_can_travel():
    a, b = study("a"), study("b")
    c = Claim(
        claim_id="c",
        source_id="lab/c",
        source_version=1,
        kind="conclusion",
        statement="synthesis",
        depends_on=("a", "b"),
        routes=("agent",),
    )
    state = Ledger(claims=(a, b, c)).update(
        Notice(source_id="10.5555/a", change="retracted", reference="n")
    )
    with pytest.raises(IntegrityError):
        compile_batches(state, token_budget=4000, route="agent")
    pages = compile_batches(state, token_budget=4000, route="agent", skip_unavailable=True)
    assert {k for p in pages for k in p.included} == {"b"}
    assert dict(pages[0].withheld) == {"a": "pending_review", "c": "pending_review"}


# Resolutions -------------------------------------------------------------


def chain():
    a = study("a")
    h = Claim(
        claim_id="h",
        source_id="lab/h",
        source_version=1,
        kind="conclusion",
        statement="conclusion",
        depends_on=("a",),
        routes=("agent",),
    )
    return Ledger(claims=(a, h), run=RUN).update(
        Notice(source_id="10.5555/a", change="corrected", reference="erratum-1")
    )


def test_clearing_a_source_keeps_descendants_on_hold():
    state = chain()
    assert [t.claim_id for t in state.review_queue()] == ["a", "h"]
    cleared = state.resolve_claim("a", decision="cleared", reviewer="rv", rationale="typo only")
    assert [(t.claim_id, t.action) for t in cleared.review_queue()] == [("h", "reassess")]
    result = compile_scientific(cleared, token_budget=4000, route="agent")
    assert result.included == ("a",)
    both = cleared.resolve_claim("h", decision="cleared", reviewer="rv", rationale="unchanged")
    assert both.review_queue() == ()
    assert compile_scientific(both, token_budget=4000, route="agent").included == ("a", "h")


def test_exclusion_and_a_later_notice():
    state = chain().resolve_claim("a", decision="excluded", reviewer="rv", rationale="fatal")
    assert state.excluded() == ("a",)
    assert dict(compile_scientific(state, token_budget=4000, route="agent").decisions)["a"] == (
        "excluded_after_review"
    )
    cleared = chain().resolve_claim("a", decision="cleared", reviewer="rv", rationale="minor")
    again = cleared.update(Notice(source_id="10.5555/a", change="retracted", reference="ret-2"))
    task = again.review_queue()[0]
    assert task.claim_id == "a" and [n.reference for n in task.triggers] == ["ret-2"]


def test_resolutions_survive_checkpoints_and_validate(tmp_path):
    state = chain().resolve_claim("a", decision="cleared", reviewer="rv", rationale="minor")
    path = tmp_path / "c.json"
    save_checkpoint(state, path)
    assert load_ledger(path) == state
    with pytest.raises(ValueError):
        state.resolve_claim("a", decision="cleared", reviewer="rv", rationale="again")
    with pytest.raises(ValueError):
        state.resolve(
            Resolution(
                claim_id="zz", references=("x",), decision="cleared", reviewer="r", rationale="r"
            )
        )


# Crossref ----------------------------------------------------------------

MEHRA = {
    "DOI": "10.1016/s0140-6736(20)31180-6",
    "updated-by": [
        {
            "DOI": "10.1016/s0140-6736(20)31290-3",
            "type": "expression_of_concern",
            "source": "retraction-watch",
            "record-id": "23527",
        },
        {
            "DOI": "10.1016/s0140-6736(20)31249-6",
            "type": "correction",
            "source": "retraction-watch",
            "record-id": "23528",
        },
        {
            "DOI": "10.1016/s0140-6736(20)31324-6",
            "type": "retraction",
            "source": "retraction-watch",
            "record-id": "23529",
        },
        {"DOI": "10.1016/s0140-6736(20)31528-2", "type": "erratum", "source": "publisher"},
        {"DOI": "10.1016/x", "type": "something_new", "source": "publisher"},
    ],
}
CSV = (
    "Record ID,RetractionNature,RetractionDOI,OriginalPaperDOI,OriginalPaperPubMedID\n"
    "23529,Retraction,10.1016/S0140-6736(20)31324-6,10.1016/S0140-6736(20)31180-6,32450107\n"
)


def mehra():
    return study("mehra", source_id="10.1016/S0140-6736(20)31180-6", pubmed_id=32450107)


def test_crossref_updates_map_conservatively_and_dedupe_with_the_csv():
    state = Ledger(claims=(mehra(),), run=RUN).import_crossref([MEHRA])
    changes = sorted(n.change for n in state.review_queue()[0].triggers)
    assert changes == ["concern", "concern", "corrected", "corrected", "retracted"]
    merged = state.import_watch(CSV.splitlines(keepends=True))
    assert len(merged.review_queue()[0].triggers) == 5
    one = merged.resolve(
        Resolution(
            claim_id="mehra",
            references=("Retraction Watch/10.1016/S0140-6736(20)31324-6 / record 23529",),
            decision="cleared",
            reviewer="rv",
            rationale="demo",
        )
    )
    assert "retracted" not in {n.change for n in one.review_queue()[0].triggers}


def test_refresh_sends_only_identifiers_and_reports_failures():
    state = Ledger(claims=(mehra(), study("other")), run=RUN)
    seen = []

    def fake(url):
        seen.append(url)
        if "crossref" in url:
            return {"message": MEHRA} if "31180" in url else None
        if "europepmc" in url:
            return {
                "resultList": {
                    "result": [
                        {
                            "source": "MED",
                            "id": "32450107",
                            "pmid": "32450107",
                            "doi": MEHRA["DOI"],
                            "pubType": "retracted publication; journal article",
                        }
                    ]
                }
            }
        if "eutils" in url:
            return {
                "result": {
                    "uids": ["32450107"],
                    "32450107": {
                        "pubtype": ["Journal Article", "Retracted Publication"],
                        "articleids": [{"idtype": "doi", "value": MEHRA["DOI"]}],
                        "references": [
                            {"reftype": "Retraction in", "pmid": 32511943},
                            {"reftype": "Comment in", "pmid": 1},
                        ],
                    },
                }
            }
        raise TimeoutError

    assert identifiers(state) == (["10.1016/s0140-6736(20)31180-6", "10.5555/other"], ["32450107"])
    updated, report = refresh(state, fetch=fake)
    assert all("mortality" not in u and "rate" not in u for u in seen)
    assert report.flagged == {"crossref": 1, "europe_pmc": 1, "pubmed": 1, "openalex": 0}
    assert report.failures == (
        "openalex doi batch 1: TimeoutError",
        "openalex pmid batch 1: TimeoutError",
    )
    assert [t.claim_id for t in updated.review_queue()] == ["mehra"]
    assert {n.reference for n in updated.notices if n.reference.startswith("PubMed")} == {
        "PubMed/32450107 Retracted Publication",
        "PubMed/Retraction in PMID:32511943",
    }
    assert [name for name, _ in updated.run.datasets] == [
        "crossref-notices",
        "europe_pmc-notices",
        "pubmed-notices",
        "openalex-notices",
    ]
    cover = updated.coverage()
    assert cover["mehra"]["sources_found"] == ["crossref", "europe_pmc", "pubmed"]
    assert cover["other"] == {
        "sources_found": [],
        "sources_not_found": ["crossref", "europe_pmc"],
        "last_confirmed": None,
    }


def test_openalex_flags_and_the_freshness_gate():
    state = Ledger(claims=(mehra(), study("other")), protocol=Protocol(max_check_age_days=30))
    flagged = state.import_openalex(
        [
            {
                "id": "https://openalex.org/W1",
                "doi": "https://doi.org/" + MEHRA["DOI"],
                "ids": {"pmid": "https://pubmed.ncbi.nlm.nih.gov/32450107"},
                "is_retracted": True,
            },
            {"id": "W2", "doi": "https://doi.org/10.5555/other", "is_retracted": False},
        ]
    )
    assert [t.claim_id for t in flagged.review_queue()] == ["mehra"]
    from ctxbio import SourceCheck

    reasons = dict(compile_scientific(state, token_budget=4000, route="agent").decisions)
    assert reasons == {"mehra": "source_unverified", "other": "source_unverified"}
    checked = state.record_checks(
        SourceCheck(
            identifier="10.5555/other",
            source="crossref",
            checked_at="2026-12-01T00:00:00+00:00",
            found=True,
        )
    )
    fresh = compile_scientific(checked, token_budget=4000, route="agent", as_of="2026-12-16")
    assert fresh.included == ("other",)
    stale = compile_scientific(checked, token_budget=4000, route="agent", as_of="2027-02-01")
    assert dict(stale.decisions)["other"] == "source_check_stale"
    notes = Claim(
        claim_id="n",
        source_id="lab",
        source_version=1,
        kind="hypothesis",
        statement="h",
        routes=("agent",),
    )
    gated = Ledger(claims=(notes,), protocol=Protocol(max_check_age_days=1))
    assert compile_scientific(gated, token_budget=4000, route="agent").included == ("n",)


# CLI ---------------------------------------------------------------------


def test_cli_resolve_batches_manifest_and_dry_run(tmp_path):
    path = tmp_path / "held.json"
    save_checkpoint(chain(), path)
    runner = CliRunner()
    out = runner.invoke(
        app,
        [
            "resolve",
            str(path),
            "--claim",
            "a",
            "--decision",
            "cleared",
            "--reviewer",
            "rv",
            "--rationale",
            "minor",
            "--save",
            str(tmp_path / "r.json"),
        ],
    )
    assert out.exit_code == 0 and json.loads(out.stdout)["pending"] == 1
    out = runner.invoke(
        app,
        [
            "resolve",
            str(path),
            "--claim",
            "a",
            "--decision",
            "maybe",
            "--reviewer",
            "rv",
            "--rationale",
            "x",
            "--save",
            str(tmp_path / "x"),
        ],
    )
    assert out.exit_code == 2
    out = runner.invoke(
        app,
        [
            "batches",
            str(tmp_path / "r.json"),
            "-b",
            "4000",
            "--route",
            "agent",
            "--skip-unavailable",
            "--out",
            str(tmp_path / "b"),
        ],
    )
    assert out.exit_code == 0 and json.loads(out.stdout)["withheld"] == {"h": "pending_review"}
    assert (tmp_path / "b" / "batch-001.jsonl").read_text().count("\n") == 1
    out = runner.invoke(
        app, ["compile", str(tmp_path / "r.json"), "-b", "4000", "--route", "agent", "--manifest"]
    )
    assert json.loads(out.stdout.splitlines()[-1])["ctxbio_manifest"]["withheld"] == {
        "pending_review": 1
    }
    out = runner.invoke(app, ["refresh", str(path), "--save", str(tmp_path / "z"), "--dry-run"])
    assert out.exit_code == 0
    assert json.loads(out.stdout) == {"dois": ["10.5555/a"], "pmids": []}


def test_crossref_works_without_updates_add_nothing():
    state = Ledger(claims=(mehra(),))
    works = [{"DOI": MEHRA["DOI"]}, {"DOI": MEHRA["DOI"], "updated-by": None}]
    assert state.import_crossref(works).notices == ()
    with pytest.raises(ValueError):
        state.import_crossref([{"DOI": MEHRA["DOI"], "updated-by": {"type": "retraction"}}])


# Incremental append --------------------------------------------------------


def test_append_checks_only_new_claims_but_enforces_every_rule():
    base = Ledger(claims=(study("a"),), protocol=Protocol(evidence_fields=("effect_size",)))
    grown = base.append(study("b"), study("c", contradicts=("b",)))
    assert grown == Ledger(claims=grown.claims, protocol=base.protocol)
    assert hash(grown) == hash(Ledger(claims=grown.claims, protocol=base.protocol))
    for bad in (
        (study("a"),),
        (study("x"), study("x")),
        (study("d", contradicts=("zz",)),),
        (study("e", effect_size=None),),
    ):
        with pytest.raises(ValueError):
            grown.append(*bad)
    loop = [
        Claim(
            claim_id=k,
            source_id="lab",
            source_version=1,
            kind="hypothesis",
            statement=k,
            depends_on=(p,),
        )
        for k, p in (("h1", "h2"), ("h2", "h1"))
    ]
    with pytest.raises(ValueError):
        grown.append(*loop)


def test_append_requires_a_reason_to_retry_a_failed_approach():
    def exp(key, **kw):
        return Claim(
            claim_id=key,
            source_id="lab",
            source_version=1,
            kind="experiment",
            statement=key,
            approach_id="x",
            **kw,
        )

    state = Ledger(claims=(exp("e1", result_direction="failed"),))
    with pytest.raises(ValueError):
        state.append(exp("e2"))
    later = state.append(exp("e2", retry_reason="new reagent lot"))
    assert later.retry_history() == {"e2": ("e1",)}
    with pytest.raises(ValueError):
        later.append(exp("e3", result_direction="null")).append(exp("e4"))


def test_appended_ledgers_keep_resolutions_and_round_trip(tmp_path):
    state = chain().resolve_claim("a", decision="cleared", reviewer="r", rationale="minor")
    grown = state.append(study("z"))
    assert grown.resolutions == state.resolutions
    path = tmp_path / "g.json"
    save_checkpoint(grown, path)
    assert load_ledger(path) == grown


# Pooled comparison summaries --------------------------------------------------

BCG = [  # metafor dat.bcg, log risk ratio and sampling variance (escalc)
    (-0.8893113339, 0.3255847650),
    (-1.5853886572, 0.1945811214),
    (-1.3480731483, 0.4153679654),
    (-1.4415511900, 0.0200100319),
    (-0.2175473222, 0.0512101722),
    (-0.7861155858, 0.0069056185),
    (-1.6208982236, 0.2230172476),
    (0.0119523335, 0.0039615793),
    (-0.4694176487, 0.0564342105),
    (-1.3713448035, 0.0730247936),
    (-0.3393588283, 0.0124122140),
    (0.4459134006, 0.5325058452),
    (-0.0173139482, 0.0714046597),
]


def bcg(**protocol):
    claims = tuple(
        study(
            f"bcg{i:02d}",
            "positive" if y + 1.96 * v**0.5 < 0 else "null",
            comparison_id="bcg",
            estimate=y,
            standard_error=v**0.5,
            measure="log RR",
            effect_size=f"log RR {y}",
            uncertainty=f"variance {v}",
        )
        for i, (y, v) in enumerate(BCG)
    )
    return Ledger(claims=claims, protocol=Protocol(**protocol))


def summary(text):
    return [
        json.loads(x)["ctxbio_comparison"] for x in text.splitlines() if "ctxbio_comparison" in x
    ]


def test_small_selection_carries_the_full_data_reml_estimate():
    small = compile_scientific(bcg(), token_budget=900, route="agent")
    assert 0 < len(small.included) < 13
    (s,) = summary(small.text)
    assert s["k_with_estimates"] == 13
    assert s["pooled_estimate"] == pytest.approx(-0.714532, abs=1e-6)  # metafor REML
    assert s["tau2"] == pytest.approx(0.313243, abs=1e-5)
    assert small.used_tokens == TokenCounter().count(small.text) <= 900
    pages = compile_batches(bcg(), token_budget=900, route="agent")
    assert all(len(summary(p.text)) == 1 for p in pages)
    assert all(p.used_tokens <= 900 for p in pages)


def test_pooling_refuses_shared_cohorts_and_mixed_measures():
    state = bcg()
    shared = Ledger(
        claims=tuple(
            c.model_copy(update={"cohort_id": "same"}) if c.claim_id in ("bcg00", "bcg01") else c
            for c in state.claims
        )
    )
    (s,) = summary(compile_scientific(shared, token_budget=20000, route="agent").text)
    assert "pooled_estimate" not in s and "same" in s["not_pooled"]
    mixed = Ledger(
        claims=tuple(
            c.model_copy(update={"measure": "log OR"}) if c.claim_id == "bcg05" else c
            for c in state.claims
        )
    )
    (s,) = summary(compile_scientific(mixed, token_budget=20000, route="agent").text)
    assert "different measures" in s["not_pooled"]
    with pytest.raises(ValueError):
        study("x", estimate=0.1)


def test_from_ci_recovers_standard_errors():
    from ctxbio.stats import from_ci

    y, se = from_ci(1.09, 0.97, 1.23, ratio=True)
    assert y == pytest.approx(0.0862, abs=1e-4) and se == pytest.approx(0.0606, abs=1e-4)
    assert from_ci(2.0, 1.0, 3.0, ratio=False)[1] == pytest.approx(0.5102, abs=1e-4)


def test_snapshots_sharing_an_index_never_see_later_claims():
    base = Ledger(claims=(study("a"),))
    left = base.append(study("b"))
    right = base.append(study("c"))  # branches from the older snapshot
    assert [c.claim_id for c in right.claims] == ["a", "c"]
    assert left.append(study("c")).index().keys() == {"a", "b", "c"}
    with pytest.raises(ValueError):
        base.append(study("x", depends_on=("b",)))  # b exists only in a later snapshot
    with pytest.raises(ValueError):
        left.append(study("y"), study("a"))  # duplicate rejected, nothing changed
    assert left.append(study("y")).index().keys() == {"a", "b", "y"}
