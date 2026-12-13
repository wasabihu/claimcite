"""Checks on work avoided must also preserve the verdict and original evidence."""

import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import pytest
from conftest import FIXTURES, FakeHttp

from claimcite import text
from claimcite.check import check_documents, check_reference, check_text
from claimcite.models import Reference
from claimcite.report import to_json
from claimcite.sources import Lookup, parse_jats_fulltext, parse_pubmed

PMID = "38555664"
ARTICLE = "pubmed_oa_38555664.xml"
FULLTEXT = "pmc_fulltext_PMC11098530.xml"
QUOTE = "The Risk Of Bias In Non-randomized Studies - of Interventions (ROBINS-I) tool"


def test_distinct_quotes_and_files_normalize_once_per_run(monkeypatch):
    abstract = parse_pubmed((FIXTURES / ARTICLE).read_text(encoding="utf-8"))[PMID].abstract
    body = parse_jats_fulltext((FIXTURES / FULLTEXT).read_text(encoding="utf-8"))
    http = FakeHttp(
        {
            f"efetch.fcgi?db=pubmed&id={PMID}&": ARTICLE,
            "efetch.fcgi?db=pmc&id=11098530&": FULLTEXT,
        }
    )
    lookup = Lookup(http, workers=4)
    inputs = {
        f"doc-{n}.md": f'First "{QUOTE}"[1].\n\nAnother "2015"[1].\n\n'
        f'Wrong "99999"[1].\n\n## References\n[1] PMID: {PMID}'
        for n in range(8)
    }
    original = text.letters
    calls = Counter()

    def count(s):
        if s in (body, abstract):
            calls[s] += 1
        return original(s)

    monkeypatch.setattr(text, "letters", count)
    for run in (1, 2):
        results = check_documents(inputs, lookup)
        assert list(results) == list(inputs)
        for (f,) in results.values():
            assert f.status == "warning"
            assert [(q.line, q.found, q.source) for q in f.quote_checks] == [
                (1, True, "fulltext"),
                (3, True, "fulltext"),
                (5, False, "abstract+fulltext"),
            ]
            assert f.quote_checks[0].excerpt == QUOTE
            assert f.quote_checks[1].advisory == "number_only"
        assert calls[body] == calls[abstract] == run
    assert len(http.calls) == 2


def test_normalization_budget_falls_back_without_affecting_matches(monkeypatch):
    body = parse_jats_fulltext((FIXTURES / FULLTEXT).read_text(encoding="utf-8"))
    cache = text.SourceTextCache(max_bytes=1024)
    original = text.letters
    seen = []

    def count(s):
        if s == body:
            seen.append(len(s))
        return original(s)

    monkeypatch.setattr(text, "letters", count)
    assert text.quote_found(QUOTE, body, cache=cache) is True
    assert text.quote_found("99999", body, cache=cache) is False
    assert seen == [len(body)] * 2
    assert text.quote_found("中文转述", body, cache=cache) is None


def test_web_cache_receives_visible_text_and_keeps_each_verdict(monkeypatch):
    url = "https://www.who.int/fact-sheet"
    visible = "Vaccines are safe and effective for most people"
    hidden = "THIS TEXT LIVES ONLY IN A SCRIPT TAG"
    http = FakeHttp({"https://www.who.int/robots.txt": "web_robots_allow.txt", url: "web_page.html"})
    ref = Reference(kind="url", id=url, line=1, quotes=[visible, hidden])
    cache = text.SourceTextCache()
    normalize = cache.normalize
    seen = []

    def capture(source):
        seen.append(source)
        return normalize(source)

    monkeypatch.setattr(cache, "normalize", capture)
    finding = check_reference(ref, Lookup(http), source_texts=cache)
    assert finding.status == "warning"
    assert [(q.found, q.excerpt) for q in finding.quote_checks] == [(True, visible), (False, None)]
    assert seen and all(visible in s and hidden not in s for s in seen)


def test_accumulated_entries_cannot_exceed_the_normalization_budget(monkeypatch):
    body = parse_jats_fulltext((FIXTURES / FULLTEXT).read_text(encoding="utf-8"))
    abstract = parse_pubmed((FIXTURES / ARTICLE).read_text(encoding="utf-8"))[PMID].abstract
    original = text.letters
    normalized = original(body)
    budget = sum(sys.getsizeof(s, len(s) * 4) for s in (body, normalized))
    cache = text.SourceTextCache(max_bytes=budget)
    calls = Counter()

    def count(s):
        calls[s] += 1
        return original(s)

    monkeypatch.setattr(text, "letters", count)
    for _ in range(2):
        assert cache.normalize(body) == normalized
        assert cache.normalize(abstract) == original(abstract)
    assert calls == Counter({body: 1, abstract: 2})


def test_same_source_coalesces_while_other_sources_can_progress(monkeypatch):
    body = parse_jats_fulltext((FIXTURES / FULLTEXT).read_text(encoding="utf-8"))
    other = parse_pubmed((FIXTURES / ARTICLE).read_text(encoding="utf-8"))[PMID].abstract
    cache = text.SourceTextCache()
    started = threading.Event()
    release = threading.Event()
    original = text.letters
    calls = []

    def slow(s):
        calls.append(s)
        if s == body:
            started.set()
            assert release.wait(5)
        return original(s)

    monkeypatch.setattr(text, "letters", slow)
    with ThreadPoolExecutor(3) as pool:
        first = pool.submit(cache.normalize, body)
        try:
            assert started.wait(2)
            second = pool.submit(cache.normalize, body)
            third = pool.submit(cache.normalize, other)
            assert third.result(timeout=2) == original(other)
        finally:
            release.set()
        assert first.result() == second.result() == original(body)
    assert Counter(calls) == Counter({body: 1, other: 1})


