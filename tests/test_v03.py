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
        return {
            "resultList": {
                "result": [
                    {
                        "source": "MED",
                        "id": "32450107",
                        "doi": MEHRA["DOI"],
                        "pubType": "retracted publication; journal article",
                    }
                ]
            }
        }

    assert identifiers(state) == (["10.1016/s0140-6736(20)31180-6", "10.5555/other"], ["32450107"])
    updated, report = refresh(state, fetch=fake)
    assert all("mortality" not in u and "rate" not in u for u in seen)
    assert report.crossref_with_updates == 1 and report.europe_pmc_retracted == 1
    assert report.failures == ("crossref 10.5555/other: not found",)
    assert [t.claim_id for t in updated.review_queue()] == ["mehra"]
    assert [name for name, _ in updated.run.datasets] == [
        "crossref-updated-by",
        "europe-pmc-retracted-publication",
    ]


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
    assert json.loads(out.stdout) == {"dois": ["10.5555/a"], "pmids": []}


def test_crossref_works_without_updates_add_nothing():
    state = Ledger(claims=(mehra(),))
    works = [{"DOI": MEHRA["DOI"]}, {"DOI": MEHRA["DOI"], "updated-by": None}]
    assert state.import_crossref(works).notices == ()
    with pytest.raises(ValueError):
        state.import_crossref([{"DOI": MEHRA["DOI"], "updated-by": {"type": "retraction"}}])
