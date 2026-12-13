"""Regression cases from the HowToLiveBetter book and published papers."""

import json

import pytest

from claimcite.check import check_reference, quote_found
from claimcite.extract import extract_references
from claimcite.models import Record, Reference
from claimcite.sources import parse_crossref


def crossref(**message):
    return json.dumps({"message": {"DOI": "10.1/x", **message}})


def test_crossref_title_markup_is_removed():
    escaped = (
        'Number of Deaths due to Carbon Monoxide Poisoning&lt;sup&gt;&lt;xref ref-type="fn" rid="pn1"&gt;'
        "①&lt;/xref&gt;&lt;/sup&gt; by Month — China, 2018"
    )
    assert parse_crossref(crossref(title=[escaped])).title == (
        "Number of Deaths due to Carbon Monoxide Poisoning by Month — China, 2018"
    )
    assert parse_crossref(
        crossref(title=["Effect of Long-term Vitamin D\n   <sub>3</sub>\n Supplementation"])
    ).title == ("Effect of Long-term Vitamin D3 Supplementation")
    assert parse_crossref(crossref(title=["<i>Do</i>\n   Men Overperceive"])).title == "Do Men Overperceive"


def test_journal_and_pages_are_not_a_title():
    text = "Dargie E 等 (2015). Journal of Sex & Marital Therapy, 41(2), 181-202. <https://doi.org/10.1080/0092623X.2013.864367>"
    (ref,) = extract_references(text)
    assert ref.title is None


# PubMed titles recorded for references in PMC10287562, PMC10870815 and PMC11098530.
@pytest.mark.parametrize(
    ("pmid", "year", "title"),
    [
        (
            "1202204",
            1975,
            (
                '"Mini-mental state". A practical method for grading the cognitive state of patients '
                "for the clinician."
            ),
        ),
        (
            "12093424",
            2002,
            "Depression as a predictor for coronary heart disease. a review and meta-analysis.",
        ),
        (
            "21195583",
            2011,
            "GRADE guidelines: 1. Introduction-GRADE evidence profiles and summary of findings tables.",
        ),
        (
            "29432858",
            2018,
            (
                "GRADE guidelines: 18. How ROBINS-I and other tools to assess risk of bias in nonrandomized "
                "studies should be used to rate the certainty of a body of evidence."
            ),
        ),
    ],
)
def test_registry_confirms_a_title_with_an_internal_period(pmid, year, title):
    class Registry:
        def pmid(self, ident):
            assert ident == pmid
            return Record(source="pubmed", pmid=pmid, title=title, year=year)

    written = title.rstrip(".").replace('"Mini-mental state"', "“Mini-mental state”")
    doc = f"See [1].\n\n## References\n[1] Author et al. ({year}). {written}. PMID: {pmid}"
    (ref,) = extract_references(doc)
    before = ref.title
    finding = check_reference(ref, Registry())
    assert finding.status == "ok" and finding.title_match == "match"
    assert finding.ref.title == written
    assert finding.ref.used_lines == [1] and finding.ref.line == 4
    assert ref.title == before


@pytest.mark.parametrize(
    ("registered", "written", "retracted", "expected_status"),
    [
        (
            "Deep Learning. A Systematic Review of Clinical Trials",
            "Deep learning. A systematic review of clinical trials",
            False,
            "ok",
        ),
        (
            "Parkinson's Disease. A Clinical Review of Outcomes",
            "Parkinson’s Disease. A Clinical Review of Outcomes",
            False,
            "ok",
        ),
        (
            "RETRACTED: Deep Learning. A Systematic Review of Clinical Trials",
            "Deep learning. A systematic review of clinical trials",
            True,
            "error",
        ),
    ],
)
def test_internal_period_title_tolerates_sentence_case_apostrophes_and_retracted_prefix(
    registered, written, retracted, expected_status
):
    class Registry:
        def doi(self, ident):
            return Record(source="crossref", doi=ident, title=registered, year=2022, retracted=retracted)

    (ref,) = extract_references(f"Smith, J. (2022). {written}. Journal of AI. doi:10.1234/x")
    finding = check_reference(ref, Registry())
    assert finding.title_match == "match"
    assert finding.status == expected_status
    assert finding.ref.title == written


@pytest.mark.parametrize(
    "tail",
    [
        "",
        "Wrong subtitle.",
        "Wrong subtitle. GRADE guidelines: 1. Introduction-GRADE evidence profiles and summary of findings tables.",
        "Introduction-GRADE evidence profiles and summary of findings tablesXYZ.",
    ],
)
def test_title_prefix_or_later_mention_does_not_confirm_a_title(tail):
    title = "GRADE guidelines: 1. Introduction-GRADE evidence profiles and summary of findings tables."

    class Registry:
        def pmid(self, ident):
            assert ident == "21195583"
            return Record(source="pubmed", pmid=ident, title=title)

    (ref,) = extract_references(f"Guyatt (2011). GRADE guidelines: 1. {tail} PMID: 21195583")
    finding = check_reference(ref, Registry())
    assert finding.title_match == "mismatch" and finding.status == "error"


def test_any_publication_year_counts():
    # Online first in 2024, in a 2026 issue: authors usually cite the issue year.
    record = parse_crossref(
        crossref(
            title=["Return-to-Work After Attempted Digit Replantation"],
            issued={"date-parts": [[2024, 10]]},
            **{
                "published-print": {"date-parts": [[2026, 1]]},
                "published-online": {"date-parts": [[2024, 10, 3]]},
            },
        )
    )

    class OneRecord:
        def doi(self, _):
            return record

    ref = Reference("doi", "10.1/x", 1, year=2026, title="Return-to-Work After Attempted Digit Replantation")
    f = check_reference(ref, OneRecord())
    assert f.year_match is True
    assert f.status == "ok"

    ref.year = 2021
    assert check_reference(ref, OneRecord()).year_match is False


def test_multiplication_sign_matches_x():
    assert quote_found("8 x 8", "the so-called 8 × 8 rule") is True


def test_pubmed_record_years_include_epub_date():
    r = Record(source="pubmed", year=2026, years=[2026, 2024])
    assert 2024 in r.years


# Quotes the 34-chapter guide copied correctly, but that a literal comparison missed.
# Each page snippet is from the live page as extracted by web.py.
@pytest.mark.parametrize(
    ("quote", "page"),
    [
        # straight vs curly quotation marks (cdc.gov)
        (
            'CO symptoms are often described as "flu-like."',
            "CO symptoms are often described as “flu-like.” If you",
        ),
        # spaces around inline tags (nhs.uk)
        ("painkillers (NSAIDs), such as ibuprofen", "painkillers ( NSAIDs ), such as ibuprofen"),
        # spaces between Chinese and digits (cqcdc.org)
        ("已经增加至26个区县29家门诊", "已经增加至 26 个区县 29 家门诊"),
        # Chinese quotation marks with spaces (chinacdc.cn)
        ('降温应遵循"先降温,后转运" 的原则', "降温应遵循 “ 先降温,后转运 ” 的原则"),
        # a bullet list quoted as one sentence (nhs.uk)
        (
            "such as: intense eye pain, a red eye, tenderness",
            "such as: intense eye pain a red eye tenderness",
        ),
    ],
)
def test_quote_matching_ignores_punctuation_and_spacing(quote, page):
    assert quote_found(quote, page) is True


def test_quote_matching_still_rejects_different_words():
    page = "There is little you can do to substantially reduce your risk if you are outside"
    assert quote_found("There is no safe place outside when thunderstorms are in the area", page) is False