def test_mixed_registries_overlap_without_changing_requests_or_retractions():
    routes = {
        "id_list=1706.03762&max_results=1": "arxiv_1706_03762.xml",
        "db=pubmed&id=9500320&": "pubmed_retracted.xml",
    }
    doc = "See arXiv:1706.03762\n\nStudy PMID: 9500320"
    serial = FakeHttp(routes)
    baseline = check_text(doc, Lookup(serial, workers=1))
    assert [f.status for f in baseline] == ["ok", "error"]
    assert baseline[1].retracted
    parallel = FakeHttp(routes)
    both = threading.Barrier(2, timeout=2)

    def http(url):
        both.wait()
        return parallel(url)

    result = check_text(doc, Lookup(http, workers=2))
    assert Counter(parallel.calls) == Counter(serial.calls)
    assert to_json(result) == to_json(baseline)


def test_arxiv_timeout_does_not_suppress_a_pubmed_retraction():
    pubmed = FakeHttp({"db=pubmed&id=9500320&": "pubmed_retracted.xml"})
    calls = []

    def http(url):
        if "id_list=1706.03762&max_results=1" in url:
            calls.append(url)
            raise TimeoutError("read timed out")
        return pubmed(url)

    a, b = check_text("See arXiv:1706.03762\n\nStudy PMID: 9500320", Lookup(http, workers=2))
    assert a.status == "unchecked" and a.exists is None and "TimeoutError" in a.error
    assert len(calls) == 2 and len(pubmed.calls) == 1
    assert b.status == "error" and b.retracted


def test_normalized_value_counts_toward_the_budget_and_failed_work_is_not_reused(monkeypatch):
    body = parse_jats_fulltext((FIXTURES / FULLTEXT).read_text(encoding="utf-8"))
    expected = text.letters(body)
    cache = text.SourceTextCache(max_bytes=sys.getsizeof(body, len(body) * 4))
    calls = []

    def normalize(s):
        calls.append(s)
        if len(calls) == 1:
            raise ValueError("first attempt failed")
        return expected

    monkeypatch.setattr(text, "letters", normalize)
    with pytest.raises(ValueError, match="first attempt failed"):
        cache.normalize(body)
    assert cache.normalize(body) == cache.normalize(body) == expected
    assert calls == [body] * 3


def test_similar_text_does_not_reuse_verdict_or_original_spelling():
    cache = text.SourceTextCache()
    body = parse_jats_fulltext((FIXTURES / FULLTEXT).read_text(encoding="utf-8"))
    # Distinct versions of the same input share a long prefix.
    for suffix, expected in [("19,114 persons", True), ("114 persons", False), ("19 114 persons", True)]:
        source = body + " " + suffix
        assert text.quote_found("19114 persons", source, cache=cache) is expected
        if expected:
            assert text.quote_excerpt("19114 persons", source, cache=cache) == suffix
        assert text.quote_found("中文转述", source, cache=cache) is None


def test_ellipsis_excerpt_reuses_the_same_text_without_reordering(monkeypatch):
    body = parse_jats_fulltext((FIXTURES / FULLTEXT).read_text(encoding="utf-8"))
    cache = text.SourceTextCache()
    original = text.letters
    calls = []

    def counted(s):
        if s == body:
            calls.append(s)
        return original(s)

    monkeypatch.setattr(text, "letters", counted)
    a, b = "Observational epidemiologic studies play a vital role", "ethical, large enough"
    assert original(body).count(original(a)) == original(body).count(original(b)) == 1
    assert text.quote_found(f"{a}…{b}", body, cache=cache) is True
    assert text.quote_excerpt(f"{a}…{b}", body, cache=cache) == a + "…"
    assert text.quote_excerpt(f"{b}…{a}", body, cache=cache) is None
    assert calls == [body]


def test_mixed_doi_batch_keeps_registration_pubmed_and_arxiv_alias_checks():
    doi = "10.1016/s0140-6736(97)11096-0"
    term = quote('"' + doi + '"[doi]', safe="")
    routes = {
        f"api/handles/{quote(doi, safe='/')}": "handle_retracted.json",
        "api/handles/10.48550/arxiv.1706.03762": "handle_arxiv_1706_03762.json",
        f"term={term}": "esearch_wakefield.json",
        "efetch.fcgi?db=pubmed&id=9500320&": "pubmed_retracted.xml",
        "id_list=1706.03762&max_results=1": "arxiv_1706_03762.xml",
    }
    doc = f"Study DOI:{doi}\n\nSee PMID: 9500320\n\narXiv:1706.03762\n\ndoi:10.48550/arxiv.1706.03762"
    http = FakeHttp(routes)
    results = check_text(doc, Lookup(http, workers=4))
    assert len(http.calls) == len(routes)
    assert all(sum(needle in url for url in http.calls) == 1 for needle in routes)
    assert [f.status for f in results] == ["error", "error", "ok", "ok"]
    assert results[0].retracted and results[1].retracted
    assert results[2].record.arxiv == results[3].record.arxiv == "1706.03762"
    serial = check_text(doc, Lookup(FakeHttp(routes), workers=1))
    assert to_json(results) == to_json(serial)
