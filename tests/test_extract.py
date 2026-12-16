from claimcite.extract import extract_references

LINE = (
    "- 来源：Jha P 等 (2013). 21st-century hazards of smoking and benefits of cessation "
    "in the United States. NEJM. <https://doi.org/10.1056/NEJMsa1211128>；"
    "Öberg M, Jaakkola MS (2011). Worldwide burden of disease from exposure to second-hand "
    "smoke: a retrospective analysis of data from 192 countries. Lancet：「603,000 deaths were "
    "attributable to second-hand smoke in 2004」，「61% of DALYs were in children」. "
    "<https://doi.org/10.1016/S0140-6736(10)61388-8>（二手烟那两个数字）；"
    "上海市卫生健康委员会 (2021). 选对药物. <https://wsjkw.sh.gov.cn/jtyx/20211119/x.html>"
)


def test_joined_offsets_keep_original_lines_including_masked_code_and_tables():
    from claimcite.extract import _build_blocks

    wrapped, table = _build_blocks(["", "  中文", "`code`", "  words", "| header |"])
    assert wrapped.text == "中文  words"
    assert [wrapped.line_at(i) for i in range(len(wrapped.text))] == [2, 2, 3, 4, 4, 4, 4, 4, 4]
    assert table.line_at(0) == table.line_at(len(table.text) - 1) == 5


def test_extracts_dois_with_stated_metadata():
    refs = extract_references(LINE)
    dois = [r for r in refs if r.kind == "doi"]
    assert [r.id for r in dois] == ["10.1056/nejmsa1211128", "10.1016/s0140-6736(10)61388-8"]

    first, second = dois
    assert first.year == 2013
    assert first.title == "21st-century hazards of smoking and benefits of cessation in the United States"
    assert first.quotes == []
    assert first.line == 1

    assert second.year == 2011
    assert second.title.startswith("Worldwide burden of disease")
    assert second.quotes == [
        "603,000 deaths were attributable to second-hand smoke in 2004",
        "61% of DALYs were in children",
    ]


def test_plain_web_links_are_kept_but_not_identifiers():
    refs = extract_references(LINE)
    assert refs[-1].kind == "url"
    assert refs[-1].year == 2021


def test_pmid_forms():
    text = "Aspirin did not help (PMID: 30221596). See also https://pubmed.ncbi.nlm.nih.gov/31055709/"
    refs = extract_references(text)
    assert [(r.kind, r.id) for r in refs] == [("pmid", "30221596"), ("pmid", "31055709")]


def test_bare_doi_and_trailing_punctuation():
    text = "Coffee and mortality, doi:10.1007/s10654-019-00524-3.\nSecond line 10.1039/d0fo00787k;"
    refs = extract_references(text)
    assert [(r.id, r.line) for r in refs] == [
        ("10.1007/s10654-019-00524-3", 1),
        ("10.1039/d0fo00787k", 2),
    ]


def test_english_quotes_are_extracted():
    text = 'Smith J (2020). A trial. BMJ: "the effect was null". https://doi.org/10.1136/bmj.x1'
    (ref,) = extract_references(text)
    assert ref.quotes == ["the effect was null"]


def test_doi_inside_a_publisher_link_leaves_out_the_page_name():
    """Frontiers links end in /full; "10.3389/fpsyg.2021.744551/full" was reported as a DOI that
    does not exist, an error for a real paper (found in a topic note on 2026-11-09)."""
    text = (
        "- https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2021.744551/full\n"
        "- https://www.frontiersin.org/articles/10.3389/fpsyg.2016.00176/abstract\n"
        "- https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0123456\n"
        "- https://www.tandfonline.com/doi/full/10.1080/15298860309032\n"
        "- https://onlinelibrary.wiley.com/doi/epdf/10.1002/jclp.21923\n"
        "- https://link.springer.com/content/pdf/10.1007/s12671-015-0389-4.pdf\n"
    )
    assert [r.id for r in extract_references(text)] == [
        "10.3389/fpsyg.2021.744551",
        "10.3389/fpsyg.2016.00176",
        "10.1371/journal.pone.0123456",
        "10.1080/15298860309032",
        "10.1002/jclp.21923",
        "10.1007/s12671-015-0389-4",
    ]


def test_a_doi_written_out_keeps_every_character():
    # Only a DOI found inside some other site's link is trimmed; what the author wrote as a DOI is not.
    assert extract_references("doi:10.1000/abc/full")[0].id == "10.1000/abc/full"


def test_fenced_and_inline_code_are_skipped():
    scheme = "https://"
    doc = (
        "Real citation: PMID: 30221596 and `doi:10.1001/jama.2022.99999` in inline code.\n\n"
        "```text\n"
        f"Error: doi:10.1001/jama.2022.99999 and {scheme}example.org/who-facts\n"
        "```\n\n"
        "~~~\n"
        "arXiv:9912.99999\n"
        "~~~\n"
    )
    refs = extract_references(doc)
    assert [(r.kind, r.id, r.line) for r in refs] == [("pmid", "30221596", 1)]


