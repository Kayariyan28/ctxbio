"""Model-drafted claims are verified against the abstract. The abstract here is synthetic."""

from types import SimpleNamespace

import pytest

from ctxbio import Ledger, compile_scientific
from ctxbio.extract import (
    DraftComparison,
    DraftSet,
    ExtractionRefused,
    draft_claims,
    ei_label,
    numbers_in,
    verify,
)

ABSTRACT = (
    "Methods: We randomly assigned 1,200 adults aged 50 to 79 years with condition Q to drug A "
    "(n=600) or placebo (n=600). Results: Death within 28 days occurred in 90 patients (15.0%) "
    "in the drug A group and 120 (20.0%) in the placebo group (rate ratio, 0.75; 95% confidence "
    "interval [CI], 0.59 to 0.96; P = 0.02). Length of stay did not differ significantly "
    "(mean difference −0·4 days; 95% CI −1·2 to 0·4). Conclusions: "
    "The trial was open-label."
)


def comparison(**kw):
    base = dict(
        intervention="drug A",
        comparator="placebo",
        outcome="28-day mortality",
        population="adults with condition Q",
        sample_size=1200,
        age_low=50,
        age_high=79,
        study_design="randomized controlled trial",
        follow_up="28 days",
        effect_measure="rate ratio",
        point_estimate=0.75,
        ci_low=0.59,
        ci_high=0.96,
        ci_level_percent=95,
        p_value_text="P = 0.02",
        significance="significant",
        outcome_change="decreased",
        inference="causal",
        limitations=["open-label"],
        evidence_quote="Death within 28 days occurred in 90 patients (15.0%) in the drug A group "
        "and 120 (20.0%) in the placebo group (rate ratio, 0.75; 95% confidence interval [CI], "
        "0.59 to 0.96; P = 0.02).",
    )
    return DraftComparison(**(base | kw))


def stay(**kw):
    return comparison(
        **(
            {
                "outcome": "length of stay",
                "effect_measure": "mean difference",
                "point_estimate": -0.4,
                "ci_low": -1.2,
                "ci_high": 0.4,
                "p_value_text": None,
                "significance": "not significant",
                "outcome_change": "no difference",
                "evidence_quote": "Length of stay did not differ significantly (mean difference "
                "-0.4 days; 95% CI -1.2 to 0.4).",
            }
            | kw
        )
    )


def test_numbers_are_read_as_printed():
    found = numbers_in(ABSTRACT)
    assert {1200.0, 0.75, 0.59, 0.96, 0.4, 1.2, 600.0} <= found


def test_clean_drafts_become_unreviewed_local_claims_with_computed_estimates():
    drafts = draft_claims(
        ABSTRACT, source_id="10.5555/trial-q", pubmed_id=123, comparisons=[comparison(), stay()]
    )
    assert all(d.accepted for d in drafts)
    death, los = (d.claim for d in drafts)
    assert death.evidence_status == "unreviewed" and death.routes == ("local",)
    assert death.result_direction == "negative" and death.inference == "causal"
    assert death.measure == "log rate ratio"
    assert death.estimate == pytest.approx(-0.287682, abs=1e-6)
    assert death.standard_error == pytest.approx(0.124189, abs=1e-6)
    assert death.population.age_range == (50, 79) and death.original == ABSTRACT
    assert los.result_direction == "null" and los.measure == "mean difference"
    # A drafted claim is never sent to an agent until a researcher authorizes it.
    state = Ledger(claims=(death, los))
    assert compile_scientific(state, token_budget=4000, route="agent").included == ()


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"point_estimate": 0.71}, "point_estimate=0.71 does not appear"),
        ({"sample_size": 1250}, "sample_size=1250 does not appear"),
        ({"evidence_quote": "Drug A clearly saved lives."}, "not verbatim"),
        (
            {"significance": "not significant", "outcome_change": "no difference"},
            "excludes the null",
        ),
        ({"outcome_change": "increased"}, "contradicts the point estimate"),
        ({"ci_low": 0.96, "ci_high": 0.59}, "not ordered"),
        ({"point_estimate": 1.2}, "outside its confidence interval"),
    ],
)
def test_fabricated_or_inconsistent_drafts_are_rejected(change, problem):
    problems = verify(comparison(**change), ABSTRACT)
    assert any(problem in p for p in problems)
    (draft,) = draft_claims(ABSTRACT, source_id="10.5555/q", comparisons=[comparison(**change)])
    assert not draft.accepted and draft.claim is None


