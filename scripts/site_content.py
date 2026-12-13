"""Structured content definitions for the claimcite standalone SEO site.

All generated copy follows strict editorial rules:
- Benefit-led headings without decorative numbering or eyebrow kickers
- Zero em-dashes or spaced en-dashes
- Factually grounded in claimcite's real deterministic capabilities
- Valid Schema.org types only (SoftwareApplication, Article, WebPage, BreadcrumbList)
"""

from __future__ import annotations

VERSION = "0.11.0"
GITHUB_URL = "https://github.com/wasabihu/claimcite"
PYPI_URL = "https://pypi.org/project/claimcite/"
SECURITY_URL = "https://github.com/wasabihu/claimcite/blob/main/SECURITY.md"
BENCHMARK_URL = "https://github.com/wasabihu/claimcite/blob/main/benchmarks/README.md"
BLOG_EN_URL = "https://wasabihu.github.io/blog/posts/claimcite-zero-dep-engineering-v080-en/"

TOOLS_INDEX_ITEMS = [
    {
        "slug": "doi-checker",
        "path": "tools/doi-checker/",
        "preset": "doi",
        "title": "DOI Checker and Metadata Verifier",
        "summary": "Check whether every DOI resolves in doi.org, Crossref, and OpenAlex, and catch hijacked DOIs whose title, author, or year do not match your draft.",
    },
    {
        "slug": "chatgpt-citation-checker",
        "path": "tools/chatgpt-citation-checker/",
        "preset": "hallucinations",
        "title": "ChatGPT and Deep Research Citation Checker",
        "summary": "Audit AI-generated reports, literature summaries, and essays in seconds to separate real peer-reviewed studies from plausible but fabricated citations.",
    },
    {
        "slug": "retracted-paper-checker",
        "path": "tools/retracted-paper-checker/",
        "preset": "retracted",
        "title": "Retracted Paper Bibliography Checker",
        "summary": "Scan DOIs, PMIDs, and BibTeX files against PubMed, Crossref, and OpenAlex retraction records without false alarms on retraction notices themselves.",
    },
    {
        "slug": "bibtex-verifier",
        "path": "tools/bibtex-verifier/",
        "preset": "bibtex",
        "title": "Online BibTeX Reference Verifier",
        "summary": "Paste a .bib file to verify DOIs, arXiv eprints, PMIDs, author surnames, titles, and publication years directly against scholarly registries.",
    },
    {
        "slug": "quote-verifier",
        "path": "tools/quote-verifier/",
        "preset": "pubmed",
        "title": "Direct Quote and Abstract Verifier",
        "summary": "Compare quoted sentences and statistics verbatim against registry abstracts, with negation-context and numeric-unit review advisories.",
    },
]

COMPARE_INDEX_ITEMS = [
    {
        "slug": "claimcite-vs-scite",
        "path": "compare/claimcite-vs-scite/",
        "title": "claimcite vs Scite",
        "summary": "Compare free deterministic zero-LLM citation verification against Scite's paid citation-context subscription for researchers, students, and editors.",
    },
    {
        "slug": "claimcite-vs-zotero",
        "path": "compare/claimcite-vs-zotero/",
        "title": "claimcite vs Zotero",
        "summary": "Understand how Zotero manages your library and flags retractions, while claimcite audits finished drafts for hijacked DOIs, swapped authors, and misquoted text.",
    },
]


