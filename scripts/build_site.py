#!/usr/bin/env python3
"""Build the standalone SEO website for claimcite into docs/.

Usage:
    python3 scripts/build_site.py
    SITE_ORIGIN=https://claimcite.com python3 scripts/build_site.py
    python3 scripts/build_site.py --origin https://wasabihu.github.io/claimcite --check

Zero third-party dependencies (Python 3.10+ stdlib only).
All internal HTML links are relative so docs/ works identically on a custom
root domain (Cloudflare Pages) and on GitHub Pages (/claimcite/).
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DOCS_DIR = REPO_ROOT / "docs"
DEFAULT_ORIGIN = "https://claimcite.org"
INDEXNOW_KEY = "76f86c8f8fe24344a270fc99649d5f3b"
GA_MEASUREMENT_ID = "G-XSC4JX5QQJ"
OG_IMAGE_PATH = "assets/og-claimcite.png"
OG_IMAGE_ALT = "claimcite deterministic citation, DOI, retraction, and quote verification workbench"
BUILD_DATE = dt.date.today().isoformat()

sys.path.insert(0, str(SCRIPT_DIR))
import site_content as sc

BRAND_SVG = (
    '<svg class="brand-mark" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<path d="M4 5.5H15.5M4 10.5H12.5M4 15.5H10" stroke="currentColor" stroke-width="1.75" '
    'stroke-linecap="round"/>'
    '<path d="M12.5 16.2L15.4 19L20.5 12.5" stroke="var(--accent)" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    "</svg>"
)

THEME_ICON_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<circle cx="12" cy="12" r="4.5" stroke="currentColor" stroke-width="1.7"/>'
    '<path d="M12 2.5V5M12 19V21.5M4.9 4.9L6.7 6.7M17.3 17.3L19.1 19.1M2.5 12H5M19 12H21.5M4.9 19.1L6.7 17.3M17.3 6.7L19.1 4.9" '
    'stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'
    "</svg>"
)

DEFAULT_SAMPLE_TEXT = (
    "1. Kim Y, Je Y, Giovannucci E (2019). Coffee consumption and all-cause and cause-specific mortality: "
    "a meta-analysis by potential modifiers. doi:10.1007/s10654-019-00524-3\n"
    "2. Smith J, Brown K (2019). Coffee consumption and all-cause and cause-specific mortality: "
    "a meta-analysis by potential modifiers. doi:10.1007/s10654-019-00524-3\n"
    "3. Green Tea Cohort (2021). Green tea reduces stroke risk by 40% in adults. "
    "doi:10.1016/s0140-6736(10)61388-8\n"
    "4. Ghost A (2022). Invented study with a synthesized DOI. doi:10.1001/jama.2022.99999\n"
    "5. Wakefield AJ et al. (1998). Ileal-lymphoid-nodular hyperplasia, non-specific colitis, "
    "and pervasive developmental disorder in children. doi:10.1016/s0140-6736(97)11096-0\n"
    "6. Vaswani A et al. (2017). Attention Is All You Need. arXiv:1706.03762"
)


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def root_prefix(route: str) -> str:
    """Return relative prefix from a route (e.g. 'tools/doi-checker/') back to docs/ root."""
    clean = route.strip("/")
    if not clean:
        return ""
    depth = len(clean.split("/"))
    return "../" * depth


def canonical_url(origin: str, route: str) -> str:
    base = origin.rstrip("/")
    clean = route.strip("/")
    return f"{base}/" if not clean else f"{base}/{clean}/"


def rel_href(from_route: str, to_route: str) -> str:
    prefix = root_prefix(from_route)
    if not to_route:
        return prefix or "./"
    return f"{prefix}{to_route}"


def jsonld_script(objects: list[dict]) -> str:
    blocks = []
    for obj in objects:
        payload = json.dumps(obj, ensure_ascii=False, indent=2)
        blocks.append(f'  <script type="application/ld+json">\n{payload}\n  </script>')
    return "\n".join(blocks)


def breadcrumb_schema(origin: str, crumbs: list[tuple[str, str]]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": idx + 1,
                "name": label,
                "item": canonical_url(origin, target),
            }
            for idx, (label, target) in enumerate(crumbs)
        ],
    }


def software_schema(origin: str, route: str, name: str, description: str) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": name,
        "applicationCategory": "ReferenceApplication",
        "operatingSystem": "Web, macOS, Linux, Windows",
        "softwareVersion": sc.VERSION,
        "url": canonical_url(origin, route),
        "description": description,
        "license": "https://opensource.org/license/mit",
        "offers": {
            "@type": "Offer",
            "price": "0",
            "priceCurrency": "USD",
        },
    }


def pricing_schema(origin: str) -> dict:
    pricing_url = canonical_url(origin, "pricing/")
    tiers = [
        (
            "claimcite Free Open Source",
            "Browser citation workbench (15 citations per run), unlimited MIT Python CLI, stdio MCP server, and GitHub Action.",
            "0",
        ),
        (
            "claimcite 30-Day Thesis and Submission Pass",
            "One-time manuscript pass for 50 to 500+ citations with formal PDF and JSON verification certificates.",
            "19",
        ),
        (
            "claimcite Lab and Editorial 5-Seat Pack",
            "One-time 5-seat 90-day batch verification and archival audit receipts for labs, peer reviewers, and newsrooms.",
            "49",
        ),
    ]
    return {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": "claimcite Verification Plans and One-Time Passes",
        "url": pricing_url,
        "numberOfItems": len(tiers),
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": idx + 1,
                "item": {
                    "@type": "Product",
                    "name": name,
                    "description": desc,
                    "brand": {"@type": "Brand", "name": "claimcite"},
                    "url": pricing_url,
                    "offers": {
                        "@type": "Offer",
                        "price": price,
                        "priceCurrency": "USD",
                        "url": pricing_url,
                        "availability": "https://schema.org/InStock",
                    },
                },
            }
            for idx, (name, desc, price) in enumerate(tiers)
        ],
    }


def build_404(origin: str) -> str:
    base = origin.rstrip("/")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, follow">
  <title>Page Not Found | claimcite</title>
  <link rel="stylesheet" href="/assets/site.css">
</head>
<body>
  <main class="wrap" style="padding: 72px 0; max-width: 680px;">
    <h1>404: Page not found</h1>
    <p>This URL does not exist on claimcite. Return to the citation verification workbench or browse our focused checking tools below.</p>
    <p style="display:flex; flex-wrap:wrap; gap:12px; margin-top:24px;">
      <a class="btn btn-primary" href="{esc(base)}/">Open citation checker</a>
      <a class="btn" href="{esc(base)}/tools/">Browse all tools</a>
      <a class="btn" href="{esc(base)}/pricing/">View pricing</a>
    </p>
  </main>
</body>
</html>
"""


def article_schema(origin: str, route: str, headline: str, description: str) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": headline,
        "description": description,
        "dateModified": BUILD_DATE,
        "mainEntityOfPage": canonical_url(origin, route),
        "author": {
            "@type": "Organization",
            "name": "claimcite",
            "url": canonical_url(origin, ""),
        },
        "publisher": {
            "@type": "Organization",
            "name": "claimcite",
            "url": canonical_url(origin, ""),
        },
    }


def render_header(route: str, active_nav: str) -> str:
    """Single-line 64px English-first archival editorial masthead."""

    def nav_link(target: str, key: str, label: str, hide_xs: bool = False) -> str:
        href = rel_href(route, target)
        current = ' aria-current="page"' if active_nav == key else ""
        cls = ' class="hide-xs"' if hide_xs else ""
        return f'<a href="{esc(href)}"{cls}{current}>{esc(label)}</a>'

    home_href = rel_href(route, "")
    return f"""  <header class="site-header">
    <div class="wrap nav-bar">
      <a class="brand" href="{esc(home_href)}">
        {BRAND_SVG}
        <span>claimcite</span>
      </a>
      <nav class="nav-links" aria-label="Primary">
        {nav_link("", "home", "Checker")}
        {nav_link("tools/", "tools", "Tools")}
        {nav_link("methodology/", "methodology", "Methodology", hide_xs=True)}
        {nav_link("compare/", "compare", "Compare", hide_xs=True)}
        {nav_link("pricing/", "pricing", "Pricing")}
        <a href="{esc(sc.GITHUB_URL)}" target="_blank" rel="noopener" class="hide-xs">GitHub</a>
        <button class="theme-switch" id="themeToggle" type="button" aria-label="Toggle color theme">
          {THEME_ICON_SVG}
          <span id="themeLabel">Dark</span>
        </button>
      </nav>
    </div>
  </header>"""


def render_footer(route: str, *, include_lang_toggle: bool = False) -> str:
    lang_control = (
        '<button class="footer-lang-btn" id="langToggle" type="button">中文界面</button>'
        if include_lang_toggle
        else ""
    )
    return f"""  <footer class="site-footer">
    <div class="wrap">
      <div class="footer-grid">
        <div class="footer-col">
          <div class="footer-brand">claimcite</div>
          <p>Deterministic, zero-LLM citation verification for researchers, students, editors, journalists, and AI workflows.</p>
        </div>
        <div class="footer-col">
          <h3>Verification tools</h3>
          <ul class="footer-links">
            <li><a href="{esc(rel_href(route, ''))}">Live Citation Checker</a></li>
            <li><a href="{esc(rel_href(route, 'tools/doi-checker/'))}">DOI Checker</a></li>
            <li><a href="{esc(rel_href(route, 'tools/chatgpt-citation-checker/'))}">ChatGPT Citation Checker</a></li>
            <li><a href="{esc(rel_href(route, 'tools/retracted-paper-checker/'))}">Retracted Paper Checker</a></li>
            <li><a href="{esc(rel_href(route, 'tools/bibtex-verifier/'))}">BibTeX Verifier</a></li>
            <li><a href="{esc(rel_href(route, 'tools/quote-verifier/'))}">Quote Verifier</a></li>
          </ul>
        </div>
        <div class="footer-col">
          <h3>Trust and comparisons</h3>
          <ul class="footer-links">
            <li><a href="{esc(rel_href(route, 'methodology/'))}">Verification Methodology</a></li>
            <li><a href="{esc(rel_href(route, 'pricing/'))}">Pricing and Pro Roadmap</a></li>
            <li><a href="{esc(rel_href(route, 'compare/claimcite-vs-scite/'))}">claimcite vs Scite</a></li>
            <li><a href="{esc(rel_href(route, 'compare/claimcite-vs-zotero/'))}">claimcite vs Zotero</a></li>
            <li><a href="{esc(rel_href(route, 'llms.txt'))}">llms.txt</a></li>
          </ul>
        </div>
        <div class="footer-col">
          <h3>Open source</h3>
          <ul class="footer-links">
            <li><a href="{esc(sc.GITHUB_URL)}" target="_blank" rel="noopener">GitHub Repository</a></li>
            <li><a href="{esc(sc.PYPI_URL)}" target="_blank" rel="noopener">PyPI Package (v{sc.VERSION})</a></li>
            <li><a href="{esc(sc.BENCHMARK_URL)}" target="_blank" rel="noopener">Offline Benchmark (30/30)</a></li>
            <li><a href="{esc(sc.SECURITY_URL)}" target="_blank" rel="noopener">Security Policy</a></li>
          </ul>
        </div>
      </div>
      <div class="footer-bottom">
        <span>claimcite v{sc.VERSION} · MIT License</span>
        <div class="footer-meta-right">
          <span>Zero backend storage · Direct queries to doi.org, Crossref, OpenAlex, and PubMed</span>
          {lang_control}
        </div>
      </div>
    </div>
  </footer>"""


def render_breadcrumbs(route: str, crumbs: list[tuple[str, str]]) -> str:
    items = []
    for idx, (label, target) in enumerate(crumbs):
        if idx == len(crumbs) - 1:
            items.append(f'<li aria-current="page">{esc(label)}</li>')
        else:
            items.append(f'<li><a href="{esc(rel_href(route, target))}">{esc(label)}</a></li>')
    return (
        '    <nav class="breadcrumb" aria-label="Breadcrumb">\n'
        f'      <ol>{"".join(items)}</ol>\n'
        "    </nav>"
    )


def render_specimen(specimen: dict) -> str:
    """Render a bespoke HTML/CSS Citation Anatomy Specimen sheet."""
    entries_html = []
    for entry in specimen["entries"]:
        state = entry["state"]
        detail_lines = "".join(
            f'<div class="specimen-detail"><strong>{esc(k)}:</strong> {esc(v)}</div>'
            for k, v in entry["details"]
        )
        entries_html.append(
            f"""        <div class="specimen-entry is-{esc(state)}">
          <div class="specimen-verdict">{esc(entry['verdict'])}</div>
          <div class="specimen-claim">{esc(entry['claim'])}</div>
          {detail_lines}
        </div>"""
        )
    return f"""      <aside class="specimen-sheet" aria-label="{esc(specimen['title'])}">
        <div class="specimen-head">
          <span class="specimen-title">{esc(specimen['title'])}</span>
          <span class="specimen-source">{esc(specimen['source'])}</span>
        </div>
        <div class="specimen-body">
{chr(10).join(entries_html)}
        </div>
      </aside>"""


