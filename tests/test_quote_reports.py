"""The source verdict and the coverage of individual quotations are independent."""

import json

from conftest import FIXTURES, FakeHttp
from test_web import GOOD_QUOTE, PDF_BODY, WebHttp, doc

from claimcite.bundle import build_bundle
from claimcite.check import check_documents, check_text, quote_found
from claimcite.extract import extract_references
from claimcite.mcp import MCPServer
from claimcite.report import to_agent, to_github, to_json, to_markdown
from claimcite.sarif import to_sarif
from claimcite.sources import Lookup, parse_pubmed
from claimcite.workspace import format_documents_report

GOOD = "intakes of 3.5 cups/day for all-cause mortality"
BAD = "intakes of 35 cups/day for all-cause mortality"
BODY = f'First "{GOOD}"[1].\n\nAgain "{GOOD}"[1].\n\nLast "{BAD}"[1].\n\n## References\n[1] PMID: 31055709\n'


def coffee():
    return Lookup(http=FakeHttp({"efetch.fcgi?db=pubmed&id=31055709&": "pubmed_efetch.xml"}), workers=1)


def test_negation_context_is_visible_without_claiming_a_misquotation():
    doc = (
        'A "additional intakes were … associated with further lower mortality"[1].\n\n'
        'B "associated with further lower mortality"[1].\n\n'
        'C "additional intakes were not associated with further lower mortality"[1].\n\n'
        'D "additional intakes were associated with further lower mortality"[1].\n\n'
        'E "additional intakes were not … further lower mortality"[1].\n\n'
        "## References\n[1] PMID: 31055709"
    )
    result = check_documents({"review.md": doc}, coffee())
    findings = result["review.md"]
    (f,) = findings
    assert [(q.line, q.found, q.advisory) for q in f.quote_checks] == [
        (1, True, "negation_context"),
        (3, True, "negation_context"),
        (5, True, None),
        (7, False, None),
        (9, True, None),
    ]
    assert f.quote_checks[0].excerpt == "additional intakes were…"
    assert f.quote_checks[3].excerpt is None
    assert to_markdown(findings, "zh").count("否定词") == 2
    assert to_markdown(findings, "en").count("negation") == 2
    assert json.loads(to_json(findings))["findings"][0]["quote_checks"][0]["advisory"] == "negation_context"
    payload = json.loads(to_agent(result))
    assert [(q["line"], q["code"]) for q in payload["quote_advisories"]] == [
        (1, "negation_context"),
        (3, "negation_context"),
    ]
    assert [issue["line"] for issue in payload["issues"]] == [7]
    assert payload["coverage"]["quotes"]["checked"] == 5
    assert len(json.loads(to_sarif(result))["runs"][0]["results"]) == 1


def test_short_terms_stay_visible_without_changing_a_miss_to_a_match():
    text = (
        'A "runner’s high"[1].\n\nB "study limitations"[1].\n\n'
        'C "a longer false quotation"[1].\n\nD "35"[1].\n\n## References\n[1] PMID: 31055709'
    )
    findings = check_text(text, coffee())
    (f,) = findings
    assert f.status == "warning"
    assert len(f.quote_checks) == 4
    assert all(q.found is False and q.advisory is None for q in f.quote_checks)
    for lang, hint in [("zh", "术语"), ("en", "a term")]:
        notes = [s for s in to_markdown(findings, lang).splitlines() if hint in s]
        assert len(notes) == 2
        assert "runner’s high" in notes[0] and "study limitations" in notes[1]


def test_a_partial_word_in_fulltext_is_not_evidence():
    http = FakeHttp(
        {
            "efetch.fcgi?db=pubmed&id=40132810&": "pubmed_oa_40132810.xml",
            "efetch.fcgi?db=pmc&id=11938218&": "pmc_fulltext_PMC11938218.xml",
        }
    )
    text = 'A "treated TB dying as a result"[1].\n\nB "untreated TB dying as a result"[1].\n\n'
    (finding,) = check_text(text + "## References\n[1] PMID: 40132810", Lookup(http))
    assert finding.status == "warning"
    assert [(q.line, q.found, q.source, q.excerpt) for q in finding.quote_checks] == [
        (1, False, "fulltext", None),
        (3, True, "fulltext", "untreated TB dying as a result"),
    ]