def get_tool_pages() -> list[dict]:
    """Return the 5 blue-ocean tool intent landing pages with bespoke specimens."""
    return [
        {
            "route": "tools/doi-checker/",
            "nav": "tools",
            "schema_type": "SoftwareApplication",
            "title": "Free DOI Checker and Metadata Verifier Online | claimcite",
            "description": "Verify DOIs directly against doi.org, Crossref, and OpenAlex in your browser. Detect nonexistent DOIs, hijacked DOIs with swapped titles or authors, and retracted papers.",
            "h1": "Verify DOIs and catch hijacked metadata before you publish",
            "lead": "Paste any reference list, Markdown draft, or BibTeX file into the zero-backend checker to confirm each DOI exists and actually belongs to the paper your text describes.",
            "preset": "doi",
            "cta_label": "Open DOI checker with sample list",
            "cta_note": "Queries doi.org, Crossref, and OpenAlex directly from your browser with zero server upload.",
            "breadcrumbs": [("Home", ""), ("Tools", "tools/"), ("DOI Checker", "tools/doi-checker/")],
            "specimen": {
                "title": "Citation anatomy: hijacked vs fabricated DOI",
                "source": "doi.org + Crossref",
                "entries": [
                    {
                        "state": "err",
                        "verdict": "Hijacked DOI · Title and year mismatch",
                        "claim": "Green Tea Cohort (2021). Green tea reduces stroke risk by 40% in adults.",
                        "details": [
                            ("Identifier", "doi:10.1016/s0140-6736(10)61388-8 (resolves 200 OK)"),
                            ("Registry", "Worldwide burden of disease from exposure to second-hand smoke (Oberg et al., 2011)"),
                        ],
                    },
                    {
                        "state": "err",
                        "verdict": "Fabricated DOI · Not registered",
                        "claim": "Ghost A (2022). Invented study with a synthesized DOI.",
                        "details": [
                            ("Identifier", "doi:10.1001/jama.2022.99999"),
                            ("Registry", "doi.org Handle API returned HTTP 404 (unregistered handle)"),
                        ],
                    },
                    {
                        "state": "ok",
                        "verdict": "Verified · Exact registry match",
                        "claim": "Kim Y, Je Y, Giovannucci E (2019). Coffee consumption and mortality.",
                        "details": [
                            ("Identifier", "doi:10.1007/s10654-019-00524-3"),
                            ("Registry", "Crossref + OpenAlex confirmed title, authors, year, and active status"),
                        ],
                    },
                ],
            },
            "sections": [
                {
                    "heading": "Why resolving a DOI link is not enough",
                    "paragraphs": [
                        "Ordinary link checkers only confirm that an HTTP request returns status 200. When a language model drafts a literature review or an author pastes a citation from memory, a real DOI from an unrelated paper often ends up attached to a completely different title, author list, and year.",
                        "claimcite verifies both existence and identity. First it checks the authoritative doi.org Handle API to confirm the identifier is registered. Then it fetches structured metadata from Crossref and OpenAlex and cross-checks the stated title, publication year, author surnames, and retraction flags.",
                    ],
                },
                {
                    "heading": "Failure modes detected on every DOI check",
                    "items": [
                        (
                            "Synthesized or broken DOIs",
                            "Identifiers that follow a valid publisher prefix such as 10.1001/jama.2022.99999 but do not exist in the doi.org handle registry are marked Error.",
                        ),
                        (
                            "Hijacked DOIs pointing to the wrong paper",
                            "When a real DOI resolves to a different study than the title written in your draft, claimcite flags a hard Error and prints the official registry title.",
                        ),
                        (
                            "Swapped authors and shifted publication years",
                            "Surnames are normalized for accents, hyphens, and compound names. Mismatched authors or years differing by more than one year trigger an amber Warning.",
                        ),
                        (
                            "Retracted works and DataCite preprints",
                            "Crossref update records, OpenAlex retraction flags, and DataCite arXiv DOIs (10.48550/arXiv.*) are checked automatically without extra configuration.",
                        ),
                    ],
                },
                {
                    "heading": "Supported input formats and batch limits",
                    "paragraphs": [
                        "The browser checker extracts bare DOIs (10.1007/...), prefixed DOIs (doi:10.1007/...), full https://doi.org/ links, and BibTeX doi fields from plain text, Markdown, or .bib uploads. Up to 15 identifiers run in a single browser pass without leaving your device.",
                        "For manuscripts with hundreds of references, LaTeX projects, or continuous integration checks, install the free open-source CLI with uv tool install claimcite. The CLI batches up to 50 DOIs per OpenAlex request and caches registry responses locally in SQLite for 30 days.",
                    ],
                },
            ],
            "example_title": "Sample input showing a valid DOI, a hijacked DOI, and a fabricated DOI",
            "example_code": (
                "1. Kim Y, Je Y, Giovannucci E (2019). Coffee consumption and all-cause and cause-specific mortality: "
                "a meta-analysis by potential modifiers. doi:10.1007/s10654-019-00524-3\n"
                "2. Green Tea Cohort (2021). Green tea reduces stroke risk by 40% in adults. "
                "doi:10.1016/s0140-6736(10)61388-8\n"
                "3. Ghost A (2022). Invented study with a synthesized DOI. doi:10.1001/jama.2022.99999"
            ),
            "related": [
                ("tools/chatgpt-citation-checker/", "ChatGPT Citation Checker"),
                ("tools/bibtex-verifier/", "Online BibTeX Verifier"),
                ("methodology/", "Deterministic Verification Methodology"),
            ],
        },
        {
            "route": "tools/chatgpt-citation-checker/",
            "nav": "tools",
            "schema_type": "SoftwareApplication",
            "title": "ChatGPT and AI Deep Research Citation Checker | claimcite",
            "description": "Check whether citations generated by ChatGPT, Claude, or Perplexity Deep Research are real. Catch hallucinated DOIs, mixed authors, retracted studies, and unsupported quotes.",
            "h1": "Check ChatGPT and AI Deep Research citations for hallucinations",
            "lead": "Paste an AI-generated report, essay, or literature summary to verify every DOI, PubMed ID, arXiv paper, and direct quote against primary scholarly databases without asking another LLM to guess.",
            "preset": "hallucinations",
            "cta_label": "Run sample AI report with 3 fabricated citations",
            "cta_note": "See live verified, mismatch, and fabricated verdicts directly in your browser.",
            "breadcrumbs": [
                ("Home", ""),
                ("Tools", "tools/"),
                ("ChatGPT Citation Checker", "tools/chatgpt-citation-checker/"),
            ],
            "specimen": {
                "title": "Deep Research audit ledger (live pattern)",
                "source": "Zero-LLM deterministic check",
                "entries": [
                    {
                        "state": "ok",
                        "verdict": "Verified · arXiv preprint confirmed",
                        "claim": "Vaswani A et al. (2017). Attention Is All You Need.",
                        "details": [
                            ("Identifier", "arXiv:1706.03762 -> doi:10.48550/arXiv.1706.03762"),
                            ("Registry", "OpenAlex DataCite match on title, authors, and year"),
                        ],
                    },
                    {
                        "state": "warn",
                        "verdict": "Author mismatch · Subtle memory drift",
                        "claim": "Smith J, Brown K (2019). Coffee consumption and all-cause mortality.",
                        "details": [
                            ("Document", "Smith, Brown"),
                            ("Registry", "Kim, Je, Giovannucci (Crossref doi:10.1007/s10654-019-00524-3)"),
                        ],
                    },
                    {
                        "state": "err",
                        "verdict": "Fabricated DOI · Hallucinated identifier",
                        "claim": "Ghost A (2022). Invented study with a synthesized DOI.",
                        "details": [
                            ("Identifier", "doi:10.1001/jama.2022.99999"),
                            ("Registry", "Handle absent from doi.org; blocked before publication"),
                        ],
                    },
                ],
            },
            "sections": [
                {
                    "heading": "Why asking an AI to verify its own references fails",
                    "paragraphs": [
                        "Modern reasoning models write fluent, properly formatted APA and Vancouver bibliographies even when the underlying study does not exist. Asking the same chatbot whether its sources are real frequently produces a confident second hallucination or silently swaps in a different paper.",
                        "claimcite uses zero language models. Every verdict is computed deterministically from live responses returned by doi.org, Crossref, OpenAlex, and NCBI PubMed. If a lookup fails because of a network timeout, claimcite reports Not checked instead of inventing an answer.",
                    ],
                },
                {
                    "heading": "Four AI hallucination patterns caught automatically",
                    "items": [
                        (
                            "Completely invented DOIs and PMIDs",
                            "AI tools often combine a real journal prefix with plausible trailing digits. Direct Handle API and PubMed checks expose nonexistent IDs immediately.",
                        ),
                        (
                            "Real DOI grafted onto an imaginary claim",
                            "Deep Research summaries sometimes cite a genuine Lancet or Nature DOI while inventing a title that matches the prompt. Title similarity scoring flags the mismatch.",
                        ),
                        (
                            "Real title paired with wrong authors or year",
                            "Memory drift merges coauthors from adjacent papers. Author surname and publication-year checks catch subtle attribution errors before peer review or publication.",
                        ),
                        (
                            "Fabricated direct quotes and statistics",
                            "Quoted strings placed next to a DOI or PMID are checked verbatim against the official abstract, with alerts when a negation word flips the sentence meaning.",
                        ),
                    ],
                },
                {
                    "heading": "Built for students, editors, journalists, and AI workflows",
                    "paragraphs": [
                        "Researchers and students can paste drafts directly into the browser workbench with zero installation and zero account signup. Editorial teams and developers can also attach claimcite as a stdio MCP server inside Claude Code, Cursor, or VS Code so AI assistants audit their own drafts before delivering them.",
                        "When checking references that lack any DOI or PMID, the local Python CLI adds Crossref and PubMed title search plus open-access full-text verification via PubMed Central and Europe PMC.",
                    ],
                },
            ],
            "example_title": "Automate AI report checks from the command line or MCP",
            "example_code": (
                "uv tool install claimcite\n"
                "claimcite check deep-research-report.md\n"
                "claimcite check deep-research-report.md --format agent"
            ),
            "related": [
                ("tools/doi-checker/", "DOI Checker and Metadata Verifier"),
                ("tools/quote-verifier/", "Direct Quote Verifier"),
                ("compare/claimcite-vs-scite/", "claimcite vs Scite"),
            ],
        },
        {
            "route": "tools/retracted-paper-checker/",
            "nav": "tools",
            "schema_type": "SoftwareApplication",
            "title": "Retracted Paper Checker for Bibliographies and Drafts | claimcite",
            "description": "Scan your bibliography, Markdown draft, or BibTeX file for retracted papers using PubMed, Crossref, and OpenAlex retraction records without false alarms.",
            "h1": "Screen bibliographies for retracted papers before submission",
            "lead": "Catch retracted studies across biomedical and multidisciplinary literature by querying authoritative PubMed, Crossref, and OpenAlex retraction fields directly from your browser or CLI.",
            "preset": "retracted",
            "cta_label": "Run retraction check on sample bibliography",
            "cta_note": "Cross-checks PubMed publication types, Crossref updated-by links, and OpenAlex flags.",
            "breadcrumbs": [
                ("Home", ""),
                ("Tools", "tools/"),
                ("Retracted Paper Checker", "tools/retracted-paper-checker/"),
            ],
            "specimen": {
                "title": "Retraction lineage vs notice precision",
                "source": "PubMed + Crossref + OpenAlex",
                "entries": [
                    {
                        "state": "err",
                        "verdict": "Retracted paper · Flagged with notice DOI",
                        "claim": "Wakefield AJ et al. (1998). Ileal-lymphoid-nodular hyperplasia and colitis in children.",
                        "details": [
                            ("Identifier", "doi:10.1016/s0140-6736(97)11096-0"),
                            ("Registry", "Crossref updated-by retraction notice + OpenAlex is_retracted: true"),
                        ],
                    },
                    {
                        "state": "ok",
                        "verdict": "Verified · Retraction notice not falsely flagged",
                        "claim": "Citing an official retraction notice directly via its own DOI.",
                        "details": [
                            ("Logic", "Crossref update-to sits on the notice itself, never misclassified as retracted"),
                            ("Result", "Zero false alarms when documenting why a study was withdrawn"),
                        ],
                    },
                ],
            },
            "sections": [
                {
                    "heading": "How retraction detection works across three registries",
                    "paragraphs": [
                        "No single scholarly database captures every retraction instantaneously. Biomedical retractions are tagged by the National Library of Medicine as Retracted Publication in PubMed XML, while publisher-issued notices appear in Crossref updated-by and relation.is-retracted-by fields and in OpenAlex's is_retracted flag.",
                        "claimcite combines all three signals. Whenever Crossref records a retraction notice DOI, claimcite includes the notice identifier in the report so reviewers can verify why the paper was withdrawn.",
                    ],
                },
                {
                    "heading": "Preventing false alarms on legitimate citations",
                    "items": [
                        (
                            "Retraction notices themselves are not flagged",
                            "In Crossref, the update-to field sits on the retraction notice rather than on the retracted article. claimcite distinguishes the two so citing a retraction notice directly passes cleanly.",
                        ),
                        (
                            "Publisher title prefixes do not break title matching",
                            "When a publisher prepends RETRACTED: or [Retracted Article] to an archived title, claimcite strips that prefix before comparing titles so you get one clear retraction error rather than noisy duplicates.",
                        ),
                        (
                            "Works in Markdown, plain text, BibTeX, and LaTeX",
                            "Check a quick reference list in your browser or wire claimcite into a GitHub Action so every pull request to a knowledge base or guideline fails if a retracted paper slips in.",
                        ),
                    ],
                },
                {
                    "heading": "Continuous retraction checks for long-lived documents",
                    "paragraphs": [
                        "A citation that was valid last year can be retracted before a systematic review or clinical guide goes to press. Running claimcite check --no-cache before final sign-off refreshes registry records directly from upstream APIs.",
                    ],
                },
            ],
            "example_title": "Sample bibliography with a retracted paper and a valid reference",
            "example_code": (
                "1. Wakefield AJ et al. (1998). Ileal-lymphoid-nodular hyperplasia, non-specific colitis, "
                "and pervasive developmental disorder in children. doi:10.1016/s0140-6736(97)11096-0\n"
                "2. Kim Y, Je Y, Giovannucci E (2019). Coffee consumption and all-cause and cause-specific mortality: "
                "a meta-analysis by potential modifiers. doi:10.1007/s10654-019-00524-3"
            ),
            "related": [
                ("compare/claimcite-vs-zotero/", "claimcite vs Zotero"),
                ("tools/bibtex-verifier/", "Online BibTeX Verifier"),
                ("methodology/", "Verification Methodology"),
            ],
        },
        {
            "route": "tools/bibtex-verifier/",
            "nav": "tools",
            "schema_type": "SoftwareApplication",
            "title": "Online BibTeX (.bib) Reference Verifier | claimcite",
            "description": "Verify BibTeX (.bib) entries online or via CLI. Catch nonexistent DOIs, wrong arXiv IDs, swapped authors, mismatched titles, and retracted papers with an O(n) parser.",
            "h1": "Verify BibTeX files for fake DOIs, author drift, and retractions",
            "lead": "Paste or upload a .bib bibliography to validate every DOI, arXiv eprint, and PMID against Crossref, OpenAlex, and PubMed using a linear-time BibTeX scanner.",
            "preset": "bibtex",
            "cta_label": "Verify sample BibTeX file in workbench",
            "cta_note": "Parses nested LaTeX braces, diacritics, @comment blocks, and arXiv eprints in O(n) time.",
            "breadcrumbs": [
                ("Home", ""),
                ("Tools", "tools/"),
                ("BibTeX Verifier", "tools/bibtex-verifier/"),
            ],
            "specimen": {
                "title": "BibTeX entry audit (@article keys)",
                "source": "Linear-time O(n) parser",
                "entries": [
                    {
                        "state": "ok",
                        "verdict": "Verified · @article{vaswani2017}",
                        "claim": "title = {{Attention Is All You Need}}, eprint = {1706.03762}",
                        "details": [
                            ("Parsing", "Unwraps nested braces cleanly and maps eprint to DataCite arXiv DOI"),
                            ("Registry", "Authors Vaswani, Shazeer and year 2017 confirmed"),
                        ],
                    },
                    {
                        "state": "warn",
                        "verdict": "Author mismatch · @article{swapped_author}",
                        "claim": "author = {Smith, John}, doi = {10.1007/s10654-019-00524-3}",
                        "details": [
                            ("BibTeX", "Smith, John"),
                            ("Registry", "Kim, Je, Giovannucci (Crossref)"),
                        ],
                    },
                    {
                        "state": "err",
                        "verdict": "Retracted · @article{wakefield1998}",
                        "claim": "doi = {10.1016/s0140-6736(97)11096-0}",
                        "details": [
                            ("Status", "Flagged as retracted before LaTeX compilation ships"),
                        ],
                    },
                ],
            },
            "sections": [
                {
                    "heading": "Built for real-world academic .bib files",
                    "paragraphs": [
                        "Researchers frequently assemble .bib files from Google Scholar exports, publisher downloads, coauthor commits, and AI writing assistants. A single broken DOI, truncated title, or swapped first author can survive LaTeX compilation without a single compiler warning.",
                        "claimcite includes a hand-written linear-time O(n) BibTeX scanner that handles nested braces, LaTeX diacritics, @comment blocks, @string macros, and arXiv eprint fields without catastrophic regex backtracking.",
                    ],
                },
                {
                    "heading": "What the BibTeX verifier checks",
                    "items": [
                        (
                            "Identifier existence across DOI, arXiv, and PMID",
                            "Extracts doi, eprint (mapped to DataCite 10.48550/arXiv.* in the browser or arXiv Atom API in CLI), and pmid fields while preserving exact entry keys and line numbers.",
                        ),
                        (
                            "Title and author consistency",
                            "Unwraps double-braced LaTeX titles such as {{Attention Is All You Need}} and compares cleaned author surnames against official registry records.",
                        ),
                        (
                            "Publication year and retraction screening",
                            "Allows a one-year print vs online publication window while flagging larger year discrepancies and any retracted study.",
                        ),
                        (
                            "LaTeX .tex cross-checking in the CLI",
                            "Run claimcite check paper.tex locally to follow safe relative \\bibliography and \\addbibresource links, catching dangling \\cite keys and uncited entries while blocking path traversal.",
                        ),
                    ],
                },
                {
                    "heading": "Plug directly into Overleaf exports, pre-commit, or CI",
                    "paragraphs": [
                        "Export references.bib from Overleaf or Zotero and upload it to the browser checker for a fast spot audit, or add the official pre-commit hook to verify every commit to your manuscript repository automatically.",
                    ],
                },
            ],
            "example_title": "Sample BibTeX snippet checked by claimcite",
            "example_code": (
                "@article{vaswani2017,\n"
                "  author = {Vaswani, Ashish and Shazeer, Noam},\n"
                "  title = {{Attention Is All You Need}},\n"
                "  year = {2017},\n"
                "  eprint = {1706.03762},\n"
                "  archivePrefix = {arXiv}\n"
                "}"
            ),
            "related": [
                ("tools/doi-checker/", "DOI Checker"),
                ("tools/retracted-paper-checker/", "Retracted Paper Checker"),
                ("pricing/", "Free vs Pro Batch Verification"),
            ],
        },
        {
            "route": "tools/quote-verifier/",
            "nav": "tools",
            "schema_type": "SoftwareApplication",
            "title": "Direct Quote and Research Abstract Verifier | claimcite",
            "description": "Check whether quoted sentences and numbers in your article actually appear in the cited PubMed, Crossref, or OpenAlex abstract, with negation-context alerts.",
            "h1": "Verify direct quotes and numbers against original paper text",
            "lead": "Compare verbatim quotations placed next to a DOI, PMID, or arXiv ID against registry abstracts, catching fabricated quotes, altered numbers, and omitted negations.",
            "preset": "pubmed",
            "cta_label": "Test quote verification in workbench",
            "cta_note": "Checks verbatim phrasing, numeric normalization, and negation context deterministically.",
            "breadcrumbs": [
                ("Home", ""),
                ("Tools", "tools/"),
                ("Quote Verifier", "tools/quote-verifier/"),
            ],
            "specimen": {
                "title": "Quote and negation-context anatomy",
                "source": "PubMed XML + PMC JATS",
                "entries": [
                    {
                        "state": "warn",
                        "verdict": "Quote missing from abstract",
                        "claim": "\"calcium and vitamin D supplementation cured osteoporosis in all women\"",
                        "details": [
                            ("Identifier", "PMID: 33237064 (Liu et al., 2020)"),
                            ("Finding", "Phrase absent from PubMed abstract; flagged amber for editorial check"),
                        ],
                    },
                    {
                        "state": "ok",
                        "verdict": "Matched with negation-context advisory",
                        "claim": "Quoted \"30%\" or \"they were ... eligible\" skipping a source negation",
                        "details": [
                            ("Source text", "\"The response rate was 14%, not 30%.\""),
                            ("Advisory", "Negation detected immediately before match; prompts full-sentence review"),
                        ],
                    },
                ],
            },
            "sections": [
                {
                    "heading": "Why quotation verification needs strict deterministic rules",
                    "paragraphs": [
                        "Even when a paper exists and its DOI is real, AI summaries and hurried edits often wrap a paraphrased or exaggerated claim inside quotation marks. Readers assume quoted words appear verbatim in the source.",
                        "claimcite normalizes typography (straight vs curly quotes, full-width digits, thousands separators, and non-breaking spaces) while keeping word boundaries and numerical values exact. For example, treated will not falsely match inside untreated, and 2.9% will not match inside 62.9%.",
                    ],
                },
                {
                    "heading": "Subtle quote distortions caught by the engine",
                    "items": [
                        (
                            "Missing or invented quotations",
                            "If quoted words do not appear in the title or abstract, claimcite flags an amber Warning rather than a hard Error because the passage may reside in the full text.",
                        ),
                        (
                            "Omitted negation words around ellipses",
                            "When a quote skips a negation such as not, no, or never immediately before a match or inside an ellipsis gap, claimcite surfaces a negation-context advisory asking the editor to inspect the full sentence.",
                        ),
                        (
                            "Bare numeric quotes without units or groups",
                            "Short numeric quotes like \"76%\" or \"107\" are matched cleanly while prompting the author to verify the subgroup, measure, and unit.",
                        ),
                        (
                            "Open-access full-text fallback in CLI and MCP",
                            "When a passage is absent from the abstract, the local Python CLI automatically checks PubMed Central and Europe PMC open-access JATS full text before emitting a warning.",
                        ),
                    ],
                },
                {
                    "heading": "Honest boundaries on paraphrased claims",
                    "paragraphs": [
                        "claimcite verifies explicit quotations in quotation marks. It does not guess whether an unquoted paraphrase is semantically supported by a study, because doing so reliably requires human domain judgment rather than a deterministic string check.",
                    ],
                },
            ],
            "example_title": "Sample PubMed citation with a fabricated quote",
            "example_code": (
                "Liu C et al. (2020). Effects of combined calcium and vitamin D supplementation on osteoporosis "
                "in postmenopausal women: \"calcium and vitamin D supplementation cured osteoporosis in all women\". "
                "PMID: 33237064"
            ),
            "related": [
                ("methodology/", "Deterministic Verification Architecture"),
                ("tools/chatgpt-citation-checker/", "ChatGPT Citation Checker"),
                ("compare/claimcite-vs-scite/", "claimcite vs Scite"),
            ],
        },
    ]


