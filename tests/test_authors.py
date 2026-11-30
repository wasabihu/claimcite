"""Tests for conservative author cross-checking across PubMed, Crossref, arXiv, and OpenAlex.

Guards against:
- Fabricated or swapped authors attached to real DOIs / PMIDs / arXiv IDs passing as ``ok``.
- False alarms on diacritics (Hölzel/Holzel), compound surnames (Van Zandvoort), hyphenated
  names (McMillan-Major), collective authors (The Editors of The Lancet), CJK author names,
  title-before-year patterns ("Attention Is All You Need (2017, arXiv:...)"), and missing
  OpenAlex authorship metadata.
- Unbounded memory/CPU when a consortium paper lists hundreds of authors.
"""

from __future__ import annotations

import json
from pathlib import Path

from conftest import FakeHttp

from claimcite.check import check_text
from claimcite.extract import extract_references
from claimcite.report import to_json, to_markdown
from claimcite.sources import (
    MAX_RECORD_AUTHORS,
    Lookup,
    _cap_authors,
    parse_arxiv,
    parse_crossref,
    parse_pubmed,
)
from claimcite.text import compare_authors


def test_compare_authors_handles_diacritics_compound_hyphen_collective_and_cjk():
    assert compare_authors(["Holzel"], ["Hölzel", "Carmody"]) == "match"
    assert compare_authors(["Van Zandvoort"], ["Dodd", "Van Zandvoort", "Checchi"]) == "match"
    assert compare_authors(["Zandvoort"], ["Van Zandvoort"]) == "match"
    assert compare_authors(["McMillan-Major"], ["Bender", "Gebru", "McMillan-Major"]) == "match"
    assert compare_authors(["Vaswani"], ["Ashish Vaswani", "Noam Shazeer"]) == "match"
    assert compare_authors(["Lancet Editors"], ["The Editors of The Lancet"]) == "match"
    assert compare_authors(["张三"], ["Kim", "Je", "Giovannucci"]) == "not_comparable"
    assert compare_authors(["Kim"], []) == "unknown"
    assert compare_authors([], ["Kim"]) == "not_stated"
    assert compare_authors(["Smith", "Jones"], ["Kim", "Je", "Giovannucci"]) == "mismatch"


def test_cap_authors_bounds_consortium_lists_and_keeps_last_author():
    raw = [f"Author{i}" for i in range(500)]
    capped = _cap_authors(raw)
    assert len(capped) == MAX_RECORD_AUTHORS + 1
    assert capped[0] == "Author0"
    assert capped[-1] == "Author499"


def test_parsers_extract_authors_from_recorded_fixtures():
    fixtures_dir = Path(__file__).resolve().parent / "fixtures"
    pubmed = parse_pubmed((fixtures_dir / "pubmed_efetch.xml").read_text(encoding="utf-8"))
    assert pubmed["31055709"].authors == ["Kim", "Je", "Giovannucci"]

    cr = parse_crossref((fixtures_dir / "crossref_work.json").read_text(encoding="utf-8"))
    assert cr.authors == ["Kim", "Je", "Giovannucci"]

    ax = parse_arxiv((fixtures_dir / "arxiv_1706_03762.xml").read_text(encoding="utf-8"))
    assert ax["1706.03762"].authors[:3] == ["Ashish Vaswani", "Noam Shazeer", "Niki Parmar"]


def test_swapped_author_on_real_doi_triggers_warning_and_bilingual_report(fake_http):
    text = (
        "Smith J, Brown K (2019). Coffee consumption and all-cause and cause-specific mortality: "
        "a meta-analysis by potential modifiers. Eur J Epidemiol. doi:10.1007/s10654-019-00524-3"
    )
    (finding,) = check_text(text, Lookup(http=fake_http, workers=1))
    assert finding.status == "warning"
    assert finding.title_match == "match"
    assert finding.year_match is True
    assert finding.author_match == "mismatch"
    assert finding.ref.authors == ["Smith", "Brown"]
    assert finding.record is not None and finding.record.authors == ["Kim", "Je", "Giovannucci"]

    md_en = to_markdown([finding], "en")
    assert "Author does not match" in md_en
    assert "Smith, Brown" in md_en and "Kim, Je, Giovannucci" in md_en

    md_zh = to_markdown([finding], "zh")
    assert "作者与该编号登记不符" in md_zh

    data = json.loads(to_json([finding]))["findings"][0]
    assert data["author_match"] == "mismatch"
    assert data["stated"]["authors"] == ["Smith", "Brown"]
    assert data["registry"]["authors"] == ["Kim", "Je", "Giovannucci"]


def test_matching_author_and_title_before_year_never_false_alarm(fake_http):
    # Real author matches -> ok
    ok_text = (
        "Kim Y, Je Y, Giovannucci E (2019). Coffee consumption and all-cause and cause-specific "
        "mortality: a meta-analysis by potential modifiers. doi:10.1007/s10654-019-00524-3"
    )
    (f1,) = check_text(ok_text, Lookup(http=fake_http, workers=1))
    assert f1.status == "ok" and f1.author_match == "match"

    # Prose / title directly before "(2017, arXiv:...)" must not capture title words as authors
    refs = extract_references("See Attention Is All You Need (2017, arXiv:1706.03762).")
    assert refs[0].authors == []
    ax_http = FakeHttp({"id_list=1706.03762&max_results=1": "arxiv_1706_03762.xml"})
    (f2,) = check_text("See Attention Is All You Need (2017, arXiv:1706.03762).", Lookup(http=ax_http, workers=1))
    assert f2.status == "ok" and f2.author_match == "not_stated"
