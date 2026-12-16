"""Web-page citation checks (issue #1). Every test stays offline.

Issue requirements: fetch the page respecting robots.txt, report dead links and
whether each quoted text appears in the page body, and never raise an *error*
for a web source (pages change and some sites block bots).
"""

from __future__ import annotations

import json
from pathlib import Path

from claimcite.check import check_reference, check_text
from claimcite.models import Reference
from claimcite.net import NotFound
from claimcite.report import to_json, to_markdown
from claimcite.sources import Lookup
from claimcite.web import check_page

FIXTURES = Path(__file__).parent / "fixtures"
URL = "https://www.who.int/fact-sheet"
PAGE = (FIXTURES / "web_page.html").read_text(encoding="utf-8")
ALLOW = (FIXTURES / "web_robots_allow.txt").read_text(encoding="utf-8")
DENY = (FIXTURES / "web_robots_deny.txt").read_text(encoding="utf-8")
GOOD_QUOTE = "Vaccines are safe and effective for most people"


class WebHttp:
    """Answers robots.txt and the page itself from fixtures; no real network."""

    def __init__(self, robots: str = ALLOW, page: str = PAGE, page_error=None):
        self.robots = robots
        self.page = page
        self.page_error = page_error
        self.calls: list[str] = []

    def __call__(self, url: str) -> str:
        self.calls.append(url)
        if url.endswith("/robots.txt"):
            return self.robots
        if self.page_error is not None:
            raise self.page_error(url)
        return self.page


def web_ref(quotes=(GOOD_QUOTE,)) -> Reference:
    return Reference(kind="url", id=URL, line=1, quotes=list(quotes))


def doc(quote: str = GOOD_QUOTE) -> str:
    return f"WHO (2020). Fact sheet：「{quote}」. {URL}\n"


def findings_for(quote: str = GOOD_QUOTE, http=None):
    http = http or WebHttp()
    return check_text(doc(quote), Lookup(http=http))


def test_quoted_text_in_page_body_is_found():
    result = check_page(web_ref(), WebHttp())
    assert result.state == "alive"
    assert result.quotes == [(GOOD_QUOTE, True)]
    assert findings_for()[0].status == "ok"


def test_html_markup_and_whitespace_are_normalised():
    # the fixture has three spaces between words and the quote lives outside tags
    assert check_page(web_ref(), WebHttp()).quotes[0][1] is True


def test_inline_html_tags_do_not_split_words_or_grouped_numbers_while_blocks_separate():
    html = (
        "<html><body>"
        "<p><span class='drop'>V</span>accines are <mark>effec</mark>tive in 19,<span>114</span> adults</p>"
        "<p>Next paragraph</p>"
        "</body></html>"
    )
    res = check_page(
        web_ref(("Vaccines are effective in 19,114 adults", "adults Next paragraph", "adultsNext")),
        WebHttp(page=html),
    )
    assert res.quotes == [
        ("Vaccines are effective in 19,114 adults", True),
        ("adults Next paragraph", True),
        ("adultsNext", False),
    ]


def test_script_and_noscript_text_is_ignored():
    result = check_page(web_ref(("THIS TEXT LIVES ONLY IN A SCRIPT TAG",)), WebHttp())
    assert result.quotes[0][1] is False
    assert findings_for("THIS TEXT LIVES ONLY IN A SCRIPT TAG")[0].status == "warning"


def test_missing_quote_is_warning_never_error():
    f = findings_for("this sentence is nowhere on the page")[0]
    assert f.status == "warning"
    assert f.web.state == "alive"
    assert "页面正文中未找到引文" in to_markdown([f], lang="zh")


def test_dead_link_is_warning_never_error():
    http = WebHttp(page_error=NotFound)
    f = findings_for(http=http)[0]
    assert f.status == "warning"
    assert f.web.state == "dead"
    assert f.web.status_code == 404
    assert "网页打不开" in to_markdown([f], lang="zh")


def test_network_failure_stays_unchecked():
    http = WebHttp(page_error=lambda url: OSError("network down"))
    f = findings_for(http=http)[0]
    assert f.status == "unchecked"
    assert f.web.state == "failed"
    assert f.error == "OSError"
    assert json.loads(to_json([f]))["findings"][0]["error"] == "OSError"