def test_number_only_is_a_per_occurrence_advisory_without_changing_the_verdict():
    text = (
        'Value "3.5"[1].\n\nAgain "3.5"[1].\n\nRate "９５％"[1].\n\n'
        'Total "3,852,651"[1].\n\nWith context "3.5 cups/day"[1].\n\n## References\n[1] PMID: 31055709'
    )
    results = check_documents({"a.md": text}, coffee())
    findings = results["a.md"]
    payload = json.loads(to_json(findings))
    assert payload["summary"] == {"ok": 1, "warning": 0, "error": 0, "unchecked": 0}
    assert payload["coverage"]["quotes"] == {"total": 5, "checked": 5, "percent": 100.0}
    (item,) = payload["findings"]
    assert item["codes"] == []
    checks = item["quote_checks"]
    assert [q["line"] for q in checks if q.get("advisory") == "number_only"] == [1, 3, 5, 7]
    assert all(q["found"] and q["reason"] is None and q["source"] == "abstract" for q in checks)
    assert checks[0]["excerpt"] == "3.5"
    for lang, hint in [("en", "Only the number was compared"), ("zh", "只比对了数值")]:
        md = to_markdown(findings, lang)
        assert md.count(hint) == 4
        assert all(hint not in line for line in md.splitlines() if "cups/day" in line)
    agent = json.loads(to_agent(results))
    assert agent["issues"] == agent["unchecked_quotes"] == []
    notes = agent["quote_advisories"]
    assert [(n["line"], n["reference_line"]) for n in notes] == [(1, 12), (3, 12), (5, 12), (7, 12)]
    assert all(n["code"] == "number_only" and n["source"] == "abstract" for n in notes)
    assert to_github(results) == ""
    assert json.loads(to_sarif(results))["runs"][0]["results"] == []


def test_number_only_fulltext_hit_stays_distinct_from_a_miss_or_unchecked_quote():
    http = FakeHttp(
        {
            "efetch.fcgi?db=pubmed&id=38555664&": "pubmed_oa_38555664.xml",
            "efetch.fcgi?db=pmc&id=11098530&": "pmc_fulltext_PMC11098530.xml",
        }
    )
    text = 'Year "2015" and "99999" PMID: 38555664\n\nValue "2015" https://example.org/a'
    paper, web = check_text(text, Lookup(http), web=False)
    hit, miss = paper.quote_checks
    (skipped,) = web.quote_checks
    assert hit.found is True and hit.source == "fulltext" and hit.advisory == "number_only"
    assert miss.found is False and miss.advisory is None
    assert skipped.found is None and skipped.advisory is None
    assert to_markdown([paper, web], "zh").count("只比对了数值") == 1
    assert len(http.calls) == 2


def test_each_occurrence_has_its_own_line_with_one_registry_lookup():
    lookup = coffee()
    results = check_documents({"paper.md": BODY}, lookup)
    assert len(lookup.http.calls) == 1
    data = json.loads(to_json(results["paper.md"]))
    (item,) = data["findings"]
    assert item["line"] == 8
    assert item["used_lines"] == [1, 3, 5]
    checks = item["quote_checks"]
    assert [(q["line"], q["found"]) for q in checks] == [(1, True), (3, True), (5, False)]
    assert checks[0]["source"] == "abstract"
    assert checks[0]["excerpt"] == GOOD
    assert checks[2]["excerpt"] is None
    assert data["coverage"]["quotes"] == {"total": 3, "checked": 3, "percent": 100.0}
    assert data["coverage"]["sources"]["total"] == 1
    assert build_bundle({"paper.md": BODY}, results)["coverage"] == data["coverage"]
    for lang, label in [("en", "line 5"), ("zh", "第 5 行")]:
        md = to_markdown(results["paper.md"], lang)
        assert any(label in line and BAD in line for line in md.splitlines())
        header = next(line for line in md.splitlines() if line.startswith("- **"))
        assert label in header and ("第 8 行" if lang == "zh" else "line 8") in header
    (issue,) = json.loads(to_agent(results))["issues"]
    assert (issue["line"], issue["reference_line"]) == (5, 8)
    assert issue["fix"]["missing_quotes"] == [BAD]
    assert "line=5," in to_github(results)
    (warning,) = json.loads(to_sarif(results))["runs"][0]["results"]
    assert warning["ruleId"] == "CC104"
    assert warning["locations"][0]["physicalLocation"]["region"]["startLine"] == 5