def test_significant_claim_on_an_interval_that_includes_the_null():
    assert any(
        "includes the null" in p
        for p in verify(stay(significance="significant", outcome_change="decreased"), ABSTRACT)
    )


class FakeClient:
    def __init__(self, result, stop="end_turn"):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self.parse))
        self.result, self.stop = result, stop

    def parse(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(stop_reason=self.stop, parsed_output=self.result, stop_details=None)


def test_model_call_uses_structured_output_fallbacks_and_focus():
    client = FakeClient(DraftSet(comparisons=[comparison()]))
    (draft,) = draft_claims(
        ABSTRACT,
        source_id="10.5555/q",
        client=client,
        focus={"intervention": "drug A", "outcome": "mortality"},
    )
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5" and call["output_format"] is DraftSet
    assert call["fallbacks"] == "default" and "thinking" not in call
    assert "Focus on this comparison only" in call["messages"][0]["content"]
    assert draft.accepted and ei_label(comparison()) == "significantly decreased"
    with pytest.raises(ExtractionRefused):
        draft_claims(ABSTRACT, source_id="x", client=FakeClient(None, stop="refusal"))


def test_cli_extract_appends_only_verified_drafts(tmp_path, monkeypatch):
    import json as _json

    from typer.testing import CliRunner

    import ctxbio.sources as src
    from ctxbio import ResearchRun, load_ledger, save_checkpoint
    from ctxbio.cli import app

    monkeypatch.setattr(
        src,
        "fetch_abstracts",
        lambda pmids=(), **_: {
            "PMID:123": {
                "abstract": ABSTRACT,
                "doi": "10.5555/trial-q",
                "title": "",
                "pmid": "123",
                "pubTypes": "",
            }
        },
    )
    import ctxbio.drafters as dr

    class Canned:
        name = "test:canned"

        def draft(self, abstract, focus=None):
            return [comparison(), comparison(point_estimate=0.71)]

    monkeypatch.setattr(dr, "make_drafter", lambda *a, **k: Canned())
    base = tmp_path / "base.json"
    save_checkpoint(
        Ledger(claims=(), run=ResearchRun(protocol_version="p", code_version="c")), base
    )
    out = CliRunner().invoke(
        app,
        [
            "extract",
            "--pmid",
            "123",
            "--out",
            str(tmp_path / "d.json"),
            "--into",
            str(base),
            "--save",
            str(tmp_path / "new.json"),
        ],
    )
    assert out.exit_code == 0, out.output
    assert _json.loads(out.stdout) == {
        "backend": "test:canned",
        "papers": 1,
        "verified_drafts": 1,
        "appended_as_unreviewed": 1,
    }
    report = _json.loads((tmp_path / "d.json").read_text())["PMID:123"]
    assert [r["accepted"] for r in report] == [True, False]
    (claim,) = load_ledger(tmp_path / "new.json").claims
    assert claim.evidence_status == "unreviewed" and claim.source_id == "10.5555/trial-q"


def test_abstract_cleaning_keeps_less_than_signs_and_renderings_match():
    from ctxbio.extract import quote_found
    from ctxbio.sources import clean_abstract

    raw = "<h4>Results</h4>IL-6 fell (0.2 versus 1.4, p < 0.001), and IL-8 (p<0.05) &lt;i&gt; a>b"
    text = clean_abstract(raw)
    assert "p < 0.001), and IL-8 (p<0.05)" in text and "<h4>" not in text
    assert quote_found(
        "sleep latency (17 ± 5 vs 12.3±3 min, p=0.4)",
        "in sleep latency (17 +/- 5 vs 12.3 +/- 3 min, p = 0.4),",
    )
    assert quote_found("range of motion (active: 120°)", "range of motion (active: 120 degrees)")
    assert not quote_found(
        "range of motion (active: 121°)", "range of motion (active: 120 degrees)"
    )
    assert not quote_found("   ", "anything")
