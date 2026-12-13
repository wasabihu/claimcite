"""Number boundaries, short quoted values and the evidence visible to the reader."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import FIXTURES, FakeHttp

from claimcite.check import check_text
from claimcite.extract import extract_references
from claimcite.report import coverage
from claimcite.sources import Lookup, parse_pubmed
from claimcite.text import match_quote, quote_excerpt, quote_found
from claimcite.xerj import verify_xerj_span

NUMBERS = [
    ("19114 persons", "19,114 persons", True),
    ("3,852,651 subjects", "3 852 651 subjects", True),
    ("1,000–2,500 cases", "1000–2500 cases", True),
    ("114 persons", "19,114 persons", False),
    ("600 deaths", "49 600 deaths", False),
    ("19", "19,114 persons", False),
    ("19/114 persons", "19,114 persons", False),
    ("19:114 persons", "19,114 persons", False),
    ("19114", "19, 114", False),
    ("19202", "19 2024", False),
    ("0125", "0,125", False),
    ("19.114", "19,114", False),
    ("5 cups·day", "5 cups/day", False),
    ("5 cups / day", "5 cups/day", True),
    ("100 Mg per day", "100 mg per day", False),
    ("100mg", "100 mg", True),
    ("P ≪ 0.05", "P = 0.05", False),
    ("RR ≫ 0.85", "RR = 0.85", False),
    ("507", "Patients (n = 507)", True),
    ("100 m", "100 mg per day", False),
    ("3:1", "randomized 3 : 1", True),
    ("3:1", "3, 1", False),
    ("P ≃ 0.03", "P = 0.03", False),
    ("47−", "(47+)", False),
    ("47", "(47+)", False),
    ("47+", "(47+)", True),
    ("HER2+", "HER2−", False),
    ("0.82-0.89", "0.82 – 0.89", True),
    ("-0.89", "95% CI 0.82–0.89", False),
    ("0.89", "95% CI 0.82–0.89", True),
    ("-65 years", "adults aged 18–65 years", False),
    ("65 years", "adults aged 18–65 years", True),
    ("0.89%", "range 0.82–0.89%", True),
    ("-19", "COVID-19 pandemic", False),
    ("COVID-19", "COVID-19 pandemic", True),
    ("0.82-0.89", "0.82, 0.89", False),
    ("-1.20", "95% CI -1.85–-1.20", True),
    ("treated TB dying", "untreated TB dying", False),
    ("controlled confounding", "uncontrolled confounding", False),
    ("not able", "notable", False),
    ("notable", "not able", False),
    ("blinded review", "unblinded review", False),
    ("treated…result", "untreated TB dying as a result", False),
    ("effective", "ineffective, then effective", True),
    ("treated", "treatedness and untreated", False),
    ("effective", "effectively", False),
    ("self efficacy", "self-efficacy", True),
    ("中文术语", "这段中文 术语保留", True),
    ("有效", "可能有效。", True),
    ("///", "No comparable text here", None),
]


@pytest.mark.parametrize(("quote", "source", "expected"), NUMBERS)
def test_numeric_formats(quote, source, expected):
    assert quote_found(quote, source) is expected


def test_short_ratio_and_signed_group_are_checked():
    (ref,) = extract_references('Values "3:1" and "47+" PMID: 31055709')
    assert ref.quotes == ["3:1", "47+"]


NEGATIONS = [
    ("study…effective", "study wasn't effective", (True, "negation_context")),
    ("effective", "it wasn’t effective", (True, "negation_context")),
    ("30% of cases", "14%, not 30% of cases", (True, "negation_context")),
    ("30% of cases", "14%, not 20%, and 30% of cases", (True, None)),
    ("significant", "non-significant", (True, "negation_context")),
    ("study…effective", "study of notable effects was effective", (True, None)),
    ("study…effective", "study was not ineffective", (False, None)),
    ("not effective", "it was not effective", (True, None)),
    ("not…effective", "it was not very effective", (True, None)),
    ("没有影响", "研究显示没有影响", (True, None)),
]


@pytest.mark.parametrize(("q", "source", "expected"), NEGATIONS)
def test_negation_needs_a_separate_word_outside_the_matched_text(q, source, expected):
    assert match_quote(q, source) == expected


def test_grouped_number_evidence_preserves_original_digits():
    assert quote_excerpt("19114 persons", "Of 19,114 persons enrolled") == "19,114 persons"
    assert quote_excerpt("114 persons", "Of 19,114 persons enrolled") is None


def test_evidence_uses_the_valid_occurrence_after_a_misleading_suffix():
    assert quote_excerpt("114 persons", "19,114 persons, then １１４ persons") == "１１４ persons"


def test_excerpt_trimming_cannot_create_a_partial_number():
    source = "a" * 175 + " 19,114 persons"
    assert quote_excerpt(source, source) == "a" * 175 + "…"


def test_straight_numeric_quotes_are_counted_and_checked_against_recorded_abstract():
    http = FakeHttp({"efetch.fcgi?db=pubmed&id=31055709&": "pubmed_efetch.xml"})
    doc = 'Value "3.5"[1].\n\nThen "35"[1].\n\n## References\n[1] PMID: 31055709'
    findings = check_text(doc, Lookup(http=http, workers=1))
    (f,) = findings
    assert f.status == "warning"
    assert [(q.line, q.text, q.found) for q in f.quote_checks] == [(1, "3.5", True), (3, "35", False)]
    assert coverage(findings)["quotes"] == {"total": 2, "checked": 2, "percent": 100.0}


def test_short_numbers_keep_quote_pairs_and_skip_code():
    (ref,) = extract_references('Flag "ok" and "76%" plus `"23"` and "-5" PMID: 31055709')
    assert ref.quotes == ["76%", "-5"]
    (ref,) = extract_references('PMID: 31055709 reported "507".')
    assert ref.quotes == ["507"]


def test_short_numbers_in_fullwidth_typography_keep_the_original_quote():
    (ref,) = extract_references('Results "７６％" and "３．５" PMID: 31055709')
    assert ref.quotes == ["７６％", "３．５"]


HEADER = (
    '---\ntitle: "Article"\nlinks:\n  - label: "PyPI"\n    url: "https://pypi.org/project/claimcite/"\n---\n'
)


def test_metadata_links_are_not_body_citations_and_line_numbers_are_preserved():
    (ref,) = extract_references(HEADER + 'Value "76%" PMID: 31055709')
    assert (ref.id, ref.line, ref.quote_lines) == ("31055709", 7, {"76%": [7]})


@pytest.mark.parametrize("doc", ["---\ntext PMID: 31055709\n---", "---\ntitle: A draft\nPMID: 31055709"])
def test_rules_and_unclosed_metadata_do_not_swallow_body_citations(doc):
    assert [r.id for r in extract_references(doc)] == ["31055709"]


@pytest.mark.parametrize("mode", ["c", "b"])
@pytest.mark.parametrize("strict", [False, True])
def test_local_span_checks_each_occurrence_against_whole_numbers(mode, strict):
    text = "62.9% versus 19,114 persons"
    quotes = ["2.9% versus", "62.9", "114 persons", "62.9%"]
    result = verify_xerj_span(
        text, offset_mode=mode, start=0, end=len(text), quotes=quotes, strict_whitespace=strict
    )
    assert result.state == "quote_mismatch"
    assert result.quotes == list(zip(quotes, [False, False, False, True]))
    later = text + " and 2.9% versus control"
    assert (
        verify_xerj_span(
            later, offset_mode=mode, start=0, end=len(later), quotes=["2.9% versus"], strict_whitespace=strict
        ).state
        == "verified"
    )


@pytest.mark.parametrize("mode", ["b", "c"])
@pytest.mark.parametrize(("start", "end", "q"), [(1, 5, "2.9%"), (1, None, "2.9%"), (0, 4, "62.9")])
def test_local_anchor_cannot_hide_truncation_at_span_edges(mode, start, end, q):
    result = verify_xerj_span("62.9% versus", offset_mode=mode, start=start, end=end, quotes=[q])
    assert result.state == "quote_mismatch"


def test_local_byte_span_keeps_multibyte_context_outside_quote():
    text = "结果 19,114 persons"
    start = len("结果 19,".encode())
    result = verify_xerj_span(
        text, offset_mode="b", start=start, end=len(text.encode()), quotes=["114 persons"]
    )
    assert result.state == "quote_mismatch"


@pytest.mark.parametrize(("start", "end", "q"), [(2, 6, "114"), (0, 3, "19")])
def test_separator_at_span_edge_does_not_hide_other_digits(start, end, q):
    result = verify_xerj_span("19,114", offset_mode="c", start=start, end=end, quotes=[q])
    assert result.state == "quote_mismatch"


@pytest.mark.parametrize(("prefix", "expected"), [("CV < ", True), ("98–", True), ("−", False)])
def test_exact_local_span_can_select_a_threshold_or_range_endpoint(prefix, expected):
    text = prefix + "99%"
    result = verify_xerj_span(text, offset_mode="c", start=len(prefix), end=len(text), quotes=["99%"])
    assert result.quotes == [("99%", expected)]


def test_short_quoted_literals_do_not_turn_the_words_between_them_into_a_quote():
    (ref,) = extract_references('Path returns "." instead of "/" PMID: 31055709')
    assert ref.quotes == []


def test_local_wrapped_number_and_strict_spacing():
    doc = "Total 62.9%\n versus control"
    for strict in (True, False):
        result = verify_xerj_span(
            doc, offset_mode="c", start=6, quotes=["2.9% versus", "62.9% versus"], strict_whitespace=strict
        )
        assert result.quotes == [("2.9% versus", False), ("62.9% versus", not strict)]


@pytest.mark.skipif(not shutil.which("node"), reason="Node is optional for the browser comparison")
def test_browser_uses_the_same_numeric_and_metadata_rules():
    page = Path(__file__).resolve().parents[1] / "docs" / "index.html"
    js = """
    const fs = require('node:fs'), vm = require('node:vm');
    const page = fs.readFileSync(process.argv[1], 'utf8');
    const code = page.slice(page.indexOf('const CJK_RE ='), page.indexOf('/* Live CORS Registry Lookups'));
    const api = vm.runInNewContext(code + '\\n({quoteFound,matchQuote,extractTextRefs})');
    const {pairs, contexts, doc} = JSON.parse(fs.readFileSync(0, 'utf8'));
    const hints = contexts.map(([q,s]) => {
      const hit = api.matchQuote(q,s);
      return [hit.found, hit.negation ? "negation_context" : null];
    });
    const refs = api.extractTextRefs(doc).map(r => [r.id, r.line, r.quotes]);
    process.stdout.write(JSON.stringify([pairs.map(([q,s]) => api.quoteFound(q,s)), refs, hints]));
    """
    data = {
        "pairs": NUMBERS,
        "contexts": NEGATIONS,
        "doc": HEADER + 'Flag "ok" and "76%" and "３．５" PMID: 31055709',
    }
    out = subprocess.run(
        ["node", "-e", js, str(page)], input=json.dumps(data), text=True, capture_output=True, check=True
    )
    matches, refs, hints = json.loads(out.stdout)
    assert matches == [expected for _, _, expected in NUMBERS]
    assert hints == [list(expected) for _, _, expected in NEGATIONS]
    assert refs == [["31055709", 7, ["76%", "３．５"]]]


@pytest.mark.skipif(not shutil.which("node"), reason="Node is optional for the browser comparison")
def test_browser_localizes_number_negation_and_short_term_hints():
    page = Path(__file__).resolve().parents[1] / "docs" / "index.html"
    record = parse_pubmed((FIXTURES / "pubmed_efetch.xml").read_text())["31055709"]
    js = r"""
    const fs = require('node:fs'), vm = require('node:vm');
    const page = fs.readFileSync(process.argv[1], 'utf8');
    const code = page.slice(page.indexOf('const I18N ='), page.indexOf('const el =')) +
      page.slice(page.indexOf('const CJK_RE ='), page.indexOf('/* Live CORS Registry Lookups')) +
      page.slice(page.indexOf('async function verifyRef('), page.indexOf('function ratio('));
    const api = vm.runInNewContext(code +
      'let locale; function T(){return I18N[locale]};' +
      '({verifyRef, render: (notes, lang) => { locale=lang; return notes.map(formatNote); }})');
    const ref = {kind:"pmid", id:"31055709", quotes:["９５％", "3.5 cups/day", "35",
      "additional intakes were … associated with further lower mortality", "study limitations"]};
    const record = JSON.parse(fs.readFileSync(0, "utf8"));
    api.verifyRef(ref, null, new Map([["pmid:31055709",record]])).then(({notes,status}) => {
      process.stdout.write(JSON.stringify([status, notes, api.render(notes,"en"), api.render(notes,"zh")]));
    });
    """
    out = subprocess.run(
        ["node", "-e", js, str(page)],
        input=json.dumps(vars(record)),
        text=True,
        capture_output=True,
        check=True,
    )
    status, notes, en, zh = json.loads(out.stdout)
    assert status == "warning"
    assert [n["type"] for n in notes] == ["info", "info", "warn", "info", "warn"]
    assert all(n["compared"] is True for n in notes)
    assert [i for i, line in enumerate(en) if "Only the number was compared" in line] == [0]
    assert [i for i, line in enumerate(en) if "negation" in line] == [3]
    assert [i for i, line in enumerate(en) if "a term" in line] == [4]
    assert [i for i, line in enumerate(zh) if "只比对了数值" in line] == [0]
    assert [i for i, line in enumerate(zh) if "否定词" in line] == [3]
    assert [i for i, line in enumerate(zh) if "术语" in line] == [4]


def test_negation_advisory_takes_precedence_over_number_only():
    lu = Lookup(lambda u: "")
    lu._cache[("pmid", "1")] = parse_pubmed((FIXTURES / "pubmed_efetch.xml").read_text())["31055709"]
    lu._cache[("pmid", "1")].abstract = "The response rate was 14%, not 30%."
    (f,) = check_text('Trial reported a "30%" response. PMID: 1', lu)
    assert f.status == "ok"
    assert [(q.text, q.found, q.advisory) for q in f.quote_checks] == [("30%", True, "negation_context")]


@pytest.mark.skipif(not shutil.which("node"), reason="Node is optional for the browser comparison")
def test_browser_handles_bookshelf_pmid_bib_comments_corpus_uris_and_negated_numbers():
    page = Path(__file__).resolve().parents[1] / "docs" / "index.html"
    book_xml = (FIXTURES / "pubmed_book.xml").read_text(encoding="utf-8")
    js = r"""
    const fs = require('node:fs'), vm = require('node:vm');
    const page = fs.readFileSync(process.argv[1], 'utf8');
    const xml = fs.readFileSync(0, 'utf8');
    const code = page.slice(page.indexOf('const I18N ='), page.indexOf('const el =')) +
      page.slice(page.indexOf('const CJK_RE ='), page.indexOf('function ratio('));
    class FakeDOMParser {
      parseFromString(str) {
        // Minimal XML query adapter for recorded PubmedBookArticle fixture check
        const hasBook = str.includes('<PubmedBookArticle>');
        const titleM = str.match(/<BookTitle>([^<]+)<\/BookTitle>/);
        const yearM = str.match(/<Year>(\d{4})<\/Year>/);
        return {
          querySelector(sel) {
            if (sel === 'parsererror' || sel === 'ERROR' || sel === 'PubmedArticle') return null;
            if (sel === 'PubmedBookArticle > BookDocument' && hasBook) {
              return {
                querySelector(sub) {
                  if (sub === 'Book > BookTitle' && titleM) return { textContent: titleM[1] };
                  if (sub === 'Book > PubDate > Year' && yearM) return { textContent: yearM[1] };
                  return null;
                },
                querySelectorAll() { return []; }
              };
            }
            return null;
          }
        };
      }
    }
    const ctx = {
      DOMParser: FakeDOMParser,
      REQUEST_TIMEOUT_MS: 5000,
      AbortController,
      setTimeout,
      clearTimeout,
      fetch: async () => ({ ok: true, status: 200, text: async () => xml }),
    };
    const api = vm.runInNewContext(code +
      '\nlet locale="en"; function T(){return I18N[locale]};' +
      '\n({extractTextRefs, lookupPmid, verifyRef, formatNote})', ctx);
    (async () => {
      const bib = '@comment{\n@article{ghost, doi={10.1000/ghost}}\n}\n@string{j = "a@b"}\n@article{real, doi={10.1000/real}}\n';
      const bibRefs = api.extractTextRefs(bib).map(r => r.label);
      const corpusRefs = api.extractTextRefs('See corpus://pack/10.1234/doc.txt#b=0-10 here.').map(r => [r.kind, r.id]);
      const bookRec = await api.lookupPmid('28230935', null);
      const negNum = await api.verifyRef(
        {kind:'pmid', id:'1', quotes:['30%']},
        null,
        new Map([['pmid:1', {source:'PubMed', title:'T', year:2020, years:[2020], authors:[], abstract:'Rate was 14%, not 30%.', retracted:false}]])
      );
      const corpusVer = await api.verifyRef({kind:'corpus', id:'corpus://pack/10.1234/doc.txt#b=0-10', quotes:[]}, null, new Map());
      process.stdout.write(JSON.stringify({
        bibRefs,
        corpusRefs,
        bookSource: bookRec && bookRec.source,
        bookYear: bookRec && bookRec.year,
        negNote: api.formatNote(negNum.notes[0]),
        corpusStatus: corpusVer.status,
      }));
    })();
    """
    out = subprocess.run(["node", "-e", js, str(page)], input=book_xml, text=True, capture_output=True, check=True)
    res = json.loads(out.stdout)
    assert res["bibRefs"] == ["real"]
    assert res["corpusRefs"] == [["corpus", "corpus://pack/10.1234/doc.txt#b=0-10"]]
    assert res["bookSource"] == "PubMed" and res["bookYear"] == 2017
    assert "negation" in res["negNote"]
    assert res["corpusStatus"] == "unchecked"