def test_distinct_bad_quotes_and_metadata_have_separate_diagnostics():
    text = BODY.replace(GOOD, BAD).replace("[1] PMID:", "[1] Kim (2025). PMID:")
    results = check_documents({"p.md": text}, coffee())
    issues = json.loads(to_agent(results))["issues"]
    assert {i["line"] for i in issues if "quote_not_found" in i["codes"]} == {1, 3, 5}
    assert [i["line"] for i in issues if "year_mismatch" in i["codes"]] == [8]
    assert len(to_github(results).splitlines()) == 4


def test_incremental_mode_excludes_other_uses_of_the_same_reference():
    result = check_documents({"a": BODY}, coffee(), changed_lines={"a": {3}})
    (f,) = result["a"]
    assert f.status == "ok"
    assert [(q.line, q.text) for q in f.quote_checks] == [(3, GOOD)]
    changed_ref = check_documents({"a": BODY}, coffee(), changed_lines={"a": {8}})
    assert len(changed_ref["a"][0].quote_checks) == 3


def test_title_is_not_an_abstract():
    title = "Coffee consumption and all-cause and cause-specific mortality"
    data = json.loads(to_json(check_text(f'Paper "{title}". PMID: 31055709', coffee())))
    (item,) = data["findings"]
    assert item["quote_checks"][0]["source"] == "title"
    assert item["quotes"][0]["found_in_abstract"] is False


def test_unavailable_quotes_are_visible_in_agent_and_mcp_when_paper_is_ok():
    server = MCPServer(lookup_factory=lambda no_cache=False: coffee())
    args = {"text": "原文称「这是中文转述，无法逐字核对」。PMID: 31055709", "format": "agent"}
    res = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "check_citations", "arguments": args},
        }
    )
    report = json.loads(res["result"]["content"][0]["text"])
    assert report["summary"]["ok"] == 1
    assert report["coverage"]["sources"]["checked"] == 1
    assert report["coverage"]["quotes"] == {"total": 1, "checked": 0, "percent": 0.0}
    assert report["unchecked_quotes"][0]["reason"] == "language_mismatch"


def test_aggregate_coverage_and_skips_including_empty_denominators():
    results = check_documents({"a": BODY, "b": doc(), "c": "No references."}, coffee(), web=False)
    data = json.loads(format_documents_report(results, fmt="json", several=True))
    assert data["coverage"]["sources"] == {"total": 2, "checked": 1, "percent": 50.0}
    assert data["coverage"]["quotes"] == {"total": 4, "checked": 3, "percent": 75.0}
    assert data["files"][1]["findings"][0]["quote_checks"][0]["reason"] == "web_skipped"
    assert data["files"][2]["coverage"]["sources"]["percent"] is None
    empty = json.loads(format_documents_report({}, fmt="json"))
    assert empty["coverage"]["quotes"]["percent"] is None
    assert "0/1" in to_markdown(results["b"], "zh")
    assert "—" in to_markdown([], "en")


def test_binary_page_is_reachable_but_not_quote_checked():
    (f,) = check_text(doc(), Lookup(http=WebHttp(page=PDF_BODY)))
    data = json.loads(to_json([f]))
    assert data["coverage"]["sources"]["percent"] == 100
    assert data["coverage"]["quotes"]["percent"] == 0
    assert f.quote_checks[0].reason == "binary"


def test_web_quote_has_real_evidence():
    (f,) = check_text(doc(), Lookup(http=WebHttp()))
    assert f.quote_checks[0].source == "web"
    assert f.quote_checks[0].excerpt == GOOD_QUOTE


def test_dangling_marker_and_skipped_uncited_source_do_not_inflate_coverage():
    result = check_text("Orphan [3].\n\n## References\n[1] https://example.org/a\n", coffee(), web=False)
    data = json.loads(to_json(result))
    assert data["summary"]["error"] == 2
    assert data["coverage"]["sources"] == {"total": 1, "checked": 0, "percent": 0.0}