def test_bracket_and_emphasis_wrappers_are_trimmed_from_identifiers():
    scheme = "https://"
    doc = (
        "In brackets [doi:10.1007/s10654-019-00524-3], "
        "italic *doi:10.1039/d0fo00787k*, "
        f"bold **{scheme}doi.org/10.1016/S0140-6736(10)61388-8.**, "
        f"and link [{scheme}example.org/who-facts]."
    )
    refs = extract_references(doc)
    assert [(r.kind, r.id) for r in refs] == [
        ("doi", "10.1007/s10654-019-00524-3"),
        ("doi", "10.1039/d0fo00787k"),
        ("doi", "10.1016/s0140-6736(10)61388-8"),
        ("url", f"{scheme}example.org/who-facts"),
    ]


def test_quote_lines_keep_repetitions_and_wrapped_opening_lines():
    text = (
        'First "same words"[1].\n'
        'Second "same words" and “same words”[1].\n'
        'Third "quote starts\n'
        'elsewhere"[1].\n\n'
        "## References\n[1] PMID: 31055709"
    )
    (ref,) = extract_references(text)
    assert ref.line == 7
    assert ref.used_lines == [1, 2, 4]
    assert ref.quotes == ["same words", "quote starts elsewhere"]
    assert ref.quote_lines == {"same words": [1, 2, 2], "quote starts elsewhere": [3]}


def test_quote_lines_distinguish_identical_text_before_and_after_two_ids():
    first, second = extract_references(
        'Observation "same words"\nPMID: 31055709. PMID: 30221596 reports\n"same words".'
    )
    assert first.line == second.line == 2
    assert first.quote_lines == {"same words": [1]}
    assert second.quote_lines == {"same words": [3]}


def test_quote_lines_for_both_author_year_styles_are_in_document_order():
    (ref,) = extract_references(
        'Kim (2019) reported\n"same words".\n'
        'Later "same words" (Kim, 2019).\n\n'
        "## References\nKim Y (2019). Coffee and mortality. PMID: 31055709"
    )
    assert ref.quotes == ["same words"]
    assert ref.quote_lines == {"same words": [2, 3]}


def test_quote_lines_ignore_duplicate_links_to_one_occurrence():
    (ref,) = extract_references(
        'One "same words"[1] (Kim, 2019).\n\n'
        "## References\n[1] Kim Y (2019). Coffee and mortality. PMID: 31055709"
    )
    assert ref.quote_lines == {"same words": [1]}


def test_quote_lines_for_local_links_footnotes_and_dangling_markers():
    refs = extract_references(
        'Evidence "local words"\n[doc][1].\n'
        'Other "web words"[^n].\n'
        'Missing "unlinked words"\n[3].\n\n'
        "[1]: xerj://idx/id#b=0\n[^n]: https://example.org"
    )
    assert {r.label: r.quote_lines for r in refs} == {
        "1": {"local words": [1]},
        "^n": {"web words": [3]},
        "3": {"unlinked words": [4]},
    }


def test_quote_lines_for_unlinked_references_follow_list_markup():
    first, second = extract_references(
        '## References\n- **Kim Y (2019). A title.**\n  "same words".\n'
        '- Smith, John. "Title of the Paper." Journal, 2020.'
    )
    assert first.quote_lines == {"same words": [3]}
    assert second.quote_lines == {}


def test_quote_lines_respect_other_citations_in_the_same_sentence():
    for first, second in [("[1]", "PMID: 31055709"), ("PMID: 31055709", "[1]")]:
        refs = extract_references(
            f'First "same words" {first},\nothers "same words" {second}.\n\n## References\n[1] PMID: 33237064'
        )
        direct, numbered = refs
        assert direct.quote_lines == {"same words": [1 if first.startswith("PMID") else 2]}
        assert numbered.quote_lines == {"same words": [1 if first == "[1]" else 2]}


def test_quote_lines_for_adjacent_markers_and_author_year_in_same_sentence():
    refs = extract_references(
        'First "same words" (Kim, 2019),\nothers "same words"[1][2].\n\n'
        "## References\n[1] PMID: 33237064\n[2] PMID: 30221596\n"
        "Kim Y (2019). Coffee. PMID: 31055709"
    )
    assert [r.quote_lines for r in refs] == [
        {"same words": [2]},
        {"same words": [2]},
        {"same words": [1]},
    ]


def test_claimed_spans_answer_like_scanning_every_earlier_hit():
    import random

    from claimcite.extract import _Claimed

    rng = random.Random(7)
    for _ in range(300):
        hits = []
        for _ in range(rng.randint(0, 12)):
            start = rng.randint(0, 60)
            hits.append((start, start + rng.randint(1, 15), "x", ""))  # PMID hits may overlap
        claimed = _Claimed(hits)
        for start in range(80):
            for end in range(start + 1, start + 16):
                assert claimed.overlaps(start, end) == any(
                    s <= start < e or start <= s < end for s, e, *_ in hits
                )
            assert claimed.covers(start) == any(s <= start < e for s, e, *_ in hits)


def test_unbroken_link_list_is_not_rescanned_per_identifier():
    # Lines without blank lines join into one block; each new hit used to scan every earlier one.
    import time

    doc = "\n".join(
        f"Resource {i}: https://example.com/page/{i} doi:10.1234/x{i} PMID: {i + 1}" for i in range(6000)
    )
    t0 = time.perf_counter()
    refs = extract_references(doc)
    elapsed = time.perf_counter() - t0
    assert [r.kind for r in refs[:3]] == ["url", "doi", "pmid"]
    assert len(refs) == 18000 and refs[-1].line == 6000
    assert elapsed < 2.0  # about 0.1 s now; the per-hit scan took tens of seconds