def test_robots_disallow_skips_the_page_request():
    http = WebHttp(robots=DENY)
    f = findings_for(http=http)[0]
    assert f.status == "unchecked"
    assert f.web.state == "blocked"
    assert all(call.endswith("/robots.txt") for call in http.calls)


def test_robots_unreachable_does_not_block_the_check():
    http = WebHttp(robots="")
    assert findings_for(http=http)[0].status == "ok"


def test_unquoted_page_skips_parsing_but_later_quotes_still_use_the_page(monkeypatch):
    from claimcite import web

    parsed = []
    feed = web._TextExtractor.feed

    def track_feed(parser, body):
        parsed.append(body)
        return feed(parser, body)

    monkeypatch.setattr(web._TextExtractor, "feed", track_feed)
    http = WebHttp()
    lookup = Lookup(http=http)
    f = check_reference(web_ref(()), lookup)
    assert f.web.state == "alive"
    assert f.status == "ok"
    assert f.web.detail is None and not f.web.quotes
    assert parsed == []
    quoted = check_reference(web_ref(), lookup)
    assert quoted.web.quotes == [(GOOD_QUOTE, True)]
    assert quoted.web.excerpts == {GOOD_QUOTE: GOOD_QUOTE}
    assert parsed == [PAGE]
    assert http.calls == ["https://www.who.int/robots.txt", URL]


def test_reports_expose_web_result_in_both_languages_and_json():
    f = findings_for()[0]
    assert "网页可访问" in to_markdown([f], lang="zh")
    assert "Web page is reachable" in to_markdown([f])
    data = json.loads(to_json([f]))
    assert data["findings"][0]["web"]["state"] == "alive"


PDF_BODY = "%PDF-1.4\n%����\n1 0 obj << /Filter /FlateDecode >> stream\n�x�\n"


def test_unquoted_links_keep_binary_blocked_dead_and_failure_states():
    ref = web_ref(())
    binary = check_page(ref, WebHttp(page=PDF_BODY))
    assert (binary.state, binary.detail, binary.quotes) == ("alive", "binary", [])
    blocked = WebHttp(robots=DENY)
    assert check_page(ref, blocked).state == "blocked"
    assert blocked.calls == ["https://www.who.int/robots.txt"]
    dead = check_reference(ref, Lookup(WebHttp(page_error=NotFound)))
    assert (dead.status, dead.web.status_code) == ("warning", 404)
    failed = check_reference(ref, Lookup(WebHttp(page_error=TimeoutError)))
    assert (failed.status, failed.error) == ("unchecked", "TimeoutError")


def test_pdf_is_alive_but_quotes_are_not_checked():
    # Seen on a real 574 KB government PDF that does contain the quote: searching the
    # raw bytes reported it missing, a false warning.
    result = check_page(web_ref(), WebHttp(page=PDF_BODY))
    assert result.state == "alive"
    assert result.quotes == [(GOOD_QUOTE, None)]

    (f,) = findings_for(http=WebHttp(page=PDF_BODY))
    assert f.status == "ok"
    report = to_markdown([f], "en")
    assert "not checked" in report and GOOD_QUOTE in report
    assert "读不到页面文字" in to_markdown([f], "zh")


def test_web_pages_are_fetched_in_parallel():
    import threading
    import time

    class SlowHttp:
        def __init__(self):
            self.lock = threading.Lock()
            self.active = 0
            self.peak = 0

        def __call__(self, url):
            if url.endswith("/robots.txt"):
                return ALLOW
            with self.lock:
                self.active += 1
                self.peak = max(self.peak, self.active)
            time.sleep(0.05)
            with self.lock:
                self.active -= 1
            return PAGE

    http = SlowHttp()
    text = "".join(f"Page {i}. https://site{i}.example.org/page\n" for i in range(8))
    findings = check_text(text, Lookup(http=http))
    assert [f.ref.id for f in findings] == [f"https://site{i}.example.org/page" for i in range(8)]
    assert http.peak > 1
