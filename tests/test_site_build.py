"""Tests for the standalone SEO static site generated into docs/."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs"


def _load_build_site():
    spec = importlib.util.spec_from_file_location("build_site", REPO_ROOT / "scripts" / "build_site.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EXPECTED_HTML = [
    "index.html",
    "methodology/index.html",
    "pricing/index.html",
    "tools/index.html",
    "tools/doi-checker/index.html",
    "tools/chatgpt-citation-checker/index.html",
    "tools/retracted-paper-checker/index.html",
    "tools/bibtex-verifier/index.html",
    "tools/quote-verifier/index.html",
    "compare/index.html",
    "compare/claimcite-vs-scite/index.html",
    "compare/claimcite-vs-zotero/index.html",
]


def test_generated_site_files_and_validation():
    mod = _load_build_site()
    pages = [DOCS_DIR / rel for rel in EXPECTED_HTML]
    for page in pages:
        assert page.exists(), f"Missing generated page: {page}"
    for extra in (
        "sitemap.xml",
        "robots.txt",
        "llms.txt",
        "404.html",
        "assets/site.css",
        "assets/site.js",
        "assets/og-claimcite.png",
        "76f86c8f8fe24344a270fc99649d5f3b.txt",
    ):
        assert (DOCS_DIR / extra).exists(), f"Missing static asset: {extra}"

    not_found_html = (DOCS_DIR / "404.html").read_text(encoding="utf-8")
    assert 'content="noindex, follow"' in not_found_html
    pricing_html = (DOCS_DIR / "pricing" / "index.html").read_text(encoding="utf-8")
    assert '"@type": "Product"' in pricing_html
    llms_text = (DOCS_DIR / "llms.txt").read_text(encoding="utf-8")
    assert "$19" in llms_text and "$49" in llms_text
    index_html = (DOCS_DIR / "index.html").read_text(encoding="utf-8")
    h1_match = re.search(r"<h1[^>]*>(.*?)</h1>", index_html, re.IGNORECASE | re.DOTALL)
    assert h1_match and h1_match.group(1).strip() == "Verify every citation before it ships"

    errors = mod.validate_site(DOCS_DIR, pages)
    assert errors == [], f"Site validation failed: {errors}"


def test_analytics_respects_localhost_gpc_and_non_pii_events():
    index_html = (DOCS_DIR / "index.html").read_text(encoding="utf-8")
    site_js = (DOCS_DIR / "assets" / "site.js").read_text(encoding="utf-8")

    for src in (index_html, site_js):
        assert "G-XSC4JX5QQJ" in src
        assert "globalPrivacyControl" in src
        assert '"localhost"' in src
        assert '"127.0.0.1"' in src

    assert '"claimcite_verify"' in index_html
    assert len(re.findall(r"<h1\b", index_html, re.IGNORECASE)) == 1


def test_site_origin_configuration_supports_custom_and_github_pages():
    mod = _load_build_site()

    for origin in ("https://claimcite.org", "https://claimcite.com", "https://wasabihu.github.io/claimcite"):
        assert mod.canonical_url(origin, "") == f"{origin}/"
        assert mod.canonical_url(origin, "tools/doi-checker/") == f"{origin}/tools/doi-checker/"
        robots = mod.build_robots(origin)
        assert f"Sitemap: {origin}/sitemap.xml" in robots
        llms = mod.build_llms_txt(origin)
        assert f"{origin}/methodology/" in llms
        sitemap = mod.build_sitemap(origin, [("", "weekly", "1.0"), ("methodology/", "monthly", "0.9")])
        assert f"<loc>{origin}/</loc>" in sitemap
        assert f"<loc>{origin}/methodology/</loc>" in sitemap
