# Changelog

## 0.11.1 (2026-12-19)

- Declare the hosted Apify Standby Streamable HTTP MCP remote endpoint (`https://schematic-boletus-5iu--claimcite-citation-verifier.apify.actor/mcp`) in `server.json` so Official MCP Registry and directory clients can connect without a local Python install.
- Document the hosted Apify Store and remote `/mcp` setup alongside the zero-install local `uvx` CLI in `README.md` and `README.zh-CN.md`.

## 0.11.0 (2026-12-16)

- Keep word boundaries, numeric ranges, numeric ratios, approximation signs and trailing numeric signs in paper and web quote comparisons without splitting words across inline HTML tags. Reject partial-word excerpts and keep looking for a complete occurrence.
- Add the `negation_context` advisory when an English negation precedes a match or falls inside an omission, taking precedence over `number_only` on negated numeric quotes. Keep the match and exit policy intact. Prompt readers to review short English terms in missing-quote warnings.
- Correct the PMC11098530 benchmark quotation to end on the source's complete word “interventions”. Test the truncated form separately as a mismatch.
- Avoid false title mismatches when a period splits a title and the complete registered title is present in the citation, tolerating sentence case, curly apostrophes and retraction prefixes. Keep the document's original spelling in the report.
- Include `authorships` in live OpenAlex requests, query Crossref with bibliographic metadata on unlinked BibTeX entries, ignore commented-out `\bibitem` lines in LaTeX `thebibliography`, support `PubmedBookArticle` and `corpus://` in the browser playground, fail closed on intra-pack `corpus://` symlinks, and resolve relative document paths when verifying audit bundles stored in subdirectories.
- Include the exception type in the JSON `error` field when a web request fails. The finding remains unchecked.
- Reuse normalized source text within one batch of paper and web checks. Keep original and normalized strings within an 8 MiB cache budget. Compute every quote verdict and excerpt separately, including when the cache is full.
- Overlap arXiv with independent paper lookups after DOI registration checks when multiple workers are available. Keep PubMed retraction checks, fallback order and per-host limits intact.
- Eliminate quadratic rescanning in dense citation extraction: track link and quote spans in source order with `_SpanCursor`, check identifier overlaps against sorted snapshots (`_Claimed`), map wrapped-line offsets via binary search, skip HTML parsing for unquoted web references after checking the response, and encode multi-file JSON reports once.
- Add an offline [performance benchmark](benchmarks/README.md#full-text-performance) that checks the complete JSON output before comparing timings.

## 0.10.0 (2026-12-12)

- Track each quoted passage separately, including repeated uses of the same reference. Markdown, Agent, SARIF and GitHub annotations locate quote problems in the body. Source problems retain the reference line. Incremental checks include wrapped quotes touched by an edit.
- Report source and quote coverage separately in Markdown, JSON, Agent, MCP and audit bundles. Empty denominators yield `null` in JSON. The browser playground reports coverage for the sources and same-line quotes it detects.
- Flag the limits of number-only quote matches in Markdown, JSON, Agent and the browser playground. These reminders leave verdicts, coverage and exit codes unchanged.
- Retry an arXiv batch once after a direct read timeout through the existing rate limiter. A repeated timeout leaves the batch unchecked.
- Check short numeric quotations in straight quotes and skip closed Markdown YAML headers. Recognize grouped thousands, preserve unit division and distinguish milli from mega in common units after a number.
- Reject partial numeric matches in local XERJ and corpus spans. Capture each matching excerpt before truncating the document preview.
- Preserve decimal points, numeric signs, percentages and inequalities in quoted numbers. Match complete numeric tokens, including at quote boundaries. Python and the browser checker still tolerate typographic differences such as `<=` and `≤`.
- Match fragments separated by ellipses in source order without reusing text.

**JSON migration**

Read `quote_checks[].found` for the overall match, including the title and open-access full text. Each occurrence includes its source, a short excerpt when available, any skip reason and a `number_only` advisory for a matched numeric quotation. The legacy `quotes[].found_in_abstract` field now describes only the abstract and is `null` when unavailable. The four summary keys and CLI exit policy are unchanged.

## 0.9.0 (2026-11-30)

- **Offline `corpus://` `MANIFEST.tsv` SHA-256 verification**: verify host-free local corpus citations (`corpus://<pack>/<rel_path_or_id>[#b=... | #c=... | #L...][&sha256=...]`) compatible with VeriCorpus packs using on-demand 64 KiB streaming SHA-256 checks, UTF-8 byte/char/line span matching, `O_NOFOLLOW | O_NONBLOCK` + `S_ISREG` confinement, and zero SQLite cache writes. Corpus roots come strictly from CLI `--corpus-root` or process env `CLAIMCITE_CORPUS_ROOT` (never MCP tool arguments).
- **Fail-closed opt-in `claimcite.verifiers` plugin protocol**: added a lazily loaded custom URI verifier protocol disabled by default (zero automatic third-party code loading); plugins load only when explicitly allowlisted via CLI `--enable-plugin` or process env `CLAIMCITE_PLUGINS` (never MCP tool arguments) and cannot override reserved built-in schemes (`doi`, `pmid`, `arxiv`, `url`, `http`, `https`, `xerj`, `corpus`, `text`, `marker`).
- **Tamper-evident audit bundles (`--bundle` & `claimcite verify-bundle`)**: export canonical JSON SHA-256 sealed proof bundles (`claimcite.bundle/v1`) storing document digests (never raw private documents) alongside VeriCompile-aligned `evidence_spans`, and verify both bundle integrity and untouched source documents offline via `claimcite verify-bundle [--check-docs]`.
- **Zero-backend live browser playground & SARIF `CC007`**: upgraded `docs/index.html` into a zero-backend CORS playground (dark/light themes, bilingual EN/ZH, DOM `textContent`-only XSS safety) and added SARIF rule `CC007` (`CorpusIntegrityError`) plus 5 comprehensive new test suites (`214` offline tests total, `56.8 ms` cold start preserved).

## 0.8.0 (2026-11-30)

- **Conservative author cross-checking**: verify stated author surnames against PubMed, Crossref, arXiv (and OpenAlex when authorships are present) with zero extra network requests, capping consortium lists to the first 50 plus senior author, folding accents/compound/hyphenated/collective names, and reporting swapped authors as `warning` (never false-alarming on missing metadata or cross-script CJK citations).
- **Native BibTeX (`.bib`) & LaTeX (`.tex`) support with LFI confinement**: added a lazily imported, linear-time `O(n)` single-pass BibTeX parser (`10 MiB` and `64`-depth caps, `@string` single-level macros, LaTeX accent decoding) plus safe relative `\bibliography`/`\addbibresource` and inline `thebibliography` linking for dangling `\cite` and uncited-entry detection (honoring `\nocite{*}`, comments, `verbatim`/`lstlisting`, and shared `.bib` files). Never follows `\input`/`\include` and blocks `..`, absolute paths, and escaping or non-`.bib` symlinks fail-closed across both CLI and MCP (`O_NOFOLLOW | O_NONBLOCK` + `S_ISREG` + `CLAIMCITE_ALLOWED_ROOT`).
- **Incremental `--diff` gating, SARIF 2.1.0, GitHub PR annotations & compact `--format agent`**: CLI-only `--diff [BASE_REF]` (never exposed to MCP, `shell=False`, option-injection guarded, `merge-base`-aware, Unicode-safe via `core.quotepath=false`) skips network lookups for untouched lines; single-pass `--sarif-out` and `--github-annotations` power `action.yml` without repeating requests; `--format agent` (CLI + MCP) emits token-efficient JSON sanitized against ANSI/control-character prompt injection, paired with a ready-to-use `PostToolUse` hook template in `examples/hooks/`.
- **Concurrent SQLite WAL cache & expanded 30-case benchmark**: enabled `PRAGMA journal_mode = WAL` + `busy_timeout = 5000` with graceful transient-lock degradation in `cache.py`, expanded the offline recorded-fixture benchmark from 26 to 30 cases (`30/30`, `0` false errors), and added 17 new functional, security, and performance regression tests (`209` total offline tests).

## 0.7.1 (2026-11-30)

- **MCP `check_files` symlink & root confinement**: prevent symlink suffix-bypass (`fake.md -> ~/.ssh/id_rsa` / `.env` / `/etc/hosts`) and special-file reads by validating resolved target suffixes against `DOCUMENT_SUFFIXES` and opening canonical targets with `O_RDONLY | O_NOFOLLOW | O_NONBLOCK` + `stat.S_ISREG`.
- **Optional `CLAIMCITE_ALLOWED_ROOT` workspace sandbox**: enforce fail-closed canonicalized containment (`Path.resolve().is_relative_to(root)`) strictly from process environment variables (`os.pathsep`-separated directories, never exposed as an MCP tool argument) across direct files and directory walks, rejecting `..` traversal, prefix collisions, escaping symlinks (including dangling and directory targets without an existence oracle), and invalid/nonexistent roots with bilingual (EN/ZH) errors.
- **Security policy & AI-native MCP packaging**: added [`SECURITY.md`](SECURITY.md) (threat model, `net.py` SSRF guards + honest DNS-rebinding TOCTOU and `198.18.0.0/15` TUN notes, `xerj://` loopback/no-redirect/no-cache guarantees, MCP confinement, `Not Tested ≠ Clean`, and private vulnerability reporting), `destructiveHint: false` tool annotations, and AI-native plugin manifests (`.mcp.json`, `gemini-extension.json`, `.claude-plugin/`, `.codex-plugin/`, `llms-install.md`).

## 0.7.0 (2026-11-25)

- **Zero-dependency local `xerj://` byte-span verification**: verify citations pointing to local XERJ/ES documents (`xerj://<index>/<doc_id>#b=<start>-<end>&f=<field>`) via loopback `_mget`/`_doc` without proxies, redirects, or external dependencies, flagging tampered quotes (`quote_mismatch`) cleanly while preserving the 4-state model.
- **Official MCP Registry & Glama packaging**: added `server.json` (`io.github.wasabihu/claimcite`), `glama.json`, `Dockerfile`, and automated GitHub OIDC publishing to the Official MCP Registry alongside PyPI.

## 0.6.0 (2026-11-18)

- **Numbered & footnote citation audit (`closes #11`)**: flag dangling `[n]` / `[^note]` markers in the body with no matching reference entry (reporting all cited line numbers in Markdown and `used_lines` in JSON) as well as numbered/footnote entries never cited in the text (`uncited: true` / `error`), while guarding against false alarms on statistical/IQR intervals (such as `60 [52-68] years`, `[0, 1]`, or `[1-5] scale`), quote-internal bracket numbers, Markdown reference links, and unnumbered bibliographies with no body markers.
- **OpenAlex batch lookup & inverted-index abstracts (`closes #4`)**: query `api.openalex.org` in batches of up to 50 DOIs (`filter=doi:a|b|...`) whenever PubMed has no record and Crossref is missing metadata (such as DataCite DOIs) or lacks an abstract, reconstruct plain abstracts from `abstract_inverted_index`, and merge publication years, PMIDs/PMCIDs, and `is_retracted` signals (with `OPENALEX_API_KEY` and `OPENALEX_MAILTO` optional and stripped from cache keys and error logs).
- **Expanded 26-case offline benchmark**: added 4 offline cases covering dangling body markers, uncited footnote references, non-Crossref DataCite resolution via OpenAlex, and Crossref-without-abstract enrichment via OpenAlex `abstract_inverted_index`, backed by 8 new real recorded fixtures in [`tests/fixtures/`](tests/fixtures/).

## 0.5.0 (2026-11-18)

- **Open-access full-text quote fallback (PMC & Europe PMC, closes #10)**: when an abstract misses a quote (or no abstract is available in PubMed/Crossref), check NCBI PMC `efetch` and open-access Europe PMC JATS `fullTextXML` on demand—verified against real open-access cases (e.g. `10.1371/journal.pntd.0013247` and `10.1136/bmjgh-2024-018012`), skipping non-OA entries before calling `/fullTextXML`.
- **JATS markup & nested reference cleanup**: strip `<xref>` footnote markers and publisher `<ref-list>` sections nested inside `<body>` before matching quotes, while separating block tags cleanly (`<p>`, `<title>`, `<sec>`, `<td>`, `<li>`, etc.).
- **Richer reporting & JSON metadata**: distinguish warnings checked against both abstract and open-access full text in English and Chinese reports, add `Record.pmcid` (`registry.pmcid`) and `Finding.fulltext_checked` (`fulltext_checked`) to JSON output while keeping `found_in_abstract` backward-compatible.
- **Expanded 22-case offline benchmark**: added recorded real PMC open-access full-text hit and miss cases alongside 10 real fixtures in [`tests/fixtures/`](tests/fixtures/).

## 0.4.1 (2026-11-18)

- **TUN Fake-IP DNS compatibility**: allow public hostnames whose DNS resolves into `198.18.0.0/15` (used by Clash/Mihomo/Surge TUN Fake-IP proxies) while continuing to block literal non-public IPs and domains resolving to loopback, RFC 1918 private networks, link-local IMDS, or IPv6 ULA addresses.
- **PubMed error visibility & secret redaction**: emit a sanitized `stderr` warning when batch PubMed DOI `esearch` fails before falling back to Crossref, and strip `api_key` parameters from all `LookupFailed` error messages.

## 0.4.0 (2026-11-16)

- **Multi-line & author-year extraction**: unwrap soft-wrapped paragraphs and indented multi-line reference items while preserving exact source line numbers; attach years and quotes written in the same sentence after an identifier; link unambiguous `(Author, Year)` and `Author (Year)` body quotes to reference-list entries.
- **Zero-false-alarm extraction guards**: skip fenced code blocks and inline code spans in main identifier extraction, and trim unbalanced trailing brackets (`]`, `}`, `)`) and Markdown emphasis markers (`*`) from DOIs and URLs.
- **PubMed Bookshelf & SICI DOI precision**: parse `<PubmedBookArticle>` records (such as StatPearls and NCBI Bookshelf chapters/reports) instead of reporting valid PMIDs as missing; quote `[doi]` terms in PubMed `esearch` so parenthesized DOIs resolve in PubMed; isolate `efetch` errors per chunk.
- **Cross-file batch prefetch & cache split**: extract and deduplicate identifiers across all checked files before prefetching registries in one pass (`check_documents`); decouple CLI and MCP via `claimcite.workspace`; deduplicate ordinary web pages in memory per run without writing raw HTML to the 30-day SQLite registry cache, and prune expired cache rows on startup.
- **Network & MCP hardening**: block private, loopback, and cloud-metadata IPs and non-HTTP(S) redirects (SSRF protection); stop reading binary/PDF streams after a 1 KB header peek; decode `GB2312`/`GBK`/`GB18030` web pages cleanly; restrict MCP `check_files` to supported text/Markdown suffixes.

## 0.3.0 (2026-11-15)

- **Retraction detection**: flag retracted papers via PubMed (`Retracted Publication` / `RetractionIn`) and Crossref (`updated-by` / `relation.is-retracted-by`), reporting the retraction notice DOI when available without flagging retraction notices themselves.
- **arXiv & DataCite `10.48550/arXiv.*` support**: extract `arXiv:YYMM.NNNNN`, legacy archive IDs, and `arxiv.org/abs|pdf|html` URLs; verify titles, publication/update years, and abstracts via batched `export.arxiv.org` Atom queries with per-ID caching and a 3 s minimum request interval.
- **Zero-dependency MCP server & Agent Skill**: added `claimcite mcp` over stdio (supporting both newline-delimited JSON-RPC and `Content-Length` framing, exposing `check_citations` and `check_files`) plus [`skills/claimcite/SKILL.md`](skills/claimcite/SKILL.md).
- **20-case offline benchmark**: added [`benchmarks/`](benchmarks/README.md) (`benchmarks/cases.jsonl` and `benchmarks/run.py`) backed by recorded real fixtures in [`tests/fixtures/`](tests/fixtures/).
- **Scope clarity**: document explicitly that unquoted paraphrases are not checked.

## 0.2.1 (2026-11-09)

- A DOI inside a publisher link (`frontiersin.org/…/10.3389/fpsyg.2021.744551/full`, `…/10.1057/sj.2014.30.pdf`)
  no longer takes the page name with it. Before, a real paper was reported as a DOI that does not exist.
- `claimcite check docs/` checks the Markdown and text files in a folder; before, it stopped with a Python
  traceback. A missing or unreadable file is a one-line message and exit code 2.

## 0.2.0 (2026-11-09)

- A quote in Chinese next to an English abstract or web page is no longer a warning ("quoted text not found").
  It is a translation or paraphrase, so the report notes that it cannot be compared word for word.
- Crossref is asked for 20 DOIs per request, one request at a time, as its public pool requires
  (x-concurrency-limit: 1). Before, eight requests went out at once and some got HTTP 429. Each work is
  still cached on its own, so adding a citation does not refetch the others.
- References with no DOI or PMID (`Smith J (2019). Title. Journal, 3, 1-9.`) in a reference list are searched by
  title in Crossref, then PubMed. Before, they were skipped and the report said "0 ok · 0 warnings · 0 errors",
  which looked like a clean pass. Not found is a warning; books and Chinese references stay not checked.
  `--no-search` (Action input `search: "false"`) turns it off.
- A document with no citations at all now says so.

## 0.1.0 (2026-11-09)

First release on PyPI: `pipx install claimcite`.

- Check that each DOI and PMID exists (doi.org handle API for every registrar, PubMed).
- Compare the title and year written in the text with the registry (PubMed, then Crossref).
- Look for quoted text (`"…"`, `“…”`, `「…」`) in the abstract.
- Show the study type PubMed records: meta-analysis, RCT, observational, animal study…
- Web links: check that the page is alive and contains the quoted text, respecting `robots.txt`.
- Numbered citations: a quote followed by `[1]`, `[^1]`, `[1, 2]` or `[1-3]` is checked against that
  entry in the reference list.
- Check several files in one run; GitHub Action and pre-commit hook.
- Markdown report in English or Chinese, JSON for scripts, exit code 1 on errors for CI.
- 30-day on-disk cache of registry answers.