def test_mixed_fulltext_abstract_and_cross_language_share_one_fetch():
    http = FakeHttp(
        {
            "efetch.fcgi?db=pubmed&id=38555664&": "pubmed_oa_38555664.xml",
            "efetch.fcgi?db=pmc&id=11098530&": "pmc_fulltext_PMC11098530.xml",
        }
    )
    abstract = parse_pubmed((FIXTURES / "pubmed_oa_38555664.xml").read_text())["38555664"].abstract
    quote = "Observational epidemiologic studies provide critical data for the evaluation of the potential effects"
    assert abstract.startswith(quote)
    assert abstract[:95].endswith("potential e")
    assert quote_found(abstract[:95], abstract) is False
    body = "The Risk Of Bias In Non-randomized Studies - of Interventions (ROBINS-I) tool"
    text = f'First "{quote}"[1].\n\nThen "{body}"[1].\n\n再看「原文为英文无法核对」[1]。\n\n## References\n[1] PMID: 38555664'
    (finding,) = check_text(text, Lookup(http=http))
    data = json.loads(to_json([finding]))
    (item,) = data["findings"]
    assert [q["found_in_abstract"] for q in item["quotes"]] == [True, False, None]
    assert [q["source"] for q in item["quote_checks"]] == ["abstract", "fulltext", None]
    assert data["coverage"]["quotes"] == {"total": 3, "checked": 2, "percent": 66.7}
    assert len(http.calls) == 2


def test_diff_in_wrapped_quote_keeps_exact_quote_and_unquoted_edits_skip_old_miss():
    text = (
        'Earlier "another incorrect quotation"[1].\n\nSecond "intakes of\n'
        '35 cups/day\nfor all-cause mortality"\n[1].\n\nSee [1].\n\n## References\n[1] PMID: 31055709'
    )
    for line in [3, 4, 5, 6]:
        (f,) = check_documents({"p": text}, coffee(), changed_lines={"p": {line}})["p"]
        assert [(q.line, q.text) for q in f.quote_checks] == [(3, BAD)]
        assert f.status == "warning"
    (f,) = check_documents({"p": text}, coffee(), changed_lines={"p": {8}})["p"]
    assert f.quote_checks == []
    assert f.status == "ok"


def test_dangling_quoted_text_cannot_be_counted_as_verified():
    text = f'First "{GOOD}"[1].\n\nNext "{BAD}"[2].\n\nMiddle "second"[2].\n\nAgain "{BAD}"[2].\n\n## References\n[1] PMID: 31055709'
    findings = check_text(text, coffee())
    marker = next(f for f in findings if f.ref.kind == "marker")
    assert [q.line for q in marker.quote_checks] == [3, 5, 7]
    data = json.loads(to_agent({"p": findings}))
    assert data["coverage"]["quotes"] == {"checked": 1, "total": 4, "percent": 25.0}
    assert [q["line"] for q in data["unchecked_quotes"]] == [3, 5, 7]
    assert data["unchecked_quotes"][0]["reason"] == "dangling_citation"


def test_quote_with_own_marker_is_not_reused_by_later_pmid():
    text = f'First "{GOOD}" [1], see also PMID: 33237064.\n\n## References\n[1] PMID: 31055709'
    direct, reference = extract_references(text)
    assert direct.quotes == []
    assert reference.quotes == [GOOD]


def test_disabled_web_and_failed_lookups_explain_unchecked_sources():
    def offline(url):
        raise OSError("offline")

    result = check_text("No requests https://example.org/a\n\nSee PMID: 31055709", Lookup(offline), web=False)
    report = json.loads(to_json(result))
    assert report["coverage"]["sources"] == {"checked": 0, "total": 2, "percent": 0.0}
    assert [item["codes"] for item in report["findings"]] == [["web_skipped"], ["lookup_failed"]]


def test_quotation_without_comparable_characters_has_its_own_reason():
    (item,) = check_text("Nothing quoted 「……」 PMID: 31055709", coffee())
    assert item.quote_checks[0].reason == "empty_quote"
    assert "没有摘要" not in to_markdown([item], "zh")
    assert "no letters or numbers" in to_markdown([item], "en")


def test_quoted_reference_with_bad_metadata_stays_warning_at_body_line():
    text = BODY.replace("[1] PMID:", "[1] Kim (2019). Quantum computing and recommender systems. PMID:")
    results = check_documents({"p": text}, coffee())
    (bad_source, bad_quote) = json.loads(to_agent(results))["issues"]
    assert (bad_source["line"], bad_source["status"]) == (8, "error")
    assert (bad_quote["line"], bad_quote["status"]) == (5, "warning")
