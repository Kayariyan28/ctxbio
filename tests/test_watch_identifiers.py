"""Synthetic identifiers reproducing ambiguities in a Retraction Watch export."""

from io import StringIO

import pytest

from ctxbio import Claim, Ledger, Population, ResearchRun

HEADER = (
    "Record ID,OriginalPaperDOI,OriginalPaperPubMedID,"
    "RetractionDOI,RetractionPubMedID,RetractionNature\n"
)


def paper(key, source):
    return Claim(
        claim_id=key,
        source_id=source,
        source_version=1,
        population=Population(sample_size=20),
        study_design="survey",
        outcome="score",
        uncertainty="unreported",
    )


@pytest.mark.parametrize("original", ["", "Unavailable", "10.1234/paper"])
@pytest.mark.parametrize("source", ["PMID:123", "https://pubmed.ncbi.nlm.nih.gov/123/"])
def test_explicit_pubmed_id_with_or_without_doi(source, original):
    ledger = Ledger(claims=(paper("target", source),))
    feed = HEADER + f"891,{original},123,10.1234/notice,987,Retraction\n"
    updated = ledger.import_watch(StringIO(feed))
    assert [task.claim_id for task in updated.review_queue()] == ["target"]
    assert updated == updated.import_watch(StringIO(feed))


def test_do_not_match_notice_ids_placeholders_or_unrelated_sources():
    sources = (
        "123",
        "PMID:0",
        "PMID:987",
        "10.1234/notice",
        "https://pubmed.ncbi.nlm.nih.gov.example.org/123/",
        "https://example.org/10.1234/paper",
        "https://doi.org.example.org/10.1234/paper",
        "PMID:1234",
    )
    ledger = Ledger(claims=tuple(paper(str(i), s) for i, s in enumerate(sources)))
    feed = (
        HEADER + "891,10.1234/paper,123,10.1234/notice,987,Retraction\n"
        "892,Unavailable,0,10.1234/notice,987,Correction\n"
    )
    assert ledger.import_watch(StringIO(feed)) == ledger


@pytest.mark.parametrize(
    ("source", "original"),
    [
        ("https://doi.org/10.1234/Paper?via=link#methods", "10.1234/paper"),
        ("10.1234/volume<page>issue", "10.1234/volume%3Cpage%3eissue"),
        ("https://doi.org/10.1234/volume%3Cpage%3Eissue", "10.1234/volume<page>issue"),
    ],
)
def test_resolver_urls_and_escaped_doi_suffixes(source, original):
    ledger = Ledger(claims=(paper("target", source),))
    updated = ledger.import_watch(StringIO(HEADER + f"891,{original},0,,,Correction\n"))
    assert [task.claim_id for task in updated.review_queue()] == ["target"]


def test_both_original_identifiers_trigger_review_after_checkpoint_restore():
    summary = Claim(
        claim_id="summary",
        source_id="local/summary",
        source_version=1,
        kind="conclusion",
        statement="Synthetic conclusion",
        depends_on=("doi", "pubmed", "control"),
    )
    ledger = Ledger(
        claims=(
            paper("doi", "doi:10.1234/paper"),
            paper("pubmed", "PMID:123"),
            paper("control", "PMID:999"),
            summary,
        ),
        run=ResearchRun(protocol_version="1", code_version="1"),
    )
    feed = HEADER + "891,10.1234/paper,123,10.1234/notice,987,Retraction\n"
    updated = ledger.import_watch(StringIO(feed))
    restored = Ledger.restore(updated.checkpoint())
    tasks = {task.claim_id: task for task in restored.review_queue()}
    assert set(tasks) == {"doi", "pubmed", "summary"}
    assert tasks["summary"].action == "reassess"
    assert tasks["summary"].unaffected_inputs == ("control",)
    assert restored.import_watch(StringIO(feed)) == updated


def test_distinct_record_ids_survive_a_shared_notice_doi_and_reimport():
    ledger = Ledger(claims=(paper("article", "10.1234/paper"),))
    feed = (
        HEADER + "891,10.1234/paper,0,10.1234/notice,0,Retraction\n"
        "892,10.1234/paper,0,10.1234/notice,0,Retraction\n"
    )
    updated = ledger.import_watch(StringIO(feed))
    assert updated.import_watch(StringIO(feed)) == updated
    triggers = updated.review_queue()[0].triggers
    assert len(triggers) == 2
    assert all(any(key in event.reference for event in triggers) for key in ("891", "892"))