def get_compare_pages() -> list[dict]:
    """Return the 2 high-converting comparison pages with bespoke specimens."""
    return [
        {
            "route": "compare/claimcite-vs-scite/",
            "nav": "compare",
            "schema_type": "Article",
            "title": "claimcite vs Scite: Free Deterministic Checker vs Citation Context | claimcite",
            "description": "Factual comparison of claimcite and Scite: pricing, zero-LLM deterministic verification, privacy, BibTeX/LaTeX support, CI/MCP automation, and when to use each tool.",
            "h1": "claimcite vs Scite for citation verification",
            "lead": "Scite helps researchers explore how later papers support or contrast with a study. claimcite solves a different problem: deterministically proving that every citation in your draft exists, matches its metadata, is not retracted, and contains your quoted words.",
            "cta_href": "../../?preset=hallucinations#workbench",
            "cta_label": "Open free browser checker",
            "cta_note": "Zero account required. Runs locally or directly in your browser.",
            "breadcrumbs": [("Home", ""), ("Compare", "compare/"), ("claimcite vs Scite", "compare/claimcite-vs-scite/")],
            "specimen": {
                "title": "Decision summary: pre-flight audit vs discovery",
                "source": "Scope comparison",
                "entries": [
                    {
                        "state": "ok",
                        "verdict": "Choose claimcite for pre-publication auditing",
                        "claim": "Deterministic registry verification at $0 with zero server upload",
                        "details": [
                            ("Checks", "Fake DOIs, hijacked metadata, retractions, BibTeX/LaTeX, verbatim quotes"),
                            ("Automation", "MIT CLI, GitHub Action --diff, SARIF, and stdio MCP server"),
                        ],
                    },
                    {
                        "state": "warn",
                        "verdict": "Choose Scite for citation-context discovery",
                        "claim": "Paid subscription for supporting vs contrasting literature snippets",
                        "details": [
                            ("Strength", "Shows how subsequent studies cite and debate an existing paper"),
                            ("Trade-off", "Cloud SaaS workflow; subscription required for full reference checks"),
                        ],
                    },
                ],
            },
            "table_headers": ["Dimension", "claimcite", "Scite"],
            "table_rows": [
                ("Core purpose", "Verify that DOIs, PMIDs, arXiv IDs, authors, titles, years, retractions, and direct quotes in a draft are real", "Smart Citations index showing how literature supports, mentions, or contrasts a paper plus AI Assistant"),
                ("Verification engine", "100% deterministic registry checks (doi.org, Crossref, OpenAlex, PubMed, PMC); zero LLM guessing", "Machine-learning citation statement classification over indexed full-text snippets"),
                ("Pricing and access", "Free browser checker, free MIT open-source CLI, MCP server, and GitHub Action (no account required)", "Paid subscription required for full Reference Check, Assistant, and unlimited queries"),
                ("Privacy model", "Zero-backend browser mode and local CLI; manuscript text never uploaded to a third-party SaaS server", "Cloud-hosted web application and reference upload pipeline"),
                ("Developer and CI automation", "Native CLI, --diff PR gating, SARIF 2.1.0, pre-commit hook, stdio MCP server, BibTeX and LaTeX", "Web app, browser extension, and enterprise/API tiers"),
                ("Best suited for", "Pre-publication fact-checking of AI reports, papers, journalism, and docs without subscription friction", "Deep literature discovery and tracking how scientific consensus cites a study over time"),
            ],
            "sections": [
                {
                    "heading": "When claimcite is the better fit",
                    "paragraphs": [
                        "Choose claimcite when you need a fast, auditable pre-flight gate before submitting a paper, publishing a report, or shipping AI-assisted documentation. Because every verdict comes directly from authoritative registry records rather than a language model, results are reproducible and explainable line by line.",
                        "Teams working with confidential drafts, medical content, or private repositories benefit from claimcite's zero-backend architecture: the browser workbench queries public registries directly by identifier, and the local CLI runs entirely on your machine.",
                    ],
                },
                {
                    "heading": "When Scite is the better fit",
                    "paragraphs": [
                        "Choose Scite when you are conducting literature discovery and want to inspect how subsequent peer-reviewed papers discussed a study's findings (supporting vs contrasting citation statements across millions of full-text snippets). Scite excels at exploring scholarly reception, whereas claimcite excels at verifying bibliographic accuracy and preventing fabricated references.",
                    ],
                },
                {
                    "heading": "Using both in a research workflow",
                    "paragraphs": [
                        "Many researchers use Scite or OpenAlex during early literature review to map the field, then run claimcite right before submission to verify that every DOI, author surname, publication year, retraction status, and verbatim quote in the finished manuscript is clean.",
                    ],
                },
            ],
            "cta_heading": "Verify your bibliography free with zero signup",
            "cta_desc": "Run the live browser checker immediately or install the MIT-licensed CLI for unlimited local documents.",
            "related": [
                ("compare/claimcite-vs-zotero/", "claimcite vs Zotero"),
                ("methodology/", "Deterministic Verification Methodology"),
                ("pricing/", "Free vs Upcoming Pro Pricing"),
            ],
        },
        {
            "route": "compare/claimcite-vs-zotero/",
            "nav": "compare",
            "schema_type": "Article",
            "title": "claimcite vs Zotero: Library Manager vs Draft Citation Auditor | claimcite",
            "description": "Compare Zotero and claimcite: Zotero organizes PDFs and flags retractions in your library; claimcite audits finished Markdown, BibTeX, LaTeX, and AI drafts for fake DOIs, swapped authors, and misquoted text.",
            "h1": "claimcite vs Zotero for keeping references accurate",
            "lead": "Zotero is the gold standard for collecting papers, organizing PDFs, and formatting bibliographies. claimcite complements Zotero by auditing finished drafts and AI-assisted text for hijacked DOIs, swapped authors, missing quotes, and dangling citations.",
            "cta_href": "../../?preset=bibtex#workbench",
            "cta_label": "Verify a Zotero BibTeX export",
            "cta_note": "Paste or upload any .bib export directly in your browser.",
            "breadcrumbs": [("Home", ""), ("Compare", "compare/"), ("claimcite vs Zotero", "compare/claimcite-vs-zotero/")],
            "specimen": {
                "title": "Complementary roles across the writing cycle",
                "source": "Library vs Draft Audit",
                "entries": [
                    {
                        "state": "ok",
                        "verdict": "Zotero owns collection and library hygiene",
                        "claim": "Organize PDFs, annotate papers, format citations, and watch library retractions",
                        "details": [
                            ("Scope", "Items explicitly imported and maintained inside your personal Zotero library"),
                        ],
                    },
                    {
                        "state": "ok",
                        "verdict": "claimcite owns pre-submission draft verification",
                        "claim": "Audit finished Markdown, LaTeX, .bib exports, and AI-assisted drafts",
                        "details": [
                            ("Catches", "Hijacked DOIs, coauthor edits, swapped surnames, dangling \\cite keys, and misquoted text"),
                        ],
                    },
                ],
            },
            "table_headers": ["Dimension", "claimcite", "Zotero"],
            "table_rows": [
                ("Primary role", "Automated pre-publication verification of drafts, bibliographies, and AI outputs", "Reference management, PDF library organization, note taking, and citation style formatting"),
                ("Retraction checking", "Checks PubMed, Crossref, and OpenAlex retraction status on any pasted text, .bib, or .tex file", "Checks items saved inside your Zotero library via Retraction Watch integration"),
                ("Hijacked DOI and author drift", "Cross-checks your written title, authors, and year against live registry records for each identifier", "Stores the metadata captured at import time; does not audit arbitrary external prose drafts"),
                ("Direct quote verification", "Compares verbatim quotes in your text against official abstracts and open-access PMC full text", "Not a verbatim quotation auditor"),
                ("AI draft and CI pipeline gating", "Browser paste, CLI --diff, GitHub Action, pre-commit hook, and MCP server for AI agents", "Desktop and web reference manager with word processor plugins"),
                ("License and cost", "MIT open source; free browser checker and CLI", "AGPL open source desktop app with free sync tier and paid cloud storage"),
            ],
            "sections": [
                {
                    "heading": "Why Zotero users still hit citation errors before submission",
                    "paragraphs": [
                        "Zotero reliably alerts you when a paper already stored in your library has been retracted. However, collaborative manuscripts, student essays, and AI-assisted literature notes often contain citations pasted outside Zotero, manually edited BibTeX keys, or quotations typed from memory.",
                        "When a coauthor edits a citation in Markdown or LaTeX, or pastes a reference suggested by ChatGPT, Zotero never inspects the finished prose to verify that the DOI matches the stated title or that a quoted statistic appears in the paper.",
                    ],
                },
                {
                    "heading": "How claimcite pairs with a Zotero library",
                    "paragraphs": [
                        "Export your collection as BibTeX (.bib) from Zotero and drop it into claimcite's browser checker or run claimcite check manuscript.tex locally. claimcite verifies every DOI, arXiv eprint, and PMID against upstream registries, confirms that every \\cite key resolves to an entry, and checks verbatim quotes in your draft.",
                    ],
                },
                {
                    "heading": "Choosing the right tool for the step you are on",
                    "paragraphs": [
                        "Keep Zotero to collect, annotate, and format references across projects. Add claimcite as your zero-install final verification pass whenever you review an AI summary, merge a coauthor's draft, or prepare a manuscript for submission.",
                    ],
                },
            ],
            "cta_heading": "Audit a Zotero BibTeX export or draft in seconds",
            "cta_desc": "Paste a .bib file or upload a Markdown document directly in your browser with zero server upload.",
            "related": [
                ("tools/bibtex-verifier/", "Online BibTeX Verifier"),
                ("tools/retracted-paper-checker/", "Retracted Paper Checker"),
                ("compare/claimcite-vs-scite/", "claimcite vs Scite"),
            ],
        },
    ]
