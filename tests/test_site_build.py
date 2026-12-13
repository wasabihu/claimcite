"""Tests for the standalone SEO static site generated into docs/."""

from __future__ import annotations

import importlib.util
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
    for extra in ("sitemap.xml", "robots.txt", "llms.txt", "assets/site.css", "assets/site.js"):
        assert (DOCS_DIR / extra).exists(), f"Missing static asset: {extra}"

    errors = mod.validate_site(DOCS_DIR, pages)
    assert errors == [], f"Site validation failed: {errors}"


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