def test_ambiguous_csv_header_is_rejected_instead_of_silently_missing_a_hold():
    feed = "OriginalPaperDOI,OriginalPaperDOI,RetractionNature\n10.1234/a,,Retraction\n"
    with pytest.raises(ValueError, match="duplicate"):
        Ledger(claims=(paper("a", "10.1234/a"),)).import_watch(StringIO(feed))


def test_no_fuzzy_doi_prefix_or_punctuation_matching():
    ledger = Ledger(claims=(paper("a", "10.1234/volume"), paper("b", "10.1234/volume+1")))
    feed = HEADER + "891,10.1234/volume#2,0,,,Correction\n892,10.1234/volume%2B1,0,,,Retraction\n"
    assert ledger.import_watch(StringIO(feed)) == ledger


def test_bom_and_pubmed_only_export():
    feed = "\ufeffOriginalPaperPubMedID,RetractionNature\n123,Correction\n"
    ledger = Ledger(claims=(paper("a", "pmid: 123"),))
    assert ledger.import_watch(StringIO(feed)).review_queue()[0].claim_id == "a"


def test_dual_identifier_without_double_counting_or_exporting_the_alias():
    from ctxbio import Notice, compile_scientific

    data = paper("key", "10.1234/paper").model_dump()
    target = Claim(**(data | {"pubmed_id": 123}))
    state = Ledger(claims=(target,), run=ResearchRun(protocol_version="1", code_version="1"))
    assert "pubmed_id" not in compile_scientific(state, token_budget=1000).text
    feed = HEADER + "891,10.1234/paper,123,,,Retraction\n892,,123,,,Correction\n"
    saved = Ledger.restore(state.import_watch(StringIO(feed)).checkpoint())
    assert len(saved.review_queue()[0].triggers) == 2
    assert not compile_scientific(saved, token_budget=1000).text
    assert state.update(
        Notice(source_id="PMID:123", change="concern", reference="external")
    ).review_queue()


def test_inconsistent_pubmed_alias_rejected():
    data = paper("key", "PMID:555").model_dump()
    with pytest.raises(ValueError):
        Claim(**(data | {"pubmed_id": 123}))


def test_same_feed_event_reaches_a_shared_conclusion_only_once():
    target = Claim(**(paper("a", "10.1234/paper").model_dump() | {"pubmed_id": 123}))
    other = paper("b", "PMID:123")
    summary = Claim(
        claim_id="s",
        source_id="summary",
        source_version=1,
        kind="conclusion",
        statement="Test",
        depends_on=("a", "b"),
    )
    state = Ledger(claims=(target, other, summary)).import_watch(
        StringIO(HEADER + "891,10.1234/paper,123,,,Retraction\n")
    )
    assert [len(t.triggers) for t in state.review_queue()] == [1, 1, 1]


def test_europe_pmc_refresh_tracks_explicit_retractions_only():
    first = paper("a", "10.1234/paper")
    second = paper("b", "PMID:123")
    state = Ledger(claims=(first, second))
    notice = {
        "source": "MED",
        "id": "123",
        "pubType": "Retraction of Publication",
        "doi": "10.1234/Paper",
    }
    assert state.import_europe_pmc([notice]) == state
    article = {**notice, "pubType": "journal article; Retracted Publication"}
    updated = state.import_europe_pmc([article])
    assert updated == updated.import_europe_pmc([article, notice])
    assert [t.claim_id for t in updated.review_queue()] == ["a", "b"]
    assert state.import_europe_pmc([dict(article, source="PMC")]) == state
    with pytest.raises(ValueError):
        state.import_europe_pmc([dict(article, id="0")])
    with pytest.raises(ValueError):
        state.import_europe_pmc([{"id": "123", "source": "MED"}])


def test_local_original_doi_does_not_bypass_scanning_or_break_matching():
    from ctxbio import Notice, compile_scientific

    doi = "10.1234/2020.66.8.4"
    data = paper("a", "PMID:123").model_dump()
    target = Claim(**(data | {"original_doi": doi}))
    state = Ledger(claims=(target,))
    result = compile_scientific(state, token_budget=2000)
    assert "PMID:123" in result.text and doi not in result.text
    assert state.update(
        Notice(source_id=doi, change="concern", reference="external")
    ).review_queue()
    assert state.import_watch(StringIO(HEADER + f"33,{doi},0,,,Correction\n")).review_queue()
    sensitive = target.model_copy(update={"statement": "someone@example.com"})
    assert not compile_scientific(Ledger(claims=(sensitive,)), token_budget=2000).text
    with pytest.raises(ValueError):
        Claim(**(data | {"original_doi": "paper"}))