def render_shell(
    *,
    origin: str,
    route: str,
    active_nav: str,
    title: str,
    description: str,
    schemas: list[dict],
    body_html: str,
    include_lang_toggle: bool = False,
    extra_script: str = "",
) -> str:
    css_href = rel_href(route, "assets/site.css")
    js_src = rel_href(route, "assets/site.js")
    canon = canonical_url(origin, route)
    og_image_url = f"{origin.rstrip('/')}/{OG_IMAGE_PATH}"
    script_tag = extra_script if extra_script else f'  <script src="{esc(js_src)}"></script>'
    body_attr = ' data-lang="en"' if include_lang_toggle else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <link rel="canonical" href="{esc(canon)}">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{esc(canon)}">
  <meta property="og:image" content="{esc(og_image_url)}">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:image:alt" content="{esc(OG_IMAGE_ALT)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{esc(title)}">
  <meta name="twitter:description" content="{esc(description)}">
  <meta name="twitter:image" content="{esc(og_image_url)}">
  <link rel="stylesheet" href="{esc(css_href)}">
{jsonld_script(schemas)}
</head>
<body{body_attr}>
{render_header(route, active_nav)}
{body_html}
{render_footer(route, include_lang_toggle=include_lang_toggle)}
{script_tag}
</body>
</html>
"""


def build_homepage(origin: str) -> str:
    """Build docs/index.html as an Editorial Verification Desk preserving 100% of the live engine."""
    route = ""
    title = "claimcite | Free Citation, DOI, Retraction & Quote Checker"
    description = (
        "Verify DOIs, PMIDs, arXiv papers, BibTeX entries, and direct quotes directly in your browser "
        "against Crossref, OpenAlex, and PubMed. Free, zero LLM."
    )
    schemas = [
        software_schema(origin, route, "claimcite Citation Checker", description),
    ]

    tool_links_html = "\n".join(
        f"""        <a class="tool-link-row" href="{esc(item['path'])}">
          <span class="tool-link-title">{esc(item['title'])}</span>
          <span class="tool-link-desc">{esc(item['summary'])}</span>
        </a>"""
        for item in sc.TOOLS_INDEX_ITEMS
    )
    sample_chars = len(DEFAULT_SAMPLE_TEXT)
    sample_lines = len(DEFAULT_SAMPLE_TEXT.splitlines())

    body_html = f"""  <main class="wrap">
    <div class="desk-opener">
      <div class="desk-opener-copy">
        <h1 id="heroTitle" data-en-text="Verify every citation before it ships" data-zh-text="发稿与交审前，核查每一条引用的真实性">Verify every citation before it ships</h1>
        <p data-en>Paste text or upload Markdown and BibTeX to verify DOIs, retractions, and quotes directly against primary scholarly registries.</p>
        <p data-zh>粘贴文稿或上传 Markdown / BibTeX，直连 doi.org、Crossref、OpenAlex 与 PubMed 核验，零后端上传，零大模型猜测。</p>
      </div>
    </div>

    <section id="workbench" class="workbench" aria-labelledby="wbHeading">
      <h2 id="wbHeading" class="sr-only">Editorial Citation Verification Desk</h2>
      <div class="desk-rail">
        <div class="preset-tabs" role="group" aria-label="Sample presets">
          <button class="seg-btn" type="button" data-preset="hallucinations" aria-pressed="true" data-en>AI draft</button>
          <button class="seg-btn" type="button" data-preset="hallucinations" aria-pressed="true" data-zh>AI 示例报告</button>
          <button class="seg-btn" type="button" data-preset="doi" aria-pressed="false" data-en>DOI list</button>
          <button class="seg-btn" type="button" data-preset="doi" aria-pressed="false" data-zh>DOI 清单</button>
          <button class="seg-btn" type="button" data-preset="retracted" aria-pressed="false" data-en>Retractions</button>
          <button class="seg-btn" type="button" data-preset="retracted" aria-pressed="false" data-zh>撤稿排查</button>
          <button class="seg-btn" type="button" data-preset="bibtex" aria-pressed="false" data-en>BibTeX</button>
          <button class="seg-btn" type="button" data-preset="bibtex" aria-pressed="false" data-zh>BibTeX</button>
          <button class="seg-btn" type="button" data-preset="pubmed" aria-pressed="false" data-en>PubMed &amp; quotes</button>
          <button class="seg-btn" type="button" data-preset="pubmed" aria-pressed="false" data-zh>PubMed 与引文</button>
        </div>
        <button class="ghost-action" id="loadSampleBtn" type="button" data-en>Try sample AI draft (3 fake citations) &#8594;</button>
        <button class="ghost-action" id="loadSampleBtnZh" type="button" data-zh>一键运行含 3 条编造引文的示例 &#8594;</button>
      </div>

      <div class="wb-grid">
        <div class="editor-pane">
          <div class="pane-head">
            <label class="pane-title" for="pgInput"><span data-en>Manuscript &amp; references</span><span data-zh>文稿与参考文献</span></label>
            <span class="field-meta" id="inputStats">{sample_chars} chars · {sample_lines} lines</span>
          </div>
          <textarea id="pgInput" spellcheck="false" autocomplete="off" aria-describedby="limitHint">{esc(DEFAULT_SAMPLE_TEXT)}</textarea>
          <div class="editor-foot">
            <div class="wb-btn-group">
              <button class="btn btn-primary" id="runCheckBtn" type="button" data-en>Verify citations</button>
              <button class="btn btn-primary" id="runCheckBtnZh" type="button" data-zh>立即核查引用</button>
              <button class="text-action" id="cancelCheckBtn" type="button" hidden data-en>Cancel</button>
              <button class="text-action" id="cancelCheckBtnZh" type="button" hidden data-zh>取消</button>
              <label class="text-action" for="fileUploadInput">
                <span data-en>Upload .md / .bib</span>
                <span data-zh>上传 .md / .bib</span>
                <input class="sr-only" id="fileUploadInput" type="file" accept=".md,.markdown,.txt,.bib,.tex">
              </label>
              <button class="text-action" id="clearInputBtn" type="button" data-en>Clear</button>
              <button class="text-action" id="clearInputBtnZh" type="button" data-zh>清空</button>
            </div>
            <span class="field-meta" id="limitHint" data-en>Direct browser lookup · up to 15 citations</span>
            <span class="field-meta" id="limitHintZh" data-zh>浏览器直连核查 · 单次最多 15 条</span>
          </div>
          <div class="privacy-foot" data-en>
            Your draft stays in this browser tab. Identifiers are checked directly via CORS against <code>doi.org</code>, Crossref, OpenAlex (including <code>10.48550/arXiv.*</code>), and PubMed with zero backend storage.
          </div>
          <div class="privacy-foot" data-zh>
            文稿全程保留在当前浏览器标签页，不经任何中转服务器。浏览器直连 <code>doi.org</code>、Crossref、OpenAlex（含 <code>10.48550/arXiv.*</code>）与 PubMed 公开接口。
          </div>
        </div>

        <div class="results-panel" aria-live="polite">
          <div class="summary-strip">
            <div class="counts" id="summaryCounts">
              <span class="c-ok" id="cntOk">0 verified</span>
              <span class="c-warn" id="cntWarn">0 warnings</span>
              <span class="c-err" id="cntErr">0 errors</span>
              <span class="c-unk" id="cntUnk">0 not checked</span>
            </div>
            <span class="field-meta" id="runState">Ready</span>
            <span class="field-meta" id="coverage">Sources checked - · Quotes compared -</span>
          </div>
          <div class="results-list" id="resultsList">
            <div class="empty-state" data-en>Select <strong>Try sample AI draft (3 fake citations)</strong> or click <strong>Verify citations</strong> to populate the verification ledger directly from scholarly registries.</div>
            <div class="empty-state" data-zh>点击上方<strong>一键运行含 3 条编造引文的示例</strong>或<strong>立即核查引用</strong>，从权威学术注册表实时生成核查台账。</div>
          </div>
        </div>
      </div>
    </section>

    <section class="section section-first" id="audience">
      <div class="section-header">
        <h2><span data-en>Deterministic verification built for researchers, editors, and AI workflows</span><span data-zh>写论文、审稿、写研究报告与校对 AI 文稿，都能直接用</span></h2>
        <p class="muted" data-en>Every verdict obeys one principle: false alarms are worse than misses. claimcite flags an Error only when an authoritative registry confirms an identifier does not exist, belongs to a different study, or has been retracted.</p>
        <p class="muted" data-zh>每一条结论都遵守确定性原则：宁漏不误报。只有在权威注册表确认编号不存在、张冠李戴或已撤稿时才报错，网络波动绝不伪造错误。</p>
      </div>
      <div class="split-3">
        <div class="feature-item">
          <h3><span data-en>Researchers and graduate students</span><span data-zh>科研作者与研究生</span></h3>
          <p data-en>Audit reference lists and BibTeX exports before journal or thesis submission to catch retracted papers, swapped coauthors, and shifted publication years.</p>
          <p data-zh>投稿或交毕业论文前快速核查参考文献与 BibTeX，拦截已撤稿论文、作者错位与年份偏差。</p>
        </div>
        <div class="feature-item">
          <h3><span data-en>Editors, journalists, and policy analysts</span><span data-zh>编辑、记者与行业研究员</span></h3>
          <p data-en>Verify quoted statistics and claims in health, science, and finance drafts directly against official PubMed and Crossref abstracts before publication.</p>
          <p data-zh>发稿前直接比对医学、财经与科普稿件中的引文原话与数据，避免引用被篡改或断章取义的句子。</p>
        </div>
        <div class="feature-item">
          <h3><span data-en>AI Deep Research and writing teams</span><span data-zh>AI 深度研究与写作团队</span></h3>
          <p data-en>Audit reports drafted by ChatGPT, Claude, or Perplexity in seconds without paying for another LLM pass that can hallucinate its own verification.</p>
          <p data-zh>几秒核查 ChatGPT、Claude 或 Perplexity 生成的参考文献，不靠大模型自审，彻底消除二次幻觉。</p>
        </div>
      </div>
    </section>

    <section class="section" id="tools">
      <div class="section-header">
        <h2><span data-en>Dedicated citation verification tools</span><span data-zh>按核查场景进入专项工具页</span></h2>
        <p class="muted" data-en>Explore focused guides, citation anatomy specimens, and pre-configured workbench presets for DOIs, AI reports, retractions, BibTeX files, and verbatim quotes.</p>
        <p class="muted" data-zh>针对 DOI、AI 报告幻觉、撤稿筛查、BibTeX 与逐字引文提供专项说明与一键预设。</p>
      </div>
      <div class="tool-directory">
{tool_links_html}
        <a class="tool-link-row" href="methodology/">
          <span class="tool-link-title"><span data-en>Deterministic Verification Methodology</span><span data-zh>确定性核查架构与 30/30 公开基准</span></span>
          <span class="tool-link-desc"><span data-en>Inspect the exact registry pipeline, 4-state verdict rules, 30/30 recorded offline benchmark, and honest scope limits.</span><span data-zh>查看完整数据源链路、四态判定规则、30/30 实录离线基准测试与明确的能力边界。</span></span>
        </a>
      </div>
    </section>

    <section class="section" id="developers">
      <div class="section-header">
        <h2><span data-en>Automate checks with CLI, MCP Server, and GitHub Action</span><span data-zh>开发者与自动化接入：CLI、MCP 服务与 GitHub Action</span></h2>
        <p class="muted" data-en>The same zero-dependency Python 3.10+ engine runs locally on unlimited documents, LaTeX projects, Git pull request diffs, and AI coding agents.</p>
        <p class="muted" data-zh>同一套零第三方依赖 Python 3.10+ 引擎支持无限篇本地批量核查、LaTeX 项目、Git PR 增量门禁与 AI 编程助手 MCP 接入。</p>
      </div>
      <div class="split-2">
        <div class="code-block">
          <div class="code-head">
            <span>CLI (Markdown, BibTeX, LaTeX, Git --diff)</span>
            <button class="copy-btn" data-copy="uv tool install claimcite&#10;claimcite check draft.md&#10;claimcite check paper.tex --format sarif&#10;claimcite check --diff origin/main" type="button">Copy</button>
          </div>
          <pre><code>uv tool install claimcite
claimcite check draft.md
claimcite check paper.tex --format sarif
claimcite check --diff origin/main</code></pre>
        </div>

        <div class="code-block">
          <div class="code-head">
            <span>stdio MCP Server (Claude Code, Cursor, VS Code)</span>
            <button class="copy-btn" data-copy='{{&#10;  "mcpServers": {{&#10;    "claimcite": {{&#10;      "command": "uvx",&#10;      "args": ["claimcite", "mcp"]&#10;    }}&#10;  }}&#10;}}' type="button">Copy</button>
          </div>
          <pre><code>{{
  "mcpServers": {{
    "claimcite": {{
      "command": "uvx",
      "args": ["claimcite", "mcp"]
    }}
  }}
}}</code></pre>
        </div>

        <div class="code-block">
          <div class="code-head">
            <span>GitHub Action (PR Diff and Inline Annotations)</span>
            <button class="copy-btn" data-copy="- uses: wasabihu/claimcite@v0.11.0&#10;  with:&#10;    files: &quot;docs/**/*.md&quot;&#10;    diff-base: origin/main&#10;    annotations: &quot;true&quot;&#10;    fail-on: error" type="button">Copy</button>
          </div>
          <pre><code>- uses: wasabihu/claimcite@v0.11.0
  with:
    files: "docs/**/*.md"
    diff-base: origin/main
    annotations: "true"
    fail-on: error</code></pre>
        </div>

        <div class="code-block">
          <div class="code-head">
            <span>pre-commit Hook (.md, .bib, .tex)</span>
            <button class="copy-btn" data-copy="repos:&#10;  - repo: https://github.com/wasabihu/claimcite&#10;    rev: v0.11.0&#10;    hooks:&#10;      - id: claimcite&#10;        args: [--no-web]" type="button">Copy</button>
          </div>
          <pre><code>repos:
  - repo: https://github.com/wasabihu/claimcite
    rev: v0.11.0
    hooks:
      - id: claimcite
        args: [--no-web]</code></pre>
        </div>
      </div>
    </section>

    <section class="section" id="compare">
      <h2><span data-en>Compare claimcite and inspect pricing</span><span data-zh>与其他工具对比与版本规划</span></h2>
      <div class="split-3">
        <div class="feature-item">
          <h3><a href="compare/claimcite-vs-scite/">claimcite vs Scite</a></h3>
          <p>See when free deterministic registry verification beats paid citation-context subscriptions, and how both fit together.</p>
        </div>
        <div class="feature-item">
          <h3><a href="compare/claimcite-vs-zotero/">claimcite vs Zotero</a></h3>
          <p>Zotero manages your reference library; claimcite audits finished drafts, BibTeX files, and quotes before submission.</p>
        </div>
        <div class="feature-item">
          <h3><a href="pricing/">Free Open Source and Upcoming Pro</a></h3>
          <p>Browser verification and local CLI stay free under MIT. Upcoming Pro adds DOCX/PDF batch uploads and signed audit certificates.</p>
        </div>
      </div>
    </section>
  </main>"""

    # Inline browser engine: preserves exact markers required by tests/test_numeric_quotes.py!
    engine_script = r"""  <script>
    (() => {
      "use strict";

      const MAX_REFS_PER_RUN = 15;
      const REQUEST_TIMEOUT_MS = 12000;
      const MAX_UPLOAD_BYTES = 2 * 1024 * 1024;

      const PRESETS = {
        hallucinations: [
          '1. Kim Y, Je Y, Giovannucci E (2019). Coffee consumption and all-cause and cause-specific mortality: a meta-analysis by potential modifiers. doi:10.1007/s10654-019-00524-3',
          '2. Smith J, Brown K (2019). Coffee consumption and all-cause and cause-specific mortality: a meta-analysis by potential modifiers. doi:10.1007/s10654-019-00524-3',
          '3. Green Tea Cohort (2021). Green tea reduces stroke risk by 40% in adults. doi:10.1016/s0140-6736(10)61388-8',
          '4. Ghost A (2022). Invented study with a synthesized DOI. doi:10.1001/jama.2022.99999',
          '5. Wakefield AJ et al. (1998). Ileal-lymphoid-nodular hyperplasia, non-specific colitis, and pervasive developmental disorder in children. doi:10.1016/s0140-6736(97)11096-0',
          '6. Vaswani A et al. (2017). Attention Is All You Need. arXiv:1706.03762'
        ].join("\n"),
        doi: [
          '1. Kim Y, Je Y, Giovannucci E (2019). Coffee consumption and all-cause and cause-specific mortality: a meta-analysis by potential modifiers. https://doi.org/10.1007/s10654-019-00524-3',
          '2. Green Tea Cohort (2021). Green tea reduces stroke risk by 40% in adults. doi:10.1016/s0140-6736(10)61388-8',
          '3. Ghost A (2022). Invented study with a synthesized DOI. doi:10.1001/jama.2022.99999',
          '4. Vaswani A et al. (2017). Attention Is All You Need. doi:10.48550/arXiv.1706.03762'
        ].join("\n"),
        retracted: [
          '1. Wakefield AJ et al. (1998). Ileal-lymphoid-nodular hyperplasia, non-specific colitis, and pervasive developmental disorder in children. doi:10.1016/s0140-6736(97)11096-0',
          '2. Kim Y, Je Y, Giovannucci E (2019). Coffee consumption and all-cause and cause-specific mortality: a meta-analysis by potential modifiers. doi:10.1007/s10654-019-00524-3'
        ].join("\n"),
        bibtex: [
          '@article{vaswani2017,',
          '  author = {Vaswani, Ashish and Shazeer, Noam},',
          '  title = {{Attention Is All You Need}},',
          '  year = {2017},',
          '  eprint = {1706.03762},',
          '  archivePrefix = {arXiv}',
          '}',
          '',
          '@article{swapped_author,',
          '  author = {Smith, John},',
          '  title = {Coffee consumption and all-cause and cause-specific mortality: a meta-analysis by potential modifiers},',
          '  year = {2019},',
          '  doi = {10.1007/s10654-019-00524-3}',
          '}',
          '',
          '@article{wakefield1998,',
          '  author = {Wakefield, AJ},',
          '  title = {Ileal-lymphoid-nodular hyperplasia, non-specific colitis, and pervasive developmental disorder in children},',
          '  year = {1998},',
          '  doi = {10.1016/s0140-6736(97)11096-0}',
          '}'
        ].join("\n"),
        pubmed: [
          'Liu C et al. (2020). Effects of combined calcium and vitamin D supplementation on osteoporosis in postmenopausal women: a systematic review and meta-analysis of randomized controlled trials: "calcium and vitamin D supplementation cured osteoporosis in all women". PMID: 33237064',
          'McNeil JJ et al. (2024). Effect of Aspirin on Disability-free Survival in the Healthy Elderly. PMID: 30221596',
          'Fabricated cohort (2024). Nonexistent PubMed entry. PMID: 99999999'
        ].join("\n")
      };

      const I18N = {
        en: {
          ok: "Verified", warning: "Needs review", error: "Error", unchecked: "Not checked",
          cntOk: (n) => `${n} verified`,
          cntWarn: (n) => n === 1 ? "1 warning" : `${n} warnings`,
          cntErr: (n) => n === 1 ? "1 error" : `${n} errors`,
          cntUnk: (n) => `${n} not checked`,
          coverage: (s, q) => `Sources checked ${s} · Quotes compared ${q}`,
          ready: "Ready",
          checking: (i, t) => `Checking ${i}/${t}...`,
          done: (ms) => `Done in ${(ms / 1000).toFixed(2)}s`,
          cancelled: "Cancelled",
          emptyInput: "Paste a paragraph, reference list, or BibTeX snippet first.",
          fileTooLarge: "File exceeds the 2 MB browser limit. Use the claimcite CLI for large manuscripts.",
          noIds: "No DOI, PMID, arXiv ID, or BibTeX identifiers found. (For unlinked title search, use the CLI or MCP.)",
          truncated: (n) => `Browser run limited to first ${MAX_REFS_PER_RUN} of ${n} citations. Use the CLI for unlimited batch checks.`,
          line: (n) => `line ${n}`,
          missing: "Identifier does not exist in registry",
          retracted: "This paper has been retracted",
          retractedBy: (d) => `This paper has been retracted (notice: doi:${d})`,
          titleMismatch: (t) => `Title does not match identifier. Registry title: ${t}`,
          titlePartial: (t) => `Title only partly matches. Registry title: ${t}`,
          yearDiff: (a, b) => `Year differs: document ${a}, registry ${b}`,
          authorDiff: (a, b) => `Author mismatch: document ${a}, registry ${b}`,
          quoteAbstract: (q) => `Found in the abstract · "${q}"`,
          quoteTitle: (q) => `Found in the title · "${q}"`,
          numberOnly: "Only the number was compared. Check the group, measure and units.",
          negationContext: "The source contains a negation just before the match or in omitted text. Read the full sentence.",
          shortTerm: "Check whether the quotation marks introduce a term or indicate a direct quote.",
          quoteMissing: (q) => `Not found in the abstract or title · "${q}"`,
          quoteUnknown: (q) => `No abstract available to check "${q}"`,
          quoteCjk: (q) => `Chinese quote cannot be compared verbatim with this abstract · "${q}"`,
          quoteEmpty: (q) => `No letters or numbers to compare in "${q}"`,
          quoteSkipped: (q) => `Source unavailable for comparison · "${q}"`,
          webSkipped: "Web link skipped in browser workbench (no proxy / SSRF). Use claimcite CLI or MCP.",
          xerjSkipped: "Local xerj:// span requires local loopback XERJ via CLI or MCP.",
          corpusSkipped: "Local corpus:// check requires CLI or MCP.",
          lookupErr: (e) => `Lookup failed (${e}); left not checked`,
          authorsLabel: (a) => `Authors: ${a}`,
          sourceLabel: (s) => `Source: ${s}`,
          docLabel: "Document",
          regLabel: "Registry",
          vFabricated: "Fabricated identifier",
          vRetracted: "Retracted paper",
          vHijacked: "Hijacked DOI",
          vAuthorMismatch: "Author mismatch",
          vYearDiff: "Year mismatch",
          vQuoteMissing: "Quote missing",
          copied: "Copied",
          themeLight: "Light",
          themeDark: "Dark"
        },
        zh: {
          ok: "已核验", warning: "需复核", error: "错误", unchecked: "未核查",
          cntOk: (n) => `通过 ${n}`,
          cntWarn: (n) => `警告 ${n}`,
          cntErr: (n) => `错误 ${n}`,
          cntUnk: (n) => `未核查 ${n}`,
          coverage: (s, q) => `出处已查 ${s} · 引文已比对 ${q}`,
          ready: "就绪",
          checking: (i, t) => `核查中 ${i}/${t}...`,
          done: (ms) => `已完成（${(ms / 1000).toFixed(2)}s）`,
          cancelled: "已取消",
          emptyInput: "请先粘贴包含引用的文本或上传 Markdown / BibTeX 文件。",
          fileTooLarge: "文件超过浏览器 2 MB 限制，请使用 claimcite CLI 核查大型文稿。",
          noIds: "未识别到 DOI、PMID、arXiv 编号或 BibTeX 条目（无编号纯标题检索请使用 CLI 或 MCP）。",
          truncated: (n) => `浏览器模式单次最多核查前 ${MAX_REFS_PER_RUN} 条（共检测到 ${n} 条），批量全量请用 CLI。`,
          line: (n) => `第 ${n} 行`,
          missing: "该编号在权威注册表中不存在",
          retracted: "该论文已被撤稿",
          retractedBy: (d) => `该论文已被撤稿（撤稿声明：doi:${d}）`,
          titleMismatch: (t) => `标题与该编号对应的文献不符。登记标题：${t}`,
          titlePartial: (t) => `标题仅部分吻合。登记标题：${t}`,
          yearDiff: (a, b) => `年份不一致：文中 ${a}，登记 ${b}`,
          authorDiff: (a, b) => `作者与登记不符：文中 ${a}，登记 ${b}`,
          quoteAbstract: (q) => `摘要中找到「${q}」`,
          quoteTitle: (q) => `标题中找到「${q}」`,
          numberOnly: "只比对了数值，请核对对象、指标和单位。",
          negationContext: "匹配片段前或省略处有否定词，请结合原句核对含义。",
          shortTerm: "请确认引号用于标注术语还是逐字引用。",
          quoteMissing: (q) => `摘要与标题中未找到「${q}」`,
          quoteUnknown: (q) => `未提供摘要，无法核对「${q}」`,
          quoteCjk: (q) => `摘要与中文引文语言不同，无法逐字核对「${q}」`,
          quoteEmpty: (q) => `「${q}」无可比对的文字或数字`,
          quoteSkipped: (q) => `未取得出处内容，无法核对「${q}」`,
          webSkipped: "浏览器零后端模式不抓取任意网页（防 SSRF），请使用 CLI 或 MCP 核查网页。",
          xerjSkipped: "本地 xerj:// 片段需通过本机 CLI 或 MCP 连接回环 XERJ 节点核查。",
          corpusSkipped: "本地 corpus:// 语料核验需使用 CLI 或 MCP。",
          lookupErr: (e) => `请求失败（${e}），保持未核查`,
          authorsLabel: (a) => `登记作者：${a}`,
          sourceLabel: (s) => `数据来源：${s}`,
          docLabel: "文稿声称",
          regLabel: "权威登记",
          vFabricated: "编造编号",
          vRetracted: "已撤稿论文",
          vHijacked: "DOI 劫持",
          vAuthorMismatch: "作者不符",
          vYearDiff: "年份不符",
          vQuoteMissing: "引文未命中",
          copied: "已复制",
          themeLight: "浅色",
          themeDark: "深色"
        }
      };

      const el = {
        input: document.getElementById("pgInput"),
        stats: document.getElementById("inputStats"),
        list: document.getElementById("resultsList"),
        runState: document.getElementById("runState"),
        cntOk: document.getElementById("cntOk"),
        cntWarn: document.getElementById("cntWarn"),
        cntErr: document.getElementById("cntErr"),
        cntUnk: document.getElementById("cntUnk"),
        coverage: document.getElementById("coverage"),
        runEn: document.getElementById("runCheckBtn"),
        runZh: document.getElementById("runCheckBtnZh"),
        sampleEn: document.getElementById("loadSampleBtn"),
        sampleZh: document.getElementById("loadSampleBtnZh"),
        fileInput: document.getElementById("fileUploadInput"),
        cancelEn: document.getElementById("cancelCheckBtn"),
        cancelZh: document.getElementById("cancelCheckBtnZh"),
        clearEn: document.getElementById("clearInputBtn"),
        clearZh: document.getElementById("clearInputBtnZh"),
        langBtn: document.getElementById("langToggle"),
        themeBtn: document.getElementById("themeToggle"),
        themeLabel: document.getElementById("themeLabel")
      };

      let currentFindings = [];
      let detected = { sources: 0, quotes: 0 };
      let currentBanner = null;
      let activeAbort = null;
      let lastElapsedMs = null;

      function lang() {
        return document.body.getAttribute("data-lang") === "zh" ? "zh" : "en";
      }
      function T() {
        return I18N[lang()];
      }

      /* Theme toggle */
      function effectiveTheme() {
        const explicit = document.documentElement.getAttribute("data-theme");
        if (explicit === "dark" || explicit === "light") return explicit;
        return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
      }
      function updateThemeBtn() {
        const isDark = effectiveTheme() === "dark";
        const label = isDark ? T().themeLight : T().themeDark;
        if (el.themeLabel) el.themeLabel.textContent = label;
        else el.themeBtn.textContent = label;
      }
      el.themeBtn.addEventListener("click", () => {
        const next = effectiveTheme() === "dark" ? "light" : "dark";
        document.documentElement.setAttribute("data-theme", next);
        try { sessionStorage.setItem("claimcite-theme", next); } catch (_) {}
        updateThemeBtn();
      });
      try {
        const savedTheme = sessionStorage.getItem("claimcite-theme");
        if (savedTheme === "dark" || savedTheme === "light") {
          document.documentElement.setAttribute("data-theme", savedTheme);
        }
      } catch (_) {}

      /* Language toggle (footer) */
      if (el.langBtn) {
        el.langBtn.addEventListener("click", () => {
          const next = lang() === "en" ? "zh" : "en";
          document.body.setAttribute("data-lang", next);
          el.langBtn.textContent = next === "en" ? "中文界面" : "English";
          const h1 = document.getElementById("heroTitle");
          if (h1) {
            const txt = h1.getAttribute(next === "zh" ? "data-zh-text" : "data-en-text");
            if (txt) h1.textContent = txt;
          }
          updateThemeBtn();
          updateInputStats();
          renderResults();
          if (!activeAbort) {
            el.runState.textContent = lastElapsedMs != null ? T().done(lastElapsedMs) : T().ready;
          }
        });
      }

      /* Copy buttons */
      document.querySelectorAll(".copy-btn").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const text = btn.getAttribute("data-copy");
          if (!text) return;
          try {
            await navigator.clipboard.writeText(text);
            const prev = btn.textContent;
            btn.textContent = T().copied;
            setTimeout(() => { btn.textContent = prev; }, 1400);
          } catch (_) {}
        });
      });

      /* Presets */
      function selectPreset(name) {
        if (!PRESETS[name]) return;
        activePresetName = name;
        el.input.value = PRESETS[name];
        document.querySelectorAll(".seg-btn").forEach((b) => {
          b.setAttribute("aria-pressed", String(b.getAttribute("data-preset") === name));
        });
        inputChanged();
      }
      document.querySelectorAll(".seg-btn").forEach((btn) => {
        btn.addEventListener("click", () => selectPreset(btn.getAttribute("data-preset")));
      });

      /* Local client-side file upload (.md / .txt / .bib / .tex) */
      if (el.fileInput) {
        el.fileInput.addEventListener("change", () => {
          const file = el.fileInput.files && el.fileInput.files[0];
          if (!file) return;
          if (file.size > MAX_UPLOAD_BYTES) {
            resetResults();
            currentBanner = { isError: true, text: () => T().fileTooLarge };
            renderResults();
            el.fileInput.value = "";
            return;
          }
          const reader = new FileReader();
          reader.onload = () => {
            activePresetName = "upload";
            el.input.value = String(reader.result || "");
            document.querySelectorAll(".seg-btn").forEach((b) => b.setAttribute("aria-pressed", "false"));
            inputChanged();
            el.fileInput.value = "";
          };
          reader.readAsText(file);
        });
      }

      function updateInputStats() {
        const text = el.input.value;
        const lines = text ? text.split(/\r?\n/).length : 0;
        el.stats.textContent = lang() === "zh"
          ? `${text.length} 字 · ${lines} 行`
          : `${text.length} chars · ${lines} lines`;
      }
      function inputChanged() {
        updateInputStats();
        if (!detected.sources && !currentBanner && el.coverage.textContent) return;
        if (activeAbort) activeAbort.abort();
        resetResults();
        el.runState.textContent = T().ready;
        renderResults();
      }
      el.input.addEventListener("input", inputChanged);

      /* Text normalization & conservative matching */
      const CJK_RE = /[\u3400-\u9fff]/;
      const RETRACTED_PREFIX_RE = /^(?:\[?\s*retracted(?:\s+article)?\s*\]?\s*[:\u2014\u2013-]\s*|retracted\s*:\s*)/i;
      const STOP_WORDS = new Set([
        "see", "in", "the", "for", "from", "with", "and", "or", "by", "of", "to", "on", "at",
        "study", "trial", "report", "guideline", "review", "analysis", "cohort", "green", "tea",
        "invented", "fabricated", "ghost", "paper", "article", "journal", "who", "cdc", "fda",
        "lancet", "nature", "science", "jama", "bmj", "nejm", "editors", "group", "team"
      ]);

      function normWords(s) {
        return String(s || "")
          .normalize("NFKC")
          .toLowerCase()
          .replace(/[\u2010-\u2015\u2212]/g, "-")
          .replace(/[^\p{L}\p{N}]+/gu, " ")
          .trim();
      }
      // Keep numbers intact at quote boundaries, as in claimcite.text.letters.
      const numberPattern = /(?:[<>≤≥≠≪≫≈≃≅≲≳~∼] *)?(?:± *|(?<![\p{L}\p{N}_%‰])(?<![\p{Nd}%‰] )[-+] *)?(?:(?:[1-9]\p{Nd}{0,2}(?:(?:,\p{Nd}{3})+|(?: \p{Nd}{3})+)(?!\p{Nd})|\p{Nd}+)(?:\.\p{Nd}+)?|\.\p{Nd}+)(?: *[%‰])?(?:[+-](?![\p{L}\p{N}_]| *[-+]? *\.?\p{Nd}))?/u;
      const numericQuote = new RegExp("^(?:" + numberPattern.source + "|\\p{Nd}+ *: *\\p{Nd}+)$", "u");
      const quoteTokens = new RegExp("(" + numberPattern.source + ")|[\\p{L}\\p{Nl}\\p{No}]+|/|(?<=\\p{Nd}) *: *(?=\\p{Nd})|(?<=[\\p{Nd}%‰]) *- *(?=[-+±]? *\\.?\\p{Nd})", "gu");
      const wordLetter = c => c <= "\u052f" && /\p{L}/u.test(c);
      const splitsWord = (s, i) => i > 0 && i < s.length && wordLetter(s[i - 1]) && wordLetter(s[i]);
      const negationInGap = /\b(?:no|not|non|never|neither|nor|without|cannot|(?:is|are|was|were|do|does|did|has|have|had|ca|could|wo|would|should|must|need|might)n t)\b/;
      const negationBefore = new RegExp(negationInGap.source + " ?$");
      function quoteTypography(s) {
        return String(s || "").normalize("NFKC")
          .replace(/·/g, ".").replace(/×/g, "x").replace(/[\u2010-\u2015\u2212]/g, "-")
          .replace(/\s+/g, " ").trim();
      }
      function normLetters(s) {
        const text = quoteTypography(s).replace(/<=/g, "≤").replace(/>=/g, "≥").replace(/!=/g, "≠");
        let key = "";
        let numberEnd = -1;
        for (const match of text.matchAll(quoteTokens)) {
          const part = match[0].trim(), number = match[1];
          if (key && wordLetter(key[key.length - 1]) && wordLetter(part[0])) key += " ";
          if (number) {
            key += "|" + number.replace(/[ ,]/g, "") + "|";
            numberEnd = match.index + number.length;
          } else if (numberEnd >= 0 && match.index <= numberEnd + 1 && /^[mM](?:g|m|[lL]|s|mol|A|W|Hz|Pa|J|V)$/.test(part)) {
            key += part[0] + part.slice(1).toLowerCase();
          } else {
            key += part.toLowerCase();
          }
        }
        return key.replace(/^\/+|\/+$/g, "");
      }
      function foldName(s) {
        return String(s || "")
          .normalize("NFKD")
          .replace(/[\u0300-\u036f]/g, "")
          .toLowerCase()
          .replace(/ß/g, "ss")
          .replace(/ø/g, "o")
          .replace(/['’`]/g, "")
          .replace(/[^\p{L}\p{N}\s-]/gu, " ")
          .replace(/\s+/g, " ")
          .trim();
      }
      function surnameTokens(raw) {
        const tokens = new Set();
        if (!raw || !raw.trim()) return tokens;
        const hasComma = raw.includes(",");
        const base = foldName(hasComma ? raw.split(",")[0] : raw);
        if (!base) return tokens;
        const parts = base.split(" ").filter((p) => p && !["jr", "sr", "ii", "iii", "iv"].includes(p));
        if (!parts.length) return tokens;
        if (parts.length === 1) {
          tokens.add(parts[0]);
        } else if (hasComma) {
          tokens.add(parts.join(" "));
          tokens.add(parts[parts.length - 1]);
        } else {
          tokens.add(parts[parts.length - 1]);
          if (parts.length === 2 && parts[1].length <= 3 && parts[0].length >= 2) {
            tokens.add(parts[0]);
          }
          if (parts.length >= 4) {
            parts.forEach((p) => { if (p.length >= 3 && !["the", "of", "and"].includes(p)) tokens.add(p); });
          }
        }
        [...tokens].forEach((t) => {
          if (t.includes("-")) {
            tokens.add(t.replace(/-/g, ""));
            t.split("-").forEach((p) => { if (p.length >= 2) tokens.add(p); });
          }
        });
        return new Set([...tokens].filter((t) => t.length >= 2));
      }
      function compareAuthors(stated, actual) {
        if (!stated || !stated.length) return "not_stated";
        if (!actual || !actual.length) return "unknown";
        if (stated.every((a) => CJK_RE.test(a)) && !actual.some((a) => CJK_RE.test(a))) {
          return "not_comparable";
        }
        const sSet = new Set();
        stated.forEach((a) => surnameTokens(a).forEach((t) => sSet.add(t)));
        const aSet = new Set();
        actual.forEach((a) => surnameTokens(a).forEach((t) => aSet.add(t)));
        if (!sSet.size || !aSet.size) return "unknown";
        for (const t of sSet) {
          if (aSet.has(t)) return "match";
        }
        return "mismatch";
      }

      function tokenSimilarity(a, b) {
        const wa = normWords(a).split(" ").filter(Boolean);
        const wb = normWords(b).split(" ").filter(Boolean);
        if (!wa.length || !wb.length) return 0;
        const sa = normWords(a);
        const sb = normWords(b);
        if (sa === sb) return 1;
        if (sa.length > 20 && (sb.includes(sa) || sa.includes(sb))) return 0.95;
        const setB = new Set(wb);
        let hits = 0;
        wa.forEach((w) => { if (setB.has(w)) hits += 1; });
        return (2 * hits) / (wa.length + wb.length);
      }
      function compareTitles(stated, actual) {
        if (!stated) return "not_stated";
        if (!actual) return "unknown";
        if (CJK_RE.test(stated) && !CJK_RE.test(actual)) return "not_comparable";
        const r = tokenSimilarity(stated, actual);
        if (r >= 0.85) return "match";
        if (r >= 0.55) return "partial";
        return "mismatch";
      }
      function matchQuote(quote, haystack) {
        if (!haystack || (CJK_RE.test(quote) && !CJK_RE.test(haystack))) return { found: null };
        const hay = normLetters(haystack);
        const parts = quote.split(/\s*(?:…+|\.\.\.+)\s*/).map(normLetters).filter(Boolean);
        if (!parts.length) return { found: null };
        let cursor = 0, negation = false;
        for (const part of parts) {
          let start = hay.indexOf(part, cursor);
          while (start >= 0 && (splitsWord(hay, start) || splitsWord(hay, start + part.length))) {
            start = hay.indexOf(part, start + 1);
          }
          if (start < 0) return { found: false };
          if (cursor) {
            if (negationInGap.test(hay.slice(cursor, start))) negation = true;
          } else if (negationBefore.test(hay.slice(0, start))) {
            negation = true;
          }
          cursor = start + part.length;
        }
        return { found: true, negation };
      }
      function quoteFound(quote, haystack) {
        return matchQuote(quote, haystack).found;
      }

      /* Extraction: BibTeX (O(n) scanner) & Markdown/Plain text */
      function cleanLatex(raw) {
        return String(raw || "")
          .replace(/\{\\"\{?o\}?\}/g, "ö").replace(/\{\\"\{?u\}?\}/g, "ü").replace(/\{\\"\{?a\}?\}/g, "ä")
          .replace(/\{\\'\{?e\}?\}/g, "é").replace(/\\&/g, "&")
          .replace(/[{}]/g, "")
          .replace(/\s+/g, " ")
          .trim();
      }
      function parseBibRefs(text) {
        const refs = [];
        const n = text.length;
        let i = 0;
        let lineno = 1;
        function adv(k) {
          const end = Math.min(n, i + k);
          for (let j = i; j < end; j++) if (text[j] === "\n") lineno++;
          i = end;
        }
        function skipWs() {
          while (i < n && /\s/.test(text[i])) adv(1);
        }
        function readBraced() {
          if (text[i] !== "{") return "";
          adv(1);
          const start = i;
          let depth = 1;
          while (i < n && depth > 0) {
            if (text[i] === "\\" && i + 1 < n) { adv(2); continue; }
            if (text[i] === "{") { depth++; if (depth > 64) { adv(1); return text.slice(start, i - 1); } }
            else if (text[i] === "}") { depth--; if (depth === 0) { const v = text.slice(start, i); adv(1); return v; } }
            adv(1);
          }
          return text.slice(start, i);
        }
        function readQuoted() {
          if (text[i] !== '"') return "";
          adv(1);
          const start = i;
          let depth = 0;
          while (i < n) {
            if (text[i] === "\\" && i + 1 < n) { adv(2); continue; }
            if (text[i] === "{") depth = Math.min(depth + 1, 64);
            else if (text[i] === "}" && depth > 0) depth--;
            else if (text[i] === '"' && depth === 0) { const v = text.slice(start, i); adv(1); return v; }
            adv(1);
          }
          return text.slice(start, i);
        }
        function skipBalanced(openCh, closeCh) {
          let depth = 1;
          while (i < n && depth > 0) {
            if (text[i] === "\\" && i + 1 < n) { adv(2); continue; }
            if (text[i] === openCh) depth = Math.min(depth + 1, 64);
            else if (text[i] === closeCh) depth--;
            adv(1);
          }
        }
        while (i < n) {
          const at = text.indexOf("@", i);
          if (at === -1) break;
          const lineStart = text.lastIndexOf("\n", at) + 1;
          const pct = text.indexOf("%", lineStart);
          if (pct !== -1 && pct < at) {
            const nl = text.indexOf("\n", at);
            adv(nl === -1 ? n - i : nl + 1 - i);
            continue;
          }
          adv(at - i);
          const entryLine = lineno;
          adv(1);
          const tStart = i;
          while (i < n && /[a-zA-Z]/.test(text[i])) adv(1);
          const etype = text.slice(tStart, i).toLowerCase();
          skipWs();
          if (!etype || i >= n || (text[i] !== "{" && text[i] !== "(")) continue;
          const open = text[i];
          const close = open === "{" ? "}" : ")";
          adv(1);
          if (etype === "comment" || etype === "preamble" || etype === "string") {
            skipBalanced(open, close);
            continue;
          }
          skipWs();
          const kStart = i;
          while (i < n && text[i] !== "," && text[i] !== close && !/\s/.test(text[i])) adv(1);
          const key = text.slice(kStart, i).trim();
          skipWs();
          const fields = {};
          if (i < n && text[i] === ",") {
            adv(1);
            while (i < n) {
              skipWs();
              if (i >= n || text[i] === close) { if (i < n) adv(1); break; }
              const fStart = i;
              while (i < n && text[i] !== "=" && text[i] !== "," && text[i] !== close && !/\s/.test(text[i])) adv(1);
              const fname = text.slice(fStart, i).toLowerCase();
              skipWs();
              if (i < n && text[i] === "=") {
                adv(1);
                skipWs();
                let val = "";
                if (text[i] === "{") val = readBraced();
                else if (text[i] === '"') val = readQuoted();
                else {
                  const vStart = i;
                  while (i < n && text[i] !== "," && text[i] !== close) adv(1);
                  val = text.slice(vStart, i).trim();
                }
                if (fname) fields[fname] = val;
              } else if (!fname) {
                adv(1);
              }
              skipWs();
              if (i < n && text[i] === ",") adv(1);
            }
          }
          const title = cleanLatex(fields.title || "") || null;
          const yMatch = (fields.year || fields.date || "").match(/(?:1[89]|20)\d{2}/);
          const year = yMatch ? Number(yMatch[0]) : null;
          const authors = (fields.author || "")
            .split(/\s+and\s+/i)
            .map(cleanLatex)
            .filter((a) => a && a.toLowerCase() !== "others");
          const rawDoi = cleanLatex(fields.doi || "");
          const doiM = rawDoi.match(/(10\.\d{4,9}\/[^\s<>"]+)/i);
          const rawEprint = cleanLatex(fields.eprint || "");
          const rawPmid = cleanLatex(fields.pmid || "");
          if (doiM) {
            refs.push({ kind: "doi", id: cleanId(doiM[1]).toLowerCase(), line: entryLine, title, year, authors, quotes: [], label: key });
          } else if (rawEprint && /^(?:\d{4}\.\d{4,5}|[a-z-]+\/\d{7})(?:v\d+)?$/i.test(rawEprint)) {
            refs.push({ kind: "arxiv", id: rawEprint.replace(/v\d+$/i, "").toLowerCase(), line: entryLine, title, year, authors, quotes: [], label: key });
          } else if (/^\d{1,9}$/.test(rawPmid)) {
            refs.push({ kind: "pmid", id: rawPmid, line: entryLine, title, year, authors, quotes: [], label: key });
          }
        }
        return refs;
      }

      function cleanId(raw) {
        let s = String(raw || "");
        while (true) {
          let next = s.replace(/[.,;:!?*]+$/, "");
          for (const [cl, op] of [[")", "("], ["]", "["], ["}", "{"]]) {
            while (next.endsWith(cl) && next.split(cl).length > next.split(op).length) {
              next = next.slice(0, -1).replace(/[.,;:!?*]+$/, "");
            }
          }
          if (next === s) return s;
          s = next;
        }
      }

      function extractAuthorsBeforeYear(seg, yearIdx) {
        const prefix = seg.slice(0, yearIdx).trim();
        if (!prefix) return [];
        const parts = prefix.split(/[。！？!?；;:\n]|(?:\.\s+)/);
        let tail = parts[parts.length - 1].replace(/^\s*(?:\d{1,3}[.)]|[-*+]|\[[^\]]+\])\s*/, "").trim();
        if (!tail || tail.length > 160 || /["“”「」()[\]{}<>/@0-9]/.test(tail)) return [];
        const hasEtAl = /(?:,\s*|\s+)(?:et\s+al\.?|等)\s*$/i.test(tail);
        if (hasEtAl) tail = tail.replace(/(?:,\s*|\s+)(?:et\s+al\.?|等)\s*$/i, "").trim();
        const items = tail.replace(/\s*(?:&|\band\b)\s*/g, ", ").split(/\s*[,;、]\s*/).filter(Boolean);
        const authors = [];
        for (const item of items) {
          const m = item.match(/^((?:(?:van|von|de|del|di|du|la|le)\s+)?[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]{1,28})\s+[A-Z]\.?(?:\s*[A-Z]\.?){0,3}$/);
          const sm = hasEtAl ? item.match(/^((?:(?:van|von|de|del|di|du|la|le)\s+)?[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]{1,28})$/) : null;
          const sur = m ? m[1] : (sm ? sm[1] : null);
          if (!sur || STOP_WORDS.has(sur.toLowerCase())) return [];
          if (!authors.includes(sur)) authors.push(sur);
        }
        return authors;
      }

      function extractTextRefs(text) {
        if (/^\s*(?:%[^\n]*\n|\s)*@[a-zA-Z]+\s*[{(]/.test(text.slice(0, 4096))) {
          return parseBibRefs(text);
        }
        const refs = [];
        let fenced = false;
        const lines = text.split(/\r?\n/);
        // Ignore a closed YAML header, preserving the line numbers used in results.
        if (lines[0].replace(/^\uFEFF/, "").trimEnd() === "---") {
          let hasField = false;
          for (let i = 1; i < lines.length; i++) {
            const line = lines[i].trimEnd();
            if (line === "---" || line === "...") {
              if (hasField) lines.fill("", 0, i + 1);
              break;
            }
            if (/^[\p{L}\p{N}_.-]+:(?:\s|$)/u.test(line)) hasField = true;
            else if (line && !/^(?:[ \t#]|- )/.test(line)) break;
          }
        }
        const DOI_G = /(?:https?:\/\/(?:dx\.)?doi\.org\/|\bdoi:\s*)?\b(10\.\d{4,9}\/[^\s<>'"\u0080-\uffff]+)/gi;
        const PMID_G = /\bPMID:?\s*(\d{1,9})\b|https?:\/\/pubmed\.ncbi\.nlm\.nih\.gov\/(\d{1,9})\/?/gi;
        const ARXIV_G = /(?:\barxiv:\s*|https?:\/\/(?:export\.)?arxiv\.org\/(?:abs|pdf|html)\/)(\d{4}\.\d{4,5}(?:v\d+)?)/gi;
        const XERJ_G = /\bxerj:\/\/[^\s<>'"\u0080-\uffff]+/gi;
        const CORPUS_G = /\bcorpus:\/\/[^\s<>'"\u0080-\uffff]+/gi;
        const URL_G = /https?:\/\/[^\s<>'"\u0080-\uffff]+/gi;

        lines.forEach((rawLine, idx) => {
          const lineno = idx + 1;
          if (/^\s*(```|~~~)/.test(rawLine)) { fenced = !fenced; return; }
          if (fenced || !rawLine.trim()) return;
          const line = rawLine.replace(/`[^`]*`/g, (m) => " ".repeat(m.length));
          const hits = [];
          const overlaps = (s, e) => hits.some((h) => (h.s <= s && s < h.e) || (s <= h.s && h.s < e));

          for (const m of line.matchAll(XERJ_G)) {
            hits.push({ s: m.index, e: m.index + m[0].length, kind: "xerj", id: cleanId(m[0]) });
          }
          for (const m of line.matchAll(CORPUS_G)) {
            if (!overlaps(m.index, m.index + m[0].length)) {
              hits.push({ s: m.index, e: m.index + m[0].length, kind: "corpus", id: cleanId(m[0]) });
            }
          }
          for (const m of line.matchAll(DOI_G)) {
            if (!overlaps(m.index, m.index + m[0].length)) {
              hits.push({ s: m.index, e: m.index + m[0].length, kind: "doi", id: cleanId(m[1]).toLowerCase() });
            }
          }
          for (const m of line.matchAll(PMID_G)) {
            if (!overlaps(m.index, m.index + m[0].length)) {
              hits.push({ s: m.index, e: m.index + m[0].length, kind: "pmid", id: m[1] || m[2] });
            }
          }
          for (const m of line.matchAll(ARXIV_G)) {
            if (!overlaps(m.index, m.index + m[0].length)) {
              hits.push({ s: m.index, e: m.index + m[0].length, kind: "arxiv", id: m[1].replace(/v\d+$/i, "").toLowerCase() });
            }
          }
          for (const m of line.matchAll(URL_G)) {
            if (!overlaps(m.index, m.index + m[0].length)) {
              hits.push({ s: m.index, e: m.index + m[0].length, kind: "url", id: cleanId(m[0]) });
            }
          }
          hits.sort((a, b) => a.s - b.s);
          let prevEnd = 0;
          hits.forEach((h) => {
            const seg = line.slice(prevEnd, h.s);
            const yM = seg.match(/\((\d{4})[a-z]?\)/);
            const year = yM ? Number(yM[1]) : null;
            const tM = seg.match(/\(\d{4}[^)]*\)\.\s*(.+?)(?:\.\s|\.?\s*$|[：:]\s*[「“"])/);
            let title = tM ? tM[1].trim().replace(/\.$/, "") : null;
            const quotes = [];
            for (const m of seg.matchAll(/「(.+?)」|“(.+?)”|"([^"]*)"/g)) {
              const q = (m[1] || m[2] || m[3]).trim();
              if (m[3] !== undefined && m[3].length < 4 && !numericQuote.test(quoteTypography(q))) continue;
              quotes.push(q);
            }
            if (title && quotes.some((q) => title === q || title.includes(q))) title = null;
            const authors = yM ? extractAuthorsBeforeYear(seg, yM.index) : [];
            refs.push({ kind: h.kind, id: h.id, line: lineno, year, title, authors, quotes, label: null });
            prevEnd = h.e;
          });
        });
        return refs;
      }

      /* Live CORS Registry Lookups (Zero Backend) */
      async function fetchWithTimeout(url, signal) {
        if (signal?.aborted) throw signal.reason;
        const ctrl = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), REQUEST_TIMEOUT_MS);
        const onOuterAbort = () => ctrl.abort();
        if (signal) signal.addEventListener("abort", onOuterAbort, { once: true });
        try {
          return await fetch(url, { signal: ctrl.signal });
        } finally {
          clearTimeout(timer);
          if (signal) signal.removeEventListener("abort", onOuterAbort);
        }
      }

      function stripHtmlTags(s) {
        if (!s) return null;
        return String(s).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim() || null;
      }

      function reconstructOpenAlexAbstract(inv) {
        if (!inv || typeof inv !== "object") return null;
        const pairs = [];
        for (const [tok, positions] of Object.entries(inv)) {
          if (!Array.isArray(positions)) continue;
          for (const pos of positions) {
            if (typeof pos === "number" && pos >= 0) pairs.push([pos, tok]);
          }
        }
        if (!pairs.length) return null;
        pairs.sort((a, b) => a[0] - b[0]);
        return pairs.map((p) => p[1]).join(" ");
      }

      async function lookupOpenAlex(doi, signal) {
        const url = `https://api.openalex.org/works/https://doi.org/${encodeURIComponent(doi)}?select=id,doi,title,publication_year,is_retracted,abstract_inverted_index,authorships`;
        const resp = await fetchWithTimeout(url, signal);
        if (resp.status === 404) return null;
        if (!resp.ok) throw new Error(`OpenAlex HTTP ${resp.status}`);
        const d = await resp.json();
        const authors = (d.authorships || [])
          .slice(0, 50)
          .map((a) => a && a.author && a.author.display_name)
          .filter(Boolean);
        return {
          source: "OpenAlex",
          title: stripHtmlTags(d.title),
          year: d.publication_year || null,
          years: d.publication_year ? [d.publication_year] : [],
          authors,
          abstract: reconstructOpenAlexAbstract(d.abstract_inverted_index),
          retracted: Boolean(d.is_retracted),
          retractionDoi: null
        };
      }

      async function lookupCrossref(doi, signal) {
        const url = `https://api.crossref.org/works/${encodeURIComponent(doi)}`;
        const resp = await fetchWithTimeout(url, signal);
        if (resp.status === 404) return null;
        if (!resp.ok) throw new Error(`Crossref HTTP ${resp.status}`);
        const msg = (await resp.json()).message || {};
        const years = [];
        for (const k of ["issued", "published-print", "published-online", "published"]) {
          const y = msg[k] && msg[k]["date-parts"] && msg[k]["date-parts"][0] && msg[k]["date-parts"][0][0];
          if (y && !years.includes(y)) years.push(y);
        }
        let retracted = false;
        let retractionDoi = null;
        for (const u of msg["updated-by"] || []) {
          if (String(u.type || "").toLowerCase() === "retraction") {
            retracted = true;
            retractionDoi = (u.DOI || u.doi || "").toLowerCase() || retractionDoi;
          }
        }
        const rel = (msg.relation && msg.relation["is-retracted-by"]) || [];
        for (const r of rel) {
          retracted = true;
          const id = String(r.id || r.DOI || "").toLowerCase();
          if (id.startsWith("10.")) retractionDoi = id;
        }
        const authors = (msg.author || [])
          .slice(0, 50)
          .map((a) => a && (a.family || a.name))
          .filter(Boolean);
        return {
          source: "Crossref",
          title: stripHtmlTags((msg.title && msg.title[0]) || null),
          year: years[0] || null,
          years,
          authors,
          abstract: stripHtmlTags(msg.abstract || null),
          retracted,
          retractionDoi
        };
      }

      async function lookupDoi(doi, signal) {
        // 1. Authoritative existence check via doi.org handle API
        const hResp = await fetchWithTimeout(`https://doi.org/api/handles/${encodeURIComponent(doi)}`, signal);
        if (hResp.status === 404) return null;
        if (!hResp.ok) throw new Error(`doi.org HTTP ${hResp.status}`);
        const handle = await hResp.json();
        if (handle.responseCode !== 1) return null;

        // 2. Metadata via Crossref, enriched or fallen back via OpenAlex
        let rec = null;
        try { rec = await lookupCrossref(doi, signal); } catch (_) {}
        if (!rec || !rec.abstract) {
          try {
            const oa = await lookupOpenAlex(doi, signal);
            if (oa) {
              if (!rec) rec = oa;
              else {
                rec.abstract = rec.abstract || oa.abstract;
                rec.retracted = rec.retracted || oa.retracted;
                if (!rec.authors.length) rec.authors = oa.authors;
                if (oa.year && !rec.years.includes(oa.year)) rec.years.push(oa.year);
              }
            }
          } catch (_) {}
        }
        return rec || { source: "doi.org", title: null, year: null, years: [], authors: [], abstract: null, retracted: false, retractionDoi: null };
      }

      async function lookupPmid(pmid, signal) {
        const url = `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=${encodeURIComponent(pmid)}&retmode=xml`;
        const resp = await fetchWithTimeout(url, signal);
        if (!resp.ok) throw new Error(`PubMed HTTP ${resp.status}`);
        const xmlText = await resp.text();
        const doc = new DOMParser().parseFromString(xmlText, "application/xml");
        if (doc.querySelector("parsererror") || doc.querySelector("ERROR")) {
          throw new Error("PubMed XML error");
        }
        const art = doc.querySelector("PubmedArticle");
        if (!art) {
          const book = doc.querySelector("PubmedBookArticle > BookDocument");
          if (!book) return null;
          const title = (book.querySelector("ArticleTitle")?.textContent || book.querySelector("Book > BookTitle")?.textContent || "").replace(/\s+/g, " ").trim() || null;
          const years = [];
          for (const sel of ["Book > PubDate > Year", "ContributionDate > Year", "DateRevised > Year"]) {
            const y = book.querySelector(sel)?.textContent?.trim();
            if (y && /^\d{4}$/.test(y) && !years.includes(Number(y))) years.push(Number(y));
          }
          const authors = [...book.querySelectorAll("AuthorList > Author")]
            .slice(0, 50)
            .map((a) => a.querySelector("LastName")?.textContent?.trim() || a.querySelector("CollectiveName")?.textContent?.trim())
            .filter(Boolean);
          const abstract = [...book.querySelectorAll("AbstractText")].map((n) => n.textContent.trim()).filter(Boolean).join(" ") || null;
          const pubTypes = [...book.querySelectorAll("PublicationType")].map((n) => n.textContent.trim());
          return {
            source: "PubMed",
            title,
            year: years[0] || null,
            years,
            authors,
            abstract,
            retracted: pubTypes.includes("Retracted Publication"),
            retractionDoi: null,
            pubTypes
          };
        }
        const title = (art.querySelector("Article > ArticleTitle")?.textContent || "").replace(/\s+/g, " ").trim() || null;
        const years = [];
        for (const sel of ["JournalIssue > PubDate > Year", "ArticleDate > Year"]) {
          const y = art.querySelector(sel)?.textContent?.trim();
          if (y && /^\d{4}$/.test(y) && !years.includes(Number(y))) years.push(Number(y));
        }
        const authors = [...art.querySelectorAll("Article > AuthorList > Author")]
          .slice(0, 50)
          .map((a) => a.querySelector("LastName")?.textContent?.trim() || a.querySelector("CollectiveName")?.textContent?.trim())
          .filter(Boolean);
        const abstract = [...art.querySelectorAll("AbstractText")].map((n) => n.textContent.trim()).filter(Boolean).join(" ") || null;
        const pubTypes = [...art.querySelectorAll("PublicationType")].map((n) => n.textContent.trim());
        const retracted = pubTypes.includes("Retracted Publication");
        return {
          source: "PubMed",
          title,
          year: years[0] || null,
          years,
          authors,
          abstract,
          retracted,
          retractionDoi: null,
          pubTypes
        };
      }

      async function verifyRef(ref, signal, lookups) {
        if (ref.kind === "url") {
          return { ref, status: "unchecked", record: null, notes: [{ type: "info", key: "webSkipped" }] };
        }
        if (ref.kind === "xerj") {
          return { ref, status: "unchecked", record: null, notes: [{ type: "info", key: "xerjSkipped" }] };
        }
        if (ref.kind === "corpus") {
          return { ref, status: "unchecked", record: null, notes: [{ type: "info", key: "corpusSkipped" }] };
        }
        let record = null;
        try {
          // Reuse the registry response, never the verdict for a particular quote.
          const id = ref.kind === "arxiv" ? `10.48550/arxiv.${ref.id}` : ref.id;
          const key = ref.kind === "pmid" ? `pmid:${id}` : `doi:${id}`;
          if (!lookups.has(key)) {
            lookups.set(key, ref.kind === "pmid" ? lookupPmid(id, signal) : lookupDoi(id, signal));
          }
          record = await lookups.get(key);
        } catch (err) {
          if (err && err.name === "AbortError") throw err;
          return { ref, status: "unchecked", record: null, notes: [{ type: "info", key: "lookupErr", arg: err.message || "network error" }] };
        }

        if (!record) {
          return { ref, status: "error", record: null, notes: [{ type: "bad", key: "missing" }] };
        }

        const notes = [];
        let status = "ok";

        if (record.retracted) {
          status = "error";
          notes.push(record.retractionDoi
            ? { type: "bad", key: "retractedBy", arg: record.retractionDoi }
            : { type: "bad", key: "retracted" });
        }

        let tMatch = compareTitles(ref.title, record.title);
        if (record.retracted && record.title && (tMatch === "partial" || tMatch === "mismatch")) {
          const stripped = record.title.replace(RETRACTED_PREFIX_RE, "").trim();
          if (stripped && stripped !== record.title) tMatch = compareTitles(ref.title, stripped);
        }
        if (tMatch === "mismatch") {
          status = "error";
          notes.push({ type: "bad", key: "titleMismatch", arg: record.title });
        } else if (tMatch === "partial") {
          if (status === "ok") status = "warning";
          notes.push({ type: "warn", key: "titlePartial", arg: record.title });
        }

        if (ref.year && record.years && record.years.length) {
          const okYear = record.years.some((y) => Math.abs(ref.year - y) <= 1);
          if (!okYear) {
            if (status === "ok") status = "warning";
            notes.push({ type: "warn", key: "yearDiff", a: ref.year, b: record.year });
          }
        }

        const aMatch = compareAuthors(ref.authors, record.authors);
        if (aMatch === "mismatch") {
          if (status === "ok") status = "warning";
          const sa = ref.authors.slice(0, 3).join(", ");
          const ra = record.authors.slice(0, 3).join(", ");
          notes.push({ type: "warn", key: "authorDiff", a: sa, b: ra });
        }

        for (const q of ref.quotes || []) {
          const match = matchQuote(q, record.abstract);
          const inAbstract = match.found;
          const titleMatch = inAbstract !== true && matchQuote(q, record.title);
          const inTitle = titleMatch && titleMatch.found === true;
          let key;
          if (inAbstract === true) key = "quoteAbstract";
          else if (inTitle) key = "quoteTitle";
          else if (inAbstract === false) key = "quoteMissing";
          else if (!normLetters(q)) key = "quoteEmpty";
          else key = record.abstract ? "quoteCjk" : "quoteUnknown";
          const missing = key === "quoteMissing";
          if (missing && status === "ok") status = "warning";
          const negation = inTitle ? titleMatch.negation : match.negation;
          notes.push({ type: missing ? "warn" : "info", key, arg: q, compared: inAbstract !== null || inTitle, negation });
        }

        return { ref, status, record, notes };
      }

      /* Safe DOM rendering (zero innerHTML on external or user data) */
      function formatNote(n) {
        const t = T();
        if (n.key === "yearDiff" || n.key === "authorDiff") return t[n.key](n.a, n.b);
        if (n.negation) return t[n.key](n.arg) + " · " + t.negationContext;
        if ((n.key === "quoteAbstract" || n.key === "quoteTitle") && numericQuote.test(quoteTypography(n.arg))) {
          return `${t[n.key](n.arg)} · ${t.numberOnly}`;
        }
        if (n.key === "quoteMissing" && /^[A-Za-z][A-Za-z'’-]*(?:\s+[A-Za-z][A-Za-z'’-]*)?$/.test(n.arg)) {
          return t[n.key](n.arg) + " · " + t.shortTerm;
        }
        if (typeof t[n.key] === "function") return t[n.key](n.arg);
        return t[n.key] || "";
      }

      function ratio(checked, total) {
        if (!total) return "-";
        return `${checked}/${total} (${Math.round(1000 * checked / total) / 10}%)`;
      }

      /* Privacy-respecting GA4 (production hosts only, GPC/DNT respected, zero PII) */
      const GA_MEASUREMENT_ID = "G-XSC4JX5QQJ";
      let activePresetName = "hallucinations";
      function initAnalytics() {
        const host = window.location.hostname;
        if (
          !host ||
          host === "localhost" ||
          host === "127.0.0.1" ||
          host === "::1" ||
          host.endsWith(".local") ||
          window.location.protocol === "file:"
        ) {
          return;
        }
        if (navigator.globalPrivacyControl === true || navigator.doNotTrack === "1") {
          return;
        }
        if (document.querySelector('script[data-claimcite-ga="1"]')) return;
        window.dataLayer = window.dataLayer || [];
        window.gtag = function gtag() {
          window.dataLayer.push(arguments);
        };
        window.gtag("js", new Date());
        window.gtag("config", GA_MEASUREMENT_ID, { anonymize_ip: true });
        const s = document.createElement("script");
        s.async = true;
        s.dataset.claimciteGa = "1";
        s.src = `https://www.googletagmanager.com/gtag/js?id=${GA_MEASUREMENT_ID}`;
        document.head.appendChild(s);
      }

      function inferToolType(text, batch) {
        if (/^\s*(?:%[^\n]*\n|\s)*@[a-zA-Z]+\s*[{(]/.test(text.slice(0, 4096))) return "bibtex";
        const kinds = new Set(batch.map((r) => r.kind));
        if (kinds.size === 1) return [...kinds][0];
        if (activePresetName) return activePresetName;
        return "mixed";
      }

      function trackVerify(toolType, itemCount) {
        if (typeof window.gtag !== "function") return;
        window.gtag("event", "claimcite_verify", {
          tool_type: String(toolType || "mixed"),
          item_count: Number(itemCount || 0)
        });
      }

      function editorialVerdictLabel(f, t) {
        if (f.status === "ok") return t.ok;
        if (f.status === "unchecked") return t.unchecked;
        const keys = new Set(f.notes.map((n) => n.key));
        if (keys.has("missing")) return t.vFabricated;
        if (keys.has("retracted") || keys.has("retractedBy")) return t.vRetracted;
        if (keys.has("titleMismatch")) return t.vHijacked;
        if (keys.has("authorDiff")) return t.vAuthorMismatch;
        if (keys.has("yearDiff")) return t.vYearDiff;
        if (keys.has("quoteMissing")) return t.vQuoteMissing;
        return t[f.status];
      }

      function buildDiffRows(f, t) {
        const rows = [];
        for (const n of f.notes) {
          if (n.key === "authorDiff") {
            rows.push({ kind: "warn", doc: n.a, reg: n.b });
          } else if (n.key === "yearDiff") {
            rows.push({ kind: "warn", doc: String(n.a), reg: String(n.b) });
          } else if (n.key === "titleMismatch" && f.ref.title && f.record && f.record.title) {
            rows.push({ kind: "bad", doc: f.ref.title, reg: f.record.title });
          }
        }
        return rows;
      }

      function renderResults() {
        const t = T();
        const counts = { ok: 0, warning: 0, error: 0, unchecked: 0 };
        currentFindings.forEach((f) => { counts[f.status] = (counts[f.status] || 0) + 1; });

        el.cntOk.textContent = t.cntOk(counts.ok);
        el.cntWarn.textContent = t.cntWarn(counts.warning);
        el.cntErr.textContent = t.cntErr(counts.error);
        el.cntUnk.textContent = t.cntUnk(counts.unchecked);
        const compared = currentFindings.reduce((n, f) => n + f.notes.filter((note) => note.compared).length, 0);
        el.coverage.textContent = t.coverage(
          ratio(currentFindings.length - counts.unchecked, detected.sources), ratio(compared, detected.quotes)
        );

        el.list.textContent = "";
        if (currentBanner) {
          const b = document.createElement("div");
          b.className = "status-banner" + (currentBanner.isError ? " is-error" : "");
          b.textContent = currentBanner.text();
          el.list.appendChild(b);
        }

        if (!currentFindings.length) {
          if (!currentBanner) {
            const empty = document.createElement("div");
            empty.className = "empty-state";
            if (activeAbort) {
              empty.textContent = lang() === "zh"
                ? "正在直连 doi.org、Crossref、OpenAlex 与 PubMed 核验..."
                : "Querying doi.org, Crossref, OpenAlex, and PubMed...";
            } else {
              empty.textContent = lang() === "zh"
                ? "点击上方「一键运行含 3 条编造引文的示例」或「立即核查引用」，生成权威核查台账。"
                : "Select Try sample AI draft (3 fake citations) or click Verify citations to populate the verification ledger directly from scholarly registries.";
            }
            el.list.appendChild(empty);
          }
          return;
        }

        for (const f of currentFindings) {
          const row = document.createElement("div");
          row.className = `finding-row s-${f.status}`;

          const top = document.createElement("div");
          top.className = "finding-top";

          const verdictWord = document.createElement("span");
          verdictWord.className = `verdict-word v-${f.status}`;
          verdictWord.textContent = editorialVerdictLabel(f, t);
          top.appendChild(verdictWord);

          const lineSpan = document.createElement("span");
          lineSpan.className = "finding-line";
          lineSpan.textContent = t.line(f.ref.line) + (f.ref.label ? ` · ${f.ref.label}` : "");
          top.appendChild(lineSpan);

          const idCode = document.createElement("code");
          idCode.className = "finding-id";
          idCode.textContent = (f.ref.kind === "xerj" || f.ref.kind === "corpus") ? f.ref.id : `${f.ref.kind}:${f.ref.id}`;
          top.appendChild(idCode);
          row.appendChild(top);

          if (f.record && f.record.title) {
            const titleDiv = document.createElement("div");
            titleDiv.className = "finding-title";
            titleDiv.textContent = `${f.record.title} (${f.record.year || "?"})`;
            row.appendChild(titleDiv);
          }

          if (f.record) {
            const metaParts = [t.sourceLabel(f.record.source)];
            if (f.record.authors && f.record.authors.length) {
              const preview = f.record.authors.slice(0, 3).join(", ") + (f.record.authors.length > 3 ? " et al." : "");
              metaParts.push(t.authorsLabel(preview));
            }
            const metaDiv = document.createElement("div");
            metaDiv.className = "finding-meta";
            metaDiv.textContent = metaParts.join(" · ");
            row.appendChild(metaDiv);
          }

          const diffRows = buildDiffRows(f, t);
          if (diffRows.length) {
            const diffBox = document.createElement("div");
            diffBox.className = "finding-diff";
            for (const d of diffRows) {
              const docLine = document.createElement("div");
              docLine.className = "diff-line";
              const dk = document.createElement("span");
              dk.className = "diff-key";
              dk.textContent = t.docLabel;
              const dv = document.createElement("span");
              dv.className = d.kind === "bad" ? "diff-val-bad" : "diff-val-warn";
              dv.textContent = d.doc;
              docLine.appendChild(dk);
              docLine.appendChild(dv);
              diffBox.appendChild(docLine);

              const regLine = document.createElement("div");
              regLine.className = "diff-line";
              const rk = document.createElement("span");
              rk.className = "diff-key";
              rk.textContent = t.regLabel;
              const rv = document.createElement("span");
              rv.className = "diff-val-truth";
              rv.textContent = d.reg;
              regLine.appendChild(rk);
              regLine.appendChild(rv);
              diffBox.appendChild(regLine);
            }
            row.appendChild(diffBox);
          }

          const notes = f.record ? f.notes : f.notes.concat(
            f.ref.quotes.map((q) => ({ type: "info", key: "quoteSkipped", arg: q }))
          );
          const remainingNotes = notes.filter((n) => {
            if (n.key === "authorDiff" || n.key === "yearDiff") return false;
            if (n.key === "titleMismatch" && f.ref.title && f.record && f.record.title) return false;
            return true;
          });
          if (remainingNotes.length) {
            const ul = document.createElement("ul");
            ul.className = "finding-notes";
            for (const n of remainingNotes) {
              const li = document.createElement("li");
              if (n.type === "bad") li.className = "is-bad";
              else if (n.type === "warn") li.className = "is-warn";
              li.textContent = formatNote(n);
              ul.appendChild(li);
            }
            row.appendChild(ul);
          }
          el.list.appendChild(row);
        }
      }

      function setRunning(running) {
        el.runEn.disabled = running;
        el.runZh.disabled = running;
        el.sampleEn.disabled = running;
        el.sampleZh.disabled = running;
        el.cancelEn.hidden = !running;
        el.cancelZh.hidden = !running;
      }

      function resetResults() {
        currentFindings = [];
        detected = { sources: 0, quotes: 0 };
        currentBanner = null;
        lastElapsedMs = null;
      }

      async function runCheck() {
        const text = el.input.value;
        resetResults();
        if (!text.trim()) {
          currentBanner = { isError: true, text: () => T().emptyInput };
          el.runState.textContent = T().ready;
          renderResults();
          return;
        }

        const extracted = extractTextRefs(text);
        if (!extracted.length) {
          currentBanner = { isError: false, text: () => T().noIds };
          el.runState.textContent = T().ready;
          renderResults();
          return;
        }

        const totalDetected = extracted.length;
        detected = { sources: totalDetected, quotes: extracted.reduce((n, ref) => n + ref.quotes.length, 0) };
        const batch = extracted.slice(0, MAX_REFS_PER_RUN);
        trackVerify(inferToolType(text, batch), batch.length);
        if (totalDetected > MAX_REFS_PER_RUN) {
          currentBanner = { isError: false, text: () => T().truncated(totalDetected) };
        }

        if (activeAbort) activeAbort.abort();
        activeAbort = new AbortController();
        const signal = activeAbort.signal;
        const lookups = new Map();
        setRunning(true);
        renderResults();
        const t0 = performance.now();

        try {
          const ordered = new Array(batch.length);
          let nextIdx = 0;
          let completed = 0;
          el.runState.textContent = T().checking(1, batch.length);

          async function worker() {
            while (nextIdx < batch.length) {
              const idx = nextIdx++;
              const finding = await verifyRef(batch[idx], signal, lookups);
              if (signal.aborted) throw signal.reason;
              ordered[idx] = finding;
              completed += 1;
              currentFindings = ordered.filter(Boolean);
              el.runState.textContent = T().checking(Math.min(completed + 1, batch.length), batch.length);
              renderResults();
            }
          }

          const pool = Array.from({ length: Math.min(3, batch.length) }, () => worker());
          await Promise.all(pool);
          lastElapsedMs = performance.now() - t0;
          el.runState.textContent = T().done(lastElapsedMs);
        } catch (err) {
          if (signal.aborted || err?.name === "AbortError") {
            el.runState.textContent = detected.sources ? T().cancelled : T().ready;
          } else {
            currentBanner = { isError: true, text: () => T().lookupErr(err?.message || "error") };
            renderResults();
          }
        } finally {
          activeAbort = null;
          setRunning(false);
        }
      }

      [el.runEn, el.runZh].forEach((b) => b.addEventListener("click", runCheck));
      [el.sampleEn, el.sampleZh].forEach((b) => b.addEventListener("click", () => {
        selectPreset("hallucinations");
        runCheck();
      }));
      [el.cancelEn, el.cancelZh].forEach((b) => b.addEventListener("click", () => { if (activeAbort) activeAbort.abort(); }));
      [el.clearEn, el.clearZh].forEach((b) => b.addEventListener("click", () => {
        el.input.value = "";
        inputChanged();
        el.input.focus();
      }));

      /* Initialize preset from URL query parameter (?preset=...) without triggering initial CLS */
      const params = new URLSearchParams(window.location.search);
      const requestedPreset = params.get("preset");
      if (requestedPreset && PRESETS[requestedPreset]) {
        selectPreset(requestedPreset);
      } else {
        activePresetName = "hallucinations";
        updateInputStats();
      }
      updateThemeBtn();
      initAnalytics();
      if (params.get("autorun") === "1") {
        runCheck();
      }
    })();
  </script>"""

    return render_shell(
        origin=origin,
        route=route,
        active_nav="home",
        title=title,
        description=description,
        schemas=schemas,
        body_html=body_html,
        include_lang_toggle=True,
        extra_script=engine_script,
    )


def build_methodology(origin: str) -> str:
    route = "methodology/"
    title = "Deterministic Citation Verification Methodology | claimcite"
    description = (
        "See how claimcite verifies DOIs, PMIDs, arXiv IDs, retractions, and quotes with zero LLM calls, "
        "4-state verdicts, and a 30/30 recorded benchmark."
    )
    crumbs = [("Home", ""), ("Methodology", route)]
    schemas = [
        article_schema(origin, route, "Deterministic Citation Verification Methodology", description),
        breadcrumb_schema(origin, crumbs),
    ]
    specimen = {
        "title": "Deterministic pipeline and benchmark proof",
        "source": "30/30 recorded fixtures",
        "entries": [
            {
                "state": "ok",
                "verdict": "Step 1: Registry resolution",
                "claim": "doi.org Handle API, Crossref, OpenAlex, NCBI PubMed, arXiv",
                "details": [
                    ("Rule", "Zero LLM calls; structured HTTP responses only"),
                ],
            },
            {
                "state": "warn",
                "verdict": "Step 2: Conservative metadata diff",
                "claim": "Fuzzy title, diacritic-safe surnames, 1-year window, verbatim quotes",
                "details": [
                    ("Rule", "Uncertain or timed-out lookups stay Not checked (0 false errors)"),
                ],
            },
            {
                "state": "ok",
                "verdict": "Step 3: Open recorded benchmark",
                "claim": "30/30 real API fixture cases and 408 automated unit tests",
                "details": [
                    ("Coverage", "12 ok, 8 warnings, 9 errors, 1 not checked; 0 false errors"),
                ],
            },
        ],
    }
    body_html = f"""  <main class="wrap">
{render_breadcrumbs(route, crumbs)}
    <div class="editorial-hero">
      <div class="editorial-hero-copy">
        <h1>Deterministic zero-LLM citation verification architecture</h1>
        <p>claimcite never asks a language model whether a citation looks real. Every verdict is computed directly from primary scholarly registry records and reproducible text matching rules.</p>
        <div class="editorial-hero-cta">
          <a class="btn btn-primary" href="../?preset=hallucinations#workbench">Inspect live verification desk</a>
          <span class="cta-caption">Open source under MIT · 30/30 recorded offline benchmark</span>
        </div>
      </div>
{render_specimen(specimen)}
    </div>

    <section class="section section-first">
      <div class="section-header">
        <h2>Primary registries and lookup sequence</h2>
        <p class="muted">Rather than relying on cached third-party summaries, claimcite queries official scholarly infrastructure in a fixed, auditable order.</p>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Identifier or input</th>
              <th>Primary registry source</th>
              <th>Fields verified</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>DOI (<code>10.xxxx/...</code>)</td>
              <td>doi.org Handle API, Crossref REST API, OpenAlex Works API</td>
              <td>Registration existence, title, publication year, author surnames, retraction relations, abstract</td>
            </tr>
            <tr>
              <td>PubMed ID (<code>PMID</code>)</td>
              <td>NCBI E-utilities XML (articles and Bookshelf)</td>
              <td>Record existence, title, print and online dates, authors, publication types, Retracted Publication flag, abstract</td>
            </tr>
            <tr>
              <td>arXiv eprint (<code>arXiv:YYMM.NNNNN</code>)</td>
              <td>arXiv Atom API (CLI) and OpenAlex DataCite DOI <code>10.48550/arXiv.*</code> (browser)</td>
              <td>Preprint existence, title, authors, year, and abstract text</td>
            </tr>
            <tr>
              <td>Verbatim quotes in prose</td>
              <td>Registry abstract plus PubMed Central and Europe PMC JATS full text (CLI)</td>
              <td>Exact word and number sequence with word-boundary guards and negation-context detection</td>
            </tr>
            <tr>
              <td>Unlinked references and LaTeX (CLI)</td>
              <td>Crossref and PubMed title search; local relative <code>.bib</code> files</td>
              <td>Title resolution, dangling <code>\\cite</code> or <code>[n]</code> markers, uncited bibliography entries</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="section">
      <div class="section-header">
        <h2>Four-state verdict model built to prevent false alarms</h2>
        <p class="muted">A core engineering rule inside claimcite is that false alarms erode trust faster than missed warnings. Network hiccups never produce a fake existence error.</p>
      </div>
      <div class="split-2">
        <div class="feature-item">
          <h3>Verified (OK)</h3>
          <p>The identifier resolved in an authoritative registry, the stated title, year (within a 1-year print vs online window), and author surname matched, no retraction flag was present, and any quoted passage appeared in the source.</p>
        </div>
        <div class="feature-item">
          <h3>Warning (needs human review)</h3>
          <p>The paper exists, but metadata drifted (wrong author surname, year off by two or more years, partial title match) or a quoted phrase was not found in the abstract and may sit in the paywalled body text.</p>
        </div>
        <div class="feature-item">
          <h3>Error (definite problem)</h3>
          <p>Reserved strictly for registry-confirmed defects: a nonexistent DOI or PMID, a hijacked DOI whose official title belongs to a completely different paper, a confirmed retraction, or a dangling citation key.</p>
        </div>
        <div class="feature-item">
          <h3>Not checked (transparent boundary)</h3>
          <p>Reported whenever a registry request timed out, a source lacked an abstract, a cross-language quote could not be matched word for word, or a browser-only run skipped arbitrary external URLs to avoid SSRF.</p>
        </div>
      </div>
    </section>

    <section class="section">
      <h2>Reproducible benchmark and open verification evidence</h2>
      <p class="section-intro">claimcite ships with an open-source 30-case offline benchmark (<code>benchmarks/cases.jsonl</code>) backed exclusively by real recorded API responses in <code>tests/fixtures/</code>, alongside 408 automated unit tests.</p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Expected verdict</th>
              <th>Benchmark cases</th>
              <th>Verified edge cases</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>OK</td>
              <td>12</td>
              <td>Valid DOI, PMID, arXiv, DataCite DOI, OpenAlex abstract enrichment, retraction notice itself (not falsely flagged), PMC open-access full-text quote, valid BibTeX entry</td>
            </tr>
            <tr>
              <td>Warning</td>
              <td>8</td>
              <td>Wrong stated year, swapped author on a real DOI, missing abstract quote, invented unlinked reference, dead 404 web link, quote inside HTML script tag, fabricated PMC quote, swapped BibTeX author</td>
            </tr>
            <tr>
              <td>Error</td>
              <td>9</td>
              <td>Fabricated DOI, fake PMID, fake arXiv ID, hijacked DOI with mismatched title, retracted paper via PubMed, retracted paper via Crossref, retracted BibTeX entry, dangling body marker, uncited footnote</td>
            </tr>
            <tr>
              <td>Not checked</td>
              <td>1</td>
              <td>Book citation with publisher and ISBN outside scholarly DOI/PMID registries</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="section">
      <h2>Honest scope and security boundaries</h2>
      <div class="callout">
        <p><strong>What claimcite does not claim to do:</strong> It does not score unquoted paraphrases or judge whether a peer-reviewed study is scientifically sound. It proves whether sources exist, match what your text says about them, remain unretracted, and contain your quoted words.</p>
      </div>
      <ul>
        <li>Zero runtime dependencies in Python 3.10+ and zero server-side manuscript storage in the browser workbench.</li>
        <li>Browser mode queries public scholarly CORS APIs directly and leaves arbitrary web links unchecked rather than operating an open proxy.</li>
        <li>CLI and MCP enforce SSRF guards, 30-day SQLite WAL caching for public registry responses only, and <code>O_NOFOLLOW</code> path confinement.</li>
      </ul>
    </section>
  </main>"""

    return render_shell(
        origin=origin,
        route=route,
        active_nav="methodology",
        title=title,
        description=description,
        schemas=schemas,
        body_html=body_html,
    )


def build_pricing(origin: str) -> str:
    route = "pricing/"
    title = "Pricing: Free Checker, $19 Thesis Pass & Teams | claimcite"
    description = (
        "Use claimcite free forever via browser, MIT CLI, MCP, or GitHub Action. "
        "Upgrade with a $19 30-day Thesis Pass, $49 5-seat Lab Pack, or Apify Cloud."
    )
    crumbs = [("Home", ""), ("Pricing", route)]
    schemas = [
        article_schema(origin, route, "claimcite Pricing: Free Open Source, $19 Thesis Pass & $49 Team Pack", description),
        pricing_schema(origin),
        breadcrumb_schema(origin, crumbs),
    ]
    specimen = {
        "title": "Plan summary at a glance",
        "source": "MIT Open Source + One-Time Passes + Apify Cloud",
        "entries": [
            {
                "state": "ok",
                "verdict": "Free Open Source ($0 forever)",
                "claim": "Browser workbench (15 citations/run), unlimited Python CLI, stdio MCP server, and GitHub Action",
                "details": [
                    ("Included", "DOI, PMID, arXiv, BibTeX, LaTeX, retractions, PMC quotes, JSON bundles"),
                ],
            },
            {
                "state": "ok",
                "verdict": "30-Day Thesis & Submission Pass ($19 one-time)",
                "claim": "Zero-subscription manuscript pass for 50–500+ citations with formal PDF & JSON verification certificates",
                "details": [
                    ("Guarantee", "One-time payment via Creem (or instant Apify Cloud pay-per-use) · 14-day refund policy"),
                ],
            },
            {
                "state": "ok",
                "verdict": "Lab & Editorial 5-Seat Pack ($49 one-time)",
                "claim": "Multi-author batch verification & archival audit receipts for labs, peer reviewers, and newsrooms",
                "details": [
                    ("Includes", "5 seats for 90 days · Tax invoice via Creem · Priority onboarding support"),
                ],
            },
        ],
    }
    apify_url = "https://apify.com/schematic_boletus_5iu/claimcite-citation-verifier"
    thesis_mailto = (
        "mailto:wasabi.net@gmail.com?subject=claimcite%2030-Day%20Thesis%20Pass%20(%2419)"
        "&body=Hi%20claimcite%2C%0A%0AI%20would%20like%20to%20unlock%20the%20%2419%2030-Day%20Thesis%20%26%20Submission%20Pass.%0AFormat%20(DOCX%2FPDF%2FLaTeX)%3A%20%0AApprox.%20reference%20count%3A%20"
    )
    team_mailto = (
        "mailto:wasabi.net@gmail.com?subject=claimcite%20Lab%20%26%20Editorial%205-Seat%20Pack%20(%2449)"
        "&body=Hi%20claimcite%2C%0A%0AWe%20would%20like%20the%20%2449%20Lab%20%26%20Editorial%205-Seat%20Pack.%0AOrganization%3A%20%0ATeam%20size%3A%20"
    )
    body_html = f"""  <main class="wrap">
{render_breadcrumbs(route, crumbs)}
    <div class="editorial-hero">
      <div class="editorial-hero-copy">
        <h1>$0 open-source citation verification, plus one-time passes for full manuscripts</h1>
        <p><strong>Direct answer:</strong> Individual checks in your browser (up to 15 citations per run) and unlimited local runs through the MIT-licensed CLI, MCP server, and GitHub Action are free forever. Need turnkey cloud batch runs or formal audit certificates? Use our pay-per-use Apify Cloud Actor today ($0.005/event) or pick a one-time $19 Thesis Pass / $49 5-Seat Lab Pack with zero recurring subscription.</p>
        <div class="editorial-hero-cta">
          <a class="btn btn-primary" href="../?preset=hallucinations#workbench">Use free checker now</a>
          <a class="btn" href="{esc(apify_url)}" target="_blank" rel="noopener">Run Cloud Batch on Apify →</a>
        </div>
      </div>
{render_specimen(specimen)}
    </div>

    <section class="section section-first">
      <h2>Choose the workflow that matches how you publish</h2>
      <div class="tier-grid tier-grid-3">
        <div class="tier-panel">
          <h3>Free Open Source</h3>
          <div class="tier-price">$0 <span class="muted" style="font-size:0.48em;font-family:var(--font-sans);">forever · MIT</span></div>
          <p class="muted">Instant browser checks, unlimited local manuscripts, and developer automation with no account.</p>
          <ul>
            <li>Live zero-backend browser checker (up to 15 citations per run, no login)</li>
            <li>Unlimited local Markdown, plain text, BibTeX, and LaTeX checks via Python CLI</li>
            <li>Full PubMed, Crossref, OpenAlex, arXiv, PMC open-access full text, and quote checks</li>
            <li>stdio MCP server for Claude Code, Cursor, and VS Code</li>
            <li>GitHub Action with PR diff mode, inline annotations, and SARIF 2.1.0 output</li>
          </ul>
          <a class="btn" href="../?preset=hallucinations#workbench">Open live checker</a>
        </div>

        <div class="tier-panel tier-panel-accent">
          <h3>30-Day Thesis &amp; Submission Pass</h3>
          <div class="tier-price">$19 <span class="muted" style="font-size:0.48em;font-family:var(--font-sans);">one-time · Most Popular</span></div>
          <p class="muted">Built for graduate students, journal authors, and medical writers verifying full manuscripts before submission with zero recurring billing.</p>
          <ul>
            <li>Batch verification for <strong>50 to 500+ references</strong> per manuscript (.docx, .pdf, .tex, .bib)</li>
            <li>Unlinked reference title &amp; author resolution when DOIs are missing</li>
            <li>Exportable <strong>PDF &amp; canonical JSON verification certificates</strong> for peer review and compliance</li>
            <li>30-day unlimited re-checks while revising your manuscript</li>
            <li>Backed by a straightforward <strong>14-day refund guarantee</strong></li>
          </ul>
          <a class="btn btn-primary" data-creem-tier="thesis" href="{esc(thesis_mailto)}">Get 30-Day Thesis Pass ($19) →</a>
        </div>

        <div class="tier-panel">
          <h3>Lab &amp; Editorial 5-Seat Pack</h3>
          <div class="tier-price">$49 <span class="muted" style="font-size:0.48em;font-family:var(--font-sans);">one-time · 5 seats / 90 days</span></div>
          <p class="muted">For research labs, journal editorial desks, and consulting teams auditing client or multi-author deliverables.</p>
          <ul>
            <li><strong>5 team seats</strong> with 90-day full batch access (500+ citations per manuscript)</li>
            <li>Archival signed JSON + printable PDF audit receipts for every submission</li>
            <li>Standby Cloud MCP &amp; API batch onboarding (or self-hosted CI/CD setup guide)</li>
            <li>Consolidated institutional receipt &amp; invoice via Creem</li>
            <li>Priority email support within 1 business day</li>
          </ul>
          <a class="btn" data-creem-tier="team" href="{esc(team_mailto)}">Order 5-Seat Lab Pack ($49) →</a>
        </div>
      </div>
      <p class="muted" style="margin-top:18px;">Need immediate automated API/MCP batch runs right now? Our official cloud Actor is live on <a href="{esc(apify_url)}" target="_blank" rel="noopener">Apify Store (Pay-Per-Event from $0.005)</a> with built-in billing and zero setup.</p>
    </section>

    <section class="section">
      <h2>Feature breakdown across Free, Thesis Pass, and Lab Pack</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Capability</th>
              <th>Free Browser</th>
              <th>Free CLI / MCP</th>
              <th>Thesis Pass ($19) &amp; Lab Pack ($49)</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>DOI, PMID, arXiv, and BibTeX verification</td>
              <td>Up to 15 per run</td>
              <td>Unlimited</td>
              <td>500+ per manuscript</td>
            </tr>
            <tr>
              <td>Retraction screening (PubMed, Crossref, OpenAlex)</td>
              <td>Included</td>
              <td>Included</td>
              <td>Included</td>
            </tr>
            <tr>
              <td>Unlinked title search (citations without DOI)</td>
              <td>Use CLI</td>
              <td>Included</td>
              <td>Included</td>
            </tr>
            <tr>
              <td>DOCX and PDF manuscript upload</td>
              <td>Plain text / .md / .bib</td>
              <td>Markdown / .bib / .tex</td>
              <td>Native .docx, .pdf &amp; .tex archives</td>
            </tr>
            <tr>
              <td>Tamper-evident audit report export</td>
              <td>Live view</td>
              <td>JSON bundle (<code>--bundle</code>)</td>
              <td>Signed PDF + canonical JSON certificate</td>
            </tr>
            <tr>
              <td>Cloud pay-per-use API / Standby MCP</td>
              <td>Not included</td>
              <td>Local stdio MCP</td>
              <td><a href="{esc(apify_url)}" target="_blank" rel="noopener">Live on Apify Store</a> + Team onboarding</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </main>"""

    return render_shell(
        origin=origin,
        route=route,
        active_nav="pricing",
        title=title,
        description=description,
        schemas=schemas,
        body_html=body_html,
    )


def build_tools_hub(origin: str) -> str:
    route = "tools/"
    title = "Citation Verification Tools: DOI, AI & BibTeX | claimcite"
    description = (
        "Explore free zero-backend verification tools for DOIs, ChatGPT Deep Research reports, "
        "retracted papers, BibTeX files, and verbatim quotes online."
    )
    crumbs = [("Home", ""), ("Tools", route)]
    schemas = [
        article_schema(origin, route, "claimcite Citation Verification Tools", description),
        breadcrumb_schema(origin, crumbs),
    ]
    specimen = {
        "title": "Five verification modes, one deterministic engine",
        "source": "Zero backend",
        "entries": [
            {
                "state": "err",
                "verdict": "DOI & AI Hallucinations",
                "claim": "Catch nonexistent handles and hijacked DOIs grafted onto unrelated claims",
                "details": [("Registries", "doi.org Handle API, Crossref, OpenAlex")],
            },
            {
                "state": "warn",
                "verdict": "Retractions, BibTeX & Direct Quotes",
                "claim": "Screen .bib files, retraction flags, and verbatim abstract quotations",
                "details": [("Registries", "PubMed XML, Crossref updated-by, PMC open access")],
            },
        ],
    }
    cards = "\n".join(
        f"""        <a class="tool-link-row" href="{esc(item['slug'])}/">
          <span class="tool-link-title">{esc(item['title'])}</span>
          <span class="tool-link-desc">{esc(item['summary'])}</span>
        </a>"""
        for item in sc.TOOLS_INDEX_ITEMS
    )
    body_html = f"""  <main class="wrap">
{render_breadcrumbs(route, crumbs)}
    <div class="editorial-hero">
      <div class="editorial-hero-copy">
        <h1>Citation verification tools for every research format</h1>
        <p>Every tool runs on the same deterministic engine backed by doi.org, Crossref, OpenAlex, and PubMed. Pick the workflow tailored to your manuscript.</p>
        <div class="editorial-hero-cta">
          <a class="btn btn-primary" href="../?preset=hallucinations#workbench">Open full verification desk</a>
          <span class="cta-caption">Pre-loaded with a sample AI draft containing 3 fabricated citations</span>
        </div>
      </div>
{render_specimen(specimen)}
    </div>

    <section class="section section-first">
      <h2>Five focused verification entry points</h2>
      <div class="tool-directory">
{cards}
      </div>
    </section>
  </main>"""

    return render_shell(
        origin=origin,
        route=route,
        active_nav="tools",
        title=title,
        description=description,
        schemas=schemas,
        body_html=body_html,
    )


def build_tool_page(origin: str, page: dict) -> str:
    route = page["route"]
    schemas = [
        software_schema(origin, route, page["title"].split(" | ")[0], page["description"]),
        breadcrumb_schema(origin, page["breadcrumbs"]),
    ]

    sections_html = []
    for idx, sec in enumerate(page["sections"]):
        cls = "section section-first" if idx == 0 else "section"
        inner = [f"      <h2>{esc(sec['heading'])}</h2>"]
        for p in sec.get("paragraphs", []):
            inner.append(f"      <p>{esc(p)}</p>")
        if "items" in sec:
            grid_items = "\n".join(
                f"""        <div class="feature-item">
          <h3>{esc(h)}</h3>
          <p>{esc(d)}</p>
        </div>"""
                for h, d in sec["items"]
            )
            inner.append(f'      <div class="split-2">\n{grid_items}\n      </div>')
        sections_html.append(f'    <section class="{cls}">\n' + "\n".join(inner) + "\n    </section>")

    related_html = "\n".join(
        f'        <li><a href="{esc(rel_href(route, r_path))}">{esc(r_label)}</a></li>'
        for r_path, r_label in page["related"]
    )
    launch_href = f"{rel_href(route, '')}?preset={page['preset']}#workbench"

    body_html = f"""  <main class="wrap">
{render_breadcrumbs(route, page['breadcrumbs'])}
    <div class="editorial-hero">
      <div class="editorial-hero-copy">
        <h1>{esc(page['h1'])}</h1>
        <p>{esc(page['lead'])}</p>
        <div class="editorial-hero-cta">
          <a class="btn btn-primary" href="{esc(launch_href)}">{esc(page['cta_label'])}</a>
          <span class="cta-caption">{esc(page['cta_note'])}</span>
        </div>
      </div>
{render_specimen(page['specimen'])}
    </div>

{chr(10).join(sections_html)}

    <section class="section">
      <h2>Example input verified by this workflow</h2>
      <div class="code-block">
        <div class="code-head">
          <span>{esc(page['example_title'])}</span>
          <button class="copy-btn" data-copy="{esc(page['example_code'])}" type="button">Copy</button>
        </div>
        <pre><code>{esc(page['example_code'])}</code></pre>
      </div>
    </section>

    <section class="section">
      <h2>Related verification guides</h2>
      <ul>
{related_html}
      </ul>
    </section>
  </main>"""

    return render_shell(
        origin=origin,
        route=route,
        active_nav=page["nav"],
        title=page["title"],
        description=page["description"],
        schemas=schemas,
        body_html=body_html,
    )


def build_compare_hub(origin: str) -> str:
    route = "compare/"
    title = "Compare Citation Checkers: Scite & Zotero | claimcite"
    description = (
        "Compare claimcite with Scite and Zotero across deterministic registry verification, "
        "retraction checks, quote auditing, privacy, pricing, and CLI tools."
    )
    crumbs = [("Home", ""), ("Compare", route)]
    schemas = [
        article_schema(origin, route, "Compare claimcite with Scite and Zotero", description),
        breadcrumb_schema(origin, crumbs),
    ]
    specimen = {
        "title": "Where each tool fits in research",
        "source": "Factual scope matrix",
        "entries": [
            {
                "state": "ok",
                "verdict": "claimcite: Pre-publication verification",
                "claim": "Zero-LLM registry check for fake DOIs, metadata drift, retractions, and quotes",
                "details": [("License", "MIT open source · Browser + CLI + MCP")],
            },
            {
                "state": "warn",
                "verdict": "Scite & Zotero: Discovery and library management",
                "claim": "Explore citation context in Scite; organize PDFs and bibliographies in Zotero",
                "details": [("Pairing", "Export from Zotero or research in Scite, then audit final drafts in claimcite")],
            },
        ],
    }
    cards = "\n".join(
        f"""        <a class="tool-link-row" href="{esc(item['slug'])}/">
          <span class="tool-link-title">{esc(item['title'])}</span>
          <span class="tool-link-desc">{esc(item['summary'])}</span>
        </a>"""
        for item in sc.COMPARE_INDEX_ITEMS
    )
    body_html = f"""  <main class="wrap">
{render_breadcrumbs(route, crumbs)}
    <div class="editorial-hero">
      <div class="editorial-hero-copy">
        <h1>How claimcite compares with scholarly research tools</h1>
        <p>Every comparison states plainly what each tool does best, where scopes differ, and how teams combine them without paying for overlapping subscriptions.</p>
        <div class="editorial-hero-cta">
          <a class="btn btn-primary" href="../?preset=hallucinations#workbench">Open live verification desk</a>
          <span class="cta-caption">Free, open-source, zero account required</span>
        </div>
      </div>
{render_specimen(specimen)}
    </div>

    <section class="section section-first">
      <h2>Side-by-side comparisons</h2>
      <div class="tool-directory">
{cards}
      </div>
    </section>
  </main>"""

    return render_shell(
        origin=origin,
        route=route,
        active_nav="compare",
        title=title,
        description=description,
        schemas=schemas,
        body_html=body_html,
    )


def build_compare_page(origin: str, page: dict) -> str:
    route = page["route"]
    schemas = [
        article_schema(origin, route, page["h1"], page["description"]),
        breadcrumb_schema(origin, page["breadcrumbs"]),
    ]

    headers_html = "".join(f"<th>{esc(h)}</th>" for h in page["table_headers"])
    rows_html = "\n".join(
        "            <tr>"
        + "".join(f"<td>{esc(cell)}</td>" for cell in row)
        + "</tr>"
        for row in page["table_rows"]
    )
    sections_html = "\n".join(
        '    <section class="section">\n'
        f"      <h2>{esc(sec['heading'])}</h2>\n"
        + "\n".join(f"      <p>{esc(p)}</p>" for p in sec["paragraphs"])
        + "\n    </section>"
        for sec in page["sections"]
    )
    related_html = "\n".join(
        f'        <li><a href="{esc(rel_href(route, r_path))}">{esc(r_label)}</a></li>'
        for r_path, r_label in page["related"]
    )

    body_html = f"""  <main class="wrap">
{render_breadcrumbs(route, page['breadcrumbs'])}
    <div class="editorial-hero">
      <div class="editorial-hero-copy">
        <h1>{esc(page['h1'])}</h1>
        <p>{esc(page['lead'])}</p>
        <div class="editorial-hero-cta">
          <a class="btn btn-primary" href="{esc(page['cta_href'])}">{esc(page['cta_label'])}</a>
          <span class="cta-caption">{esc(page['cta_note'])}</span>
        </div>
      </div>
{render_specimen(page['specimen'])}
    </div>

    <section class="section section-first">
      <h2>Side-by-side capability comparison</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>{headers_html}</tr>
          </thead>
          <tbody>
{rows_html}
          </tbody>
        </table>
      </div>
    </section>

{sections_html}

    <div class="cta-strip">
      <div>
        <h3>{esc(page['cta_heading'])}</h3>
        <p>{esc(page['cta_desc'])}</p>
      </div>
      <a class="btn btn-primary" href="{esc(page['cta_href'])}">{esc(page['cta_label'])}</a>
    </div>

    <section class="section">
      <h2>Continue reading</h2>
      <ul>
{related_html}
      </ul>
    </section>
  </main>"""

    return render_shell(
        origin=origin,
        route=route,
        active_nav=page["nav"],
        title=page["title"],
        description=page["description"],
        schemas=schemas,
        body_html=body_html,
    )


def build_sitemap(origin: str, routes: list[tuple[str, str, str]]) -> str:
    entries = []
    for route, changefreq, priority in routes:
        loc = canonical_url(origin, route)
        entries.append(
            "  <url>\n"
            f"    <loc>{esc(loc)}</loc>\n"
            f"    <lastmod>{BUILD_DATE}</lastmod>\n"
            f"    <changefreq>{changefreq}</changefreq>\n"
            f"    <priority>{priority}</priority>\n"
            "  </url>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(entries)
        + "\n</urlset>\n"
    )


def build_robots(origin: str) -> str:
    ai_bots = (
        "CCBot",
        "GPTBot",
        "ChatGPT-User",
        "OAI-SearchBot",
        "ClaudeBot",
        "Claude-SearchBot",
        "Claude-User",
        "PerplexityBot",
        "Perplexity-User",
    )
    bot_blocks = "\n\n".join(f"User-agent: {bot}\nAllow: /" for bot in ai_bots)
    return (
        "User-agent: *\n"
        "Allow: /\n"
        "Allow: /llms.txt\n"
        "Content-Signal: search=yes, ai-input=yes, ai-train=yes\n\n"
        f"Sitemap: {origin.rstrip('/')}/sitemap.xml\n\n"
        f"{bot_blocks}\n"
    )


def build_llms_txt(origin: str) -> str:
    base = origin.rstrip("/")
    return f"""# claimcite

> Deterministic, zero-LLM citation, DOI, retraction, BibTeX, and direct quote verification tool. Available as a zero-backend browser workbench, zero-dependency Python 3.10+ CLI, stdio MCP server, and GitHub Action (MIT license).

claimcite verifies that every citation in a research paper, AI Deep Research report, article, or BibTeX file resolves in authoritative scholarly registries (doi.org, Crossref, OpenAlex, NCBI PubMed, arXiv, and open-access PMC / Europe PMC full text), matches the stated title, author surnames, and publication year, has not been retracted, and contains any verbatim quoted words.

## Key Web Pages

- [Live Browser Citation Checker]({base}/): Zero-backend web workbench supporting text paste, .md/.txt/.bib file upload, and a 1-click sample AI report with 3 fabricated citations.
- [Verification Methodology]({base}/methodology/): Exact registry lookup pipeline, 4-state verdict model (OK, Warning, Error, Not checked), 30/30 recorded offline benchmark, and honest scope boundaries.
- [Pricing and One-Time Passes]({base}/pricing/): Free MIT open-source browser checker ($0 forever), pay-per-use Apify Cloud Actor ($0.005/event), $19 one-time 30-Day Thesis & Submission Pass, and $49 one-time 5-Seat Lab & Editorial Pack (90 days, zero subscriptions).

## Pricing Summary

- Free Open Source: $0 forever (browser workbench up to 15 citations/run, unlimited MIT Python CLI, stdio MCP server, and GitHub Action)
- Apify Cloud Pay-Per-Use Actor: $0.005 per event (turnkey cloud batch runs, zero subscription)
- 30-Day Thesis & Submission Pass: $19 USD one-time payment (50-500+ citations, formal PDF & JSON verification certificates, 14-day refund policy)
- Lab & Editorial 5-Seat Pack: $49 USD one-time payment (5 seats for 90 days, archival audit receipts, tax invoice via Creem)

## Focused Verification Tools

- [DOI Checker and Metadata Verifier]({base}/tools/doi-checker/): Validate DOIs and detect hijacked DOIs pointing to the wrong paper.
- [ChatGPT and Deep Research Citation Checker]({base}/tools/chatgpt-citation-checker/): Catch fabricated AI citations without using another LLM to guess.
- [Retracted Paper Checker]({base}/tools/retracted-paper-checker/): Screen bibliographies against PubMed, Crossref, and OpenAlex retraction records without false alarms on retraction notices.
- [Online BibTeX Verifier]({base}/tools/bibtex-verifier/): Linear-time O(n) BibTeX scanner for DOIs, arXiv eprints, PMIDs, authors, and years.
- [Direct Quote Verifier]({base}/tools/quote-verifier/): Verify verbatim quotes and numbers against abstracts and open-access full text with negation-context advisories.

## Comparisons

- [claimcite vs Scite]({base}/compare/claimcite-vs-scite/): Free deterministic registry verification vs paid citation-context subscription.
- [claimcite vs Zotero]({base}/compare/claimcite-vs-zotero/): Reference library manager vs draft citation, DOI, and quote auditor.

## Developer and AI Agent Quickstart

- Install CLI: `uv tool install claimcite` or `pipx install claimcite`
- Verify a draft: `claimcite check article.md`
- PR incremental diff check: `claimcite check --diff origin/main`
- stdio MCP server: `uvx claimcite mcp`
- Source code and 30/30 benchmark: {sc.GITHUB_URL}
- Security policy and boundaries: {sc.SECURITY_URL}

## Honest Scope Limits

- claimcite does not evaluate scientific validity or verify unquoted paraphrases.
- Network timeouts and unavailable sources are reported as `not checked`, never fabricated into false `error` verdicts.
- Browser mode never uploads user text to a claimcite server and skips arbitrary web URLs to prevent SSRF.
"""


def write_output(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def validate_site(docs_dir: Path, expected_pages: list[Path]) -> list[str]:
    errors: list[str] = []

    css_path = docs_dir / "assets" / "site.css"
    css_text = css_path.read_text(encoding="utf-8")
    if re.search(r"transition\s*:\s*all\b", css_text):
        errors.append("site.css contains forbidden `transition: all`")
    if "\u2014" in css_text or " \u2013 " in css_text:
        errors.append("site.css contains forbidden em-dash or spaced en-dash")

    # Verify pytest markers in docs/index.html
    index_text = (docs_dir / "index.html").read_text(encoding="utf-8")
    required_markers = [
        "const I18N =",
        "const el =",
        "const CJK_RE =",
        "/* Live CORS Registry Lookups",
        "async function verifyRef(",
        "function ratio(",
    ]
    positions = [index_text.find(m) for m in required_markers]
    for marker, pos in zip(required_markers, positions):
        if pos == -1:
            errors.append(f"docs/index.html missing required test marker: {marker}")
    if all(p != -1 for p in positions) and positions != sorted(positions):
        errors.append("docs/index.html required test markers are out of order")

    href_re = re.compile(r'href="([^"]+)"')
    jsonld_re = re.compile(r'<script type="application/ld\+json">\s*(.*?)\s*</script>', re.DOTALL)
    h1_re = re.compile(r"<h1\b", re.IGNORECASE)
    title_re = re.compile(r"<title>(.*?)</title>", re.DOTALL)
    desc_re = re.compile(r'<meta name="description" content="([^"]*)"')

    og_png = docs_dir / OG_IMAGE_PATH
    if not og_png.exists():
        errors.append(f"Missing brand og:image asset: {OG_IMAGE_PATH}")

    indexnow_file = docs_dir / f"{INDEXNOW_KEY}.txt"
    if not indexnow_file.exists() or indexnow_file.read_text(encoding="utf-8").strip() != INDEXNOW_KEY:
        errors.append(f"Missing or invalid IndexNow verification file: {INDEXNOW_KEY}.txt")

    sitemap_text = (docs_dir / "sitemap.xml").read_text(encoding="utf-8")
    if INDEXNOW_KEY in sitemap_text:
        errors.append("sitemap.xml must exclude the IndexNow key file")

    for page_path in expected_pages:
        text = page_path.read_text(encoding="utf-8")
        rel_name = page_path.relative_to(docs_dir).as_posix()

        if "\u2014" in text:
            errors.append(f"{rel_name} contains an em-dash character")
        if " \u2013 " in text:
            errors.append(f"{rel_name} contains a spaced en-dash")
        if '<link rel="canonical"' not in text:
            errors.append(f"{rel_name} missing canonical link")
        if "fonts.googleapis.com" in text:
            errors.append(f"{rel_name} includes render-blocking external Google Fonts")

        h1_count = len(h1_re.findall(text))
        if h1_count != 1:
            errors.append(f"{rel_name} expected exactly 1 <h1>, found {h1_count}")

        title_m = title_re.search(text)
        if not title_m:
            errors.append(f"{rel_name} missing <title>")
        else:
            decoded_title = html.unescape(title_m.group(1).strip())
            if len(decoded_title) > 60:
                errors.append(f"{rel_name} <title> too long ({len(decoded_title)} > 60): {decoded_title}")

        desc_m = desc_re.search(text)
        if not desc_m:
            errors.append(f"{rel_name} missing meta description")
        else:
            decoded_desc = html.unescape(desc_m.group(1).strip())
            if not (140 <= len(decoded_desc) <= 155):
                errors.append(
                    f"{rel_name} meta description length {len(decoded_desc)} outside 140..155: {decoded_desc}"
                )

        for required_meta in (
            'property="og:image"',
            'property="og:image:width" content="1200"',
            'property="og:image:height" content="630"',
            'name="twitter:card" content="summary_large_image"',
            'name="twitter:image"',
        ):
            if required_meta not in text:
                errors.append(f"{rel_name} missing required social tag: {required_meta}")

        # Validate JSON-LD blocks
        ld_matches = jsonld_re.findall(text)
        if not ld_matches:
            errors.append(f"{rel_name} missing JSON-LD structured data")
        for raw_ld in ld_matches:
            try:
                parsed = json.loads(raw_ld)
            except json.JSONDecodeError as exc:
                errors.append(f"{rel_name} invalid JSON-LD: {exc}")
                continue
            schema_type = parsed.get("@type")
            if schema_type in {"HowTo", "FAQPage"}:
                errors.append(f"{rel_name} uses forbidden schema type {schema_type}")

        # Validate relative internal links
        for href in href_re.findall(text):
            if href.startswith(("http://", "https://", "mailto:", "#")):
                continue
            clean_path = urlsplit(href).path
            if not clean_path:
                continue
            target = (page_path.parent / clean_path).resolve()
            if target.is_dir():
                target = target / "index.html"
            if not target.exists():
                errors.append(f"{rel_name} has broken relative link: {href} -> {target}")

    llms_text = (docs_dir / "llms.txt").read_text(encoding="utf-8")
    if "\u2014" in llms_text or " \u2013 " in llms_text:
        errors.append("llms.txt contains forbidden em-dash or spaced en-dash")

    return errors


def build_all(origin: str, check: bool = False, out_dir: Path = DOCS_DIR) -> int:
    out_dir = out_dir.resolve()
    if out_dir != DOCS_DIR.resolve():
        out_dir.mkdir(parents=True, exist_ok=True)
        src_assets = DOCS_DIR / "assets"
        dst_assets = out_dir / "assets"
        if src_assets.exists():
            shutil.copytree(src_assets, dst_assets, dirs_exist_ok=True)
        nojekyll = DOCS_DIR / ".nojekyll"
        if nojekyll.exists():
            shutil.copy2(nojekyll, out_dir / ".nojekyll")

    pages: list[tuple[Path, str]] = [
        (out_dir / "index.html", build_homepage(origin)),
        (out_dir / "methodology" / "index.html", build_methodology(origin)),
        (out_dir / "pricing" / "index.html", build_pricing(origin)),
        (out_dir / "tools" / "index.html", build_tools_hub(origin)),
        (out_dir / "compare" / "index.html", build_compare_hub(origin)),
    ]

    for tool_page in sc.get_tool_pages():
        pages.append((out_dir / tool_page["route"] / "index.html", build_tool_page(origin, tool_page)))

    for cmp_page in sc.get_compare_pages():
        pages.append((out_dir / cmp_page["route"] / "index.html", build_compare_page(origin, cmp_page)))

    for path, content in pages:
        write_output(path, content)

    sitemap_routes = [
        ("", "weekly", "1.0"),
        ("methodology/", "monthly", "0.9"),
        ("pricing/", "monthly", "0.8"),
        ("tools/", "weekly", "0.8"),
        ("tools/doi-checker/", "monthly", "0.9"),
        ("tools/chatgpt-citation-checker/", "monthly", "0.9"),
        ("tools/retracted-paper-checker/", "monthly", "0.9"),
        ("tools/bibtex-verifier/", "monthly", "0.9"),
        ("tools/quote-verifier/", "monthly", "0.9"),
        ("compare/", "monthly", "0.7"),
        ("compare/claimcite-vs-scite/", "monthly", "0.8"),
        ("compare/claimcite-vs-zotero/", "monthly", "0.8"),
    ]
    write_output(out_dir / "sitemap.xml", build_sitemap(origin, sitemap_routes))
    write_output(out_dir / "robots.txt", build_robots(origin))
    write_output(out_dir / "llms.txt", build_llms_txt(origin))
    write_output(out_dir / "404.html", build_404(origin))
    write_output(out_dir / f"{INDEXNOW_KEY}.txt", f"{INDEXNOW_KEY}\n")

    print(
        f"Built {len(pages)} HTML pages + sitemap.xml ({len(sitemap_routes)} URLs), "
        f"robots.txt, llms.txt, {INDEXNOW_KEY}.txt"
    )
    print(f"SITE_ORIGIN={origin} OUT_DIR={out_dir}")

    if check:
        errs = validate_site(out_dir, [p for p, _ in pages])
        if errs:
            for err in errs:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print("Validation passed: zero broken links, valid JSON-LD, design & test markers intact.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the claimcite static SEO website into docs/.")
    parser.add_argument(
        "--origin",
        default=os.environ.get("SITE_ORIGIN", DEFAULT_ORIGIN),
        help=f"Canonical site origin (default: $SITE_ORIGIN or {DEFAULT_ORIGIN})",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DOCS_DIR,
        help=f"Output directory for built static site (default: {DOCS_DIR})",
    )
    parser.add_argument("--check", action="store_true", help="Run post-build link, schema, and hygiene validation.")
    args = parser.parse_args()
    return build_all(args.origin.rstrip("/"), check=args.check, out_dir=args.out_dir)


if __name__ == "__main__":
    raise SystemExit(main())
