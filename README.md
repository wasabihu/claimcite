# claimcite

[![PyPI version](https://img.shields.io/pypi/v/claimcite?color=0f766e)](https://pypi.org/project/claimcite/)
[![GitHub Marketplace](https://img.shields.io/badge/GitHub%20Marketplace-Action-2088FF?logo=githubactions&logoColor=white)](https://github.com/marketplace/actions/claimcite)
[![Live Browser Checker](https://img.shields.io/badge/Try%20Live-Browser%20Checker-0f766e?logo=googlechrome&logoColor=white)](https://wasabihu.github.io/claimcite/)
[![wasabihu/claimcite MCP server](https://glama.ai/mcp/servers/wasabihu/claimcite/badges/score.svg)](https://glama.ai/mcp/servers/wasabihu/claimcite)
[![Install in VS Code](https://img.shields.io/badge/VS%20Code-Install%20MCP-0098FF?logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect/mcp/install?name=claimcite&config=%7B%22type%22%3A%22stdio%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22claimcite%22%2C%22mcp%22%5D%7D)

**English** · [中文](README.zh-CN.md) · [**Try in Browser (No Install)**](https://wasabihu.github.io/claimcite/) · [Hosted MCP (Apify)](https://apify.com/schematic_boletus_5iu/claimcite-citation-verifier) · [AI Install (`llms-install.md`)](llms-install.md) · [Security](SECURITY.md) · [Engineering Notes](https://wasabihu.github.io/blog/) · [Discussions](https://github.com/wasabihu/claimcite/discussions)

Check that every citation in a document is real, points to the paper the text says it does, has not been retracted, and actually contains the words quoted from it — **pure Python 3.10+, zero runtime dependencies, zero LLM calls**.

AI-written articles, Deep Research reports, health guides and even papers increasingly cite sources that don't exist, hijack a real DOI onto a different paper, or quote sentences absent from the source. Readers can't check dozens of references by hand. `claimcite` does it deterministically in one command — or right in your browser with zero backend at **[wasabihu.github.io/claimcite](https://wasabihu.github.io/claimcite/)**.

![claimcite catching fabricated DOIs, mismatched titles/authors, and unsupported quotes](docs/assets/claimcite-demo.png)

```bash
# Zero-install one-liner via uvx (pure Python 3.10+, zero deps)
uvx claimcite check examples/sample.md
```

```console
$ claimcite check examples/sample.md
# Citation check

1 ok · 2 warnings · 2 errors · 0 not checked

Sources checked 5/5 (100%) · Quotes compared 2/2 (100%)

- **Error** · line 7 · `doi:10.1016/s0140-6736(10)61388-8`
  - Title does not match this identifier. Registry title: Worldwide burden of disease from
    exposure to second-hand smoke: a retrospective analysis of data from 192 countries.
  - Year differs: document 2021, registry 2011
  - Author does not match this identifier: document Tanaka, registry Oberg, Jaakkola, Woodward et al.
- **Error** · line 9 · `doi:10.1001/jama.2022.99999`
  - Identifier does not exist
- **Warning** · line 11 · `pmid:33237064`
  - Study type (as tagged by PubMed): Systematic review / meta-analysis
  - line 11 · Quoted text not found in the abstract (it may be in the full text): “calcium and vitamin D
    supplementation cured osteoporosis in all women”
...
```

## Why `claimcite`? (vs. asking an LLM or URL link checkers)

| Capability | Ask an LLM to self-check | Ordinary URL link checker | **`claimcite`** |
|---|---|---|---|
| Verify DOI / PMID / arXiv against official registries | Can hallucinate or miss | Only checks HTTP 200 | **Direct `doi.org`, PubMed, Crossref, OpenAlex, arXiv** |
| Detect hijacked DOIs (real DOI, wrong paper/author/year) | Unreliable | Blind (`200 OK`) | **Title + year + author surname cross-check** |
| Flag retracted papers | Rarely up to date | No | **PubMed + Crossref + OpenAlex retraction flags** |
| Verify verbatim quotes against abstract & OA full text | Token-heavy, non-deterministic | No | **Deterministic abstract + PMC / Europe PMC JATS full text** |
| CI / PR gate, LaTeX/BibTeX, SARIF, MCP & offline proof | No | Partial | **CLI, GitHub Action (`--diff`), pre-commit, stdio MCP, browser** |

```bash
# Connect to Claude Code / Cursor / Deep Research via MCP (zero install)
claude mcp add claimcite -- uvx claimcite mcp
```

## What it checks today

| Check | How |
|---|---|
| The DOI / PMID / arXiv ID exists | doi.org handle API, PubMed, arXiv Atom API (including `10.48550/arXiv.*`) |
| The paper has not been retracted | PubMed `Retracted Publication` / `RetractionIn`, Crossref `updated-by` & `relation.is-retracted-by`, OpenAlex `is_retracted` |
| The title & year match | PubMed, Crossref, OpenAlex, or arXiv; fuzzy title match (ignoring publisher `RETRACTED:` prefix) and ±1 year tolerance |
| The author matches the identifier | PubMed, Crossref, arXiv (and OpenAlex when authorships are present); accent/compound/hyphen-aware surname check (flags swapped authors as `warning`, never false-alarms on missing metadata) |
| LaTeX & BibTeX (`.tex`, `.bib`) citations match | Linear-time `O(n)` BibTeX parser + safe relative `\bibliography`/`\addbibresource` & inline `thebibliography` linking (dangling `\cite` & uncited entries, honoring `\nocite{*}`; ignores `\input`/`\include`) |
| Text in quotes (`"…"`, `“…”`, `「…」`) appears in the abstract | PubMed / Crossref / OpenAlex (`abstract_inverted_index`) / arXiv abstract, falling back to open-access full text (PubMed Central, Europe PMC) when needed |
| Study type: meta-analysis, RCT, observational, animal… | PubMed publication types and MeSH |
| A web link is alive and contains the quoted text | fetch the page (respecting `robots.txt`), strip HTML, normalise whitespace |
| A reference with no DOI or PMID exists | search the title in Crossref, then PubMed; then check it like any other paper |
| Numbered and footnote citations match the reference list | report body markers like `[5]` or `[^1]` with no entry (with line numbers) and numbered/footnote entries never cited in the text |
| Local XERJ evidence spans (`xerj://`) exist and match verbatim quotes | batch read-only `POST /_mget` (fallback `GET /{index}/_doc/{doc_id}`), exact UTF-8 byte (`#b=`/`#offset=`) or char (`#c=`) span verification, zero SQLite cache writes |
| Offline `MANIFEST.tsv` corpus spans (`corpus://`) pass SHA-256 & quote checks | VeriCorpus-compatible streaming 64 KiB SHA-256 verification + `#b=`/`#c=`/`#L` spans + optional `&sha256=` pins, `O_NOFOLLOW` confined, zero SQLite cache writes |
| Tamper-evident audit bundles (`--bundle` / `verify-bundle`) & opt-in plugins | canonical JSON SHA-256 proof bundles (`claimcite.bundle/v1`) aligned with VeriCompile evidence spans; fail-closed allowlisted `claimcite.verifiers` plugin protocol |

It reads Markdown or plain text (unwrapping soft-wrapped lines and indented reference items) and understands the common
`Author (Year). Title. Journal: "quote". https://doi.org/…` pattern, quotes written in the same sentence after an identifier, plus `doi:…`, bare DOIs,
`PMID: …`, `arXiv:…` and PubMed/arXiv links. Numbered and author-year citations work too: a quote in the text followed by `[1]`, `[^1]`,
`[1, 2]`, `[1-3]` or an unambiguous `(Author, Year)` / `Author (Year)` citation is checked against the matching entry in the reference list, and dangling markers or uncited numbered/footnote entries are flagged as errors.

Most invented citations have no DOI: `Chen, L. (2021). A plausible title. Journal of Something, 14(2), 88–97.`
Entries like that under a reference-list heading (`## References`, `参考文献`, `Sources` …), and `[1] …` or
`[^1]: …` entries anywhere, are searched by title in Crossref and then PubMed. APA, Harvard, MLA, Vancouver and
GB/T 7714 styles are understood. A paper that is found is checked like one with a DOI. One that neither registry
has is a **warning**, not an error: it may not exist, or the title may be worded differently. Books (most are in
neither registry) and Chinese-language references are left *not checked*. Searches run one a second (Crossref's
limit), so 30 such references take about half a minute the first time. `--no-search` turns this off. Code blocks and inline code are skipped. A quote in Chinese is only compared with Chinese text: next to an English abstract or page it is
noted as not comparable word for word, not reported as missing. Other web links are fetched (respecting `robots.txt`) and checked for
availability and for the quoted text. A dead link or a missing quote is a **warning**, never an error —
pages change and some sites block bots. When a page cannot be read the link stays *not checked*.

**What it does not do (yet):** check paraphrases. Only text in quotation marks is compared with the source, word for word; a sentence that restates a source without quotes is not extracted or checked. It also cannot decide whether a source *supports* a claim. That needs a language model and a
labelled test set. See the roadmap. claimcite only confirms that sources exist and match what the text says
about them. It is not medical advice.

## Install and run

Requires Python 3.10+. No API keys needed.

```bash
pipx install claimcite                   # or: uv tool install claimcite
claimcite check article.md               # Markdown report (also supports .bib and .tex)
claimcite check article.md --lang zh     # 中文报告
claimcite check article.md --format json # JSON for scripts and CI
claimcite check --diff origin/main       # Incremental PR check: changed lines & cited refs only
claimcite check paper.tex --format sarif # SARIF 2.1.0 for GitHub Code Scanning
claimcite check draft.md --format agent  # Compact token-efficient fixes for AI agents
claimcite check memo.md --corpus-root ./corpora --bundle audit.bundle.json
claimcite verify-bundle audit.bundle.json --check-docs
cat article.md | claimcite check -
```

The exit code is 1 when any citation has an error, so it works as a CI gate (`--fail-on warning|never` to tune).
Set `NCBI_API_KEY` to raise PubMed's rate limit. OpenAlex works out of the box with no API key (`OPENALEX_API_KEY` and `OPENALEX_MAILTO` are optional).

### Reading the report

**Coverage measures how much was checked.** A completed check counts even when it finds a problem. An empty denominator displays as `—` or JSON `null`.

- **Sources checked** counts detected entries. Three citations to one reference-list entry count as a single source. Dangling markers remain errors and are excluded from this denominator. An uncited entry only counts as checked if its source was checked. Disabled web checks and lookup failures reduce coverage.
- **Quotes compared** counts each quotation paired with each source. Repeating a quote on three lines counts three times. Cross-language quotes, unreadable PDFs and quotes with dangling markers remain in the denominator. Unextracted paraphrases are outside the scope of this metric.

Suppose lines 1, 3 and 5 cite the entry on line 8. If only line 5 changes `3.5` to `35`, the report and review annotations point to line 5. Wrapped quotes use the line of their opening mark. `--diff` scopes comparisons to affected quotes. Changing the identifier line rechecks all attached quotes. Numeric symbols are significant and fragments separated by ellipses must occur in order.

Short numbers in straight quotes such as `"76%"` count as quotations. The checker skips a closed YAML header at the start of a Markdown document and preserves body line numbers. For papers and web pages, `19,114`, `19 114` and `19114` match as the same value. A trailing group such as `114` cannot stand in for the full number. This rule assumes three-digit grouping and does not infer the locale. Local `xerj://` and `corpus://` checks keep their literal matching and whitespace rules while rejecting partial numbers such as `2.9%` inside `62.9%`.

CLI and MCP JSON keep the original `summary` and add `coverage.sources` and `coverage.quotes`, each with `checked`, `total` and `percent`. The finding's `line` still points to the source. Each `quote_checks` entry gives the body line, text, match result, source, reason for a skipped comparison and a short source excerpt when recoverable. From v0.10, `quotes[].found_in_abstract` describes only the abstract and is `null` when there is no abstract. Use `quote_checks[].found` for the final result. Agent output lists `unchecked_quotes` separately and reports both `line` and `reference_line` for quote issues.

**Quote the group or unit along with the number.** A paper might use `107` for a subgroup. When `"107"` matches, the report prompts you to check the context. Quoting a longer phrase such as `"107 participants"` narrows the match. This reminder leaves the verdict, coverage and exit code unchanged. JSON sets `quote_checks[].advisory` to `number_only` for these matches. Agent output lists them in `quote_advisories` when present.

**Check the full sentence when a quote omits words.** In papers and web pages, `treated` no longer matches inside `untreated`. The matcher also preserves ratios such as `3:1` and trailing signs in `47+`. For short English phrases that are missing, check whether the writer used quotation marks to introduce a term. The warning stays visible.

When a matched passage starts just after a recognized English negation or an ellipsis skips one, `quote_checks[].advisory` can be `negation_context`. For example, “they were … eligible” can skip “not”. This prompts review without changing the match, coverage or exit code. The check uses the first matching sequence and a small list of English words. It cannot determine whether the source supports a claim. Local XERJ and corpus spans retain their own literal matching rules.

The browser playground links quotes preceding an identifier on the same line. It processes up to 15 entries per run and includes over-limit entries in the coverage denominator. Use CLI or MCP for cross-line numbered citations and open-access full text.

### Lookup cache

If reading an arXiv response raises a timeout, CLI and MCP retry that batch once at the usual request rate. A second timeout leaves the affected entries unchecked with the reason recorded.

Successful registry responses are cached on disk for **30 days** (default `~/.cache/claimcite/v1/`,
or `$XDG_CACHE_HOME/claimcite/v1/`), so re-running after a one-line edit does not repeat every
request. Lookup failures are never cached. Use `--no-cache` to bypass the disk cache for one run.

Within a batch, CLI and MCP can reuse the normalized text of identical paper or web sources.
The in-memory cache budgets 8 MiB for original and normalized strings combined. When it fills up,
each new text is still checked in full. Every quote keeps its own verdict, line and excerpt.

Web pages are fetched at most once a second per site, so the first run over a document with hundreds of
links takes minutes. Use `--no-web` to check only DOIs and PMIDs. Quotes in PDFs are not checked yet.
For JavaScript-rendered single-page apps (SPAs) where plain HTTP returns an empty shell, see the optional local
[Moli](https://github.com/lexmount/moli) headless rendering & `claimcite.bundle/v1` example in
[`docs/moli-spa-verification.md`](docs/moli-spa-verification.md) ([`examples/moli_spa_verify.py`](examples/moli_spa_verify.py)) — core `claimcite` stays zero-dependency stdlib-only.

### Local XERJ span verification (`xerj://`)

`claimcite` verifies host-free local knowledge-base evidence handles emitted by [`kbwall`](https://github.com/wasabihu/kbwall) against a local [`XERJ`](https://github.com/xerj-org/xerj) node (still zero runtime dependencies, Python 3.10+ stdlib only):

- **Shared URI contract** (strictly no `host:port` inside documents):
  - `xerj://<index>/<doc_id>#b=<byte_start>[-<byte_end>][&f=<field>]`
  - `xerj://<index>/<doc_id>#c=<char_start>[-<char_end>][&f=<field>]`
  - `xerj://<index>/<doc_id>#offset=<byte_start>[&f=<field>]` (alias for `#b=<byte_start>`)
  - When `f=` is omitted, `_source` text fields are probed deterministically in order: `text -> body -> content -> code`.

```bash
# Point to your local loopback XERJ node (never auto-probed when unset)
claimcite check notes.md --xerj-url http://127.0.0.1:9200
XERJ_URL=http://127.0.0.1:9200 claimcite check notes.md --format json
```

- **CLI flags & precedence**: `--xerj-url` > `XERJ_URL`; credentials follow `--xerj-api-key` > `XERJ_AUTH` (preserves `ApiKey`/`Bearer`) > `XERJ_API_KEY` (auto-prefixed `ApiKey `) > `<xerj_data_dir>/admin.key` (`--xerj-data-dir` / `XERJ_DATA_DIR`). Optional guards: `--xerj-allow-remote` (forces `https://` unless `--xerj-allow-insecure-http` is also passed) and `--xerj-strict-whitespace`.
- **Hard security & privacy boundaries**: loopback-only by default (`127.0.0.1`, `::1`, `localhost`), explicit proxy bypass (`ProxyHandler({})`), all `3xx` redirects blocked, 10 MiB hard response cap, read-only batch `POST /_mget` (fallback `GET /{index}/_doc/{doc_id}`), and **never writes local XERJ documents into the 30-day SQLite registry cache**.
- **MCP isolation**: when running `claimcite mcp`, XERJ settings are read strictly from process environment variables (`XERJ_URL`, `XERJ_AUTH`, `XERJ_API_KEY`, `XERJ_DATA_DIR`) and are never exposed as MCP tool arguments.

### In CI: GitHub Action

```yaml
# .github/workflows/citations.yml
on: [push, pull_request]
jobs:
  claimcite:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: wasabihu/claimcite@v0.11.1
        with:
          files: "docs/**/*.md"  # default: every Markdown file
          fail-on: error         # or: warning, never
          web: "true"            # "false" checks DOIs and PMIDs only
          search: "true"         # "false" skips title search for references without a DOI
```

The report also appears in the job summary. Runs on Linux and macOS runners.

### Before each commit: pre-commit

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/wasabihu/claimcite
    rev: v0.11.1
    hooks:
      - id: claimcite
        # args: [--no-web]   # faster: skip ordinary web links
```

Every changed Markdown file is checked; the commit stops when a citation has an error. You can also pass
several files on the command line: `claimcite check docs/*.md`, or a whole folder: `claimcite check docs/`.

### MCP server & Agent Skill

`claimcite` ships with a zero-dependency stdio [Model Context Protocol](https://modelcontextprotocol.io/) server (`claimcite mcp`) exposing `check_citations` and `check_files`:

```json
{
  "mcpServers": {
    "claimcite": {
      "command": "uvx",
      "args": ["claimcite", "mcp"]
    }
  }
}
```

A ready-to-use Agent Skill guide lives in [`skills/claimcite/SKILL.md`](skills/claimcite/SKILL.md), and an automatic `PostToolUse` hook template for Claude Code / Cursor / Codex lives in [`examples/hooks/`](examples/hooks/claude-code-settings.json). To confine `check_files` to specific workspace directories, set `CLAIMCITE_ALLOWED_ROOT` (one or more directories separated by `os.pathsep`) in the MCP server's process environment; see [SECURITY.md](SECURITY.md) for the full threat model and security guarantees.

#### Hosted Remote MCP & HTTP API (No Local Python Needed)

Self-hosting `claimcite` via CLI, stdio MCP, or the browser checker is always 100% free and MIT-licensed. If you are wiring **n8n, Make, Zapier, or cloud AI agents** that cannot spawn local Python stdio servers, a hosted Streamable HTTP MCP & batch API build is available on Apify Store: [**ClaimCite Citation & Quote Verifier (Apify)**](https://apify.com/schematic_boletus_5iu/claimcite-citation-verifier) (pay-per-event starting at `$0.004`/citation; Apify's `$5` monthly free credit covers ~1,250 verified citations):

```json
{
  "mcpServers": {
    "claimcite": {
      "url": "https://schematic-boletus-5iu--claimcite-citation-verifier.apify.actor/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_APIFY_TOKEN>"
      }
    }
  }
}
```

### Offline benchmark

Run the 30-case fixture-backed benchmark locally (zero network calls):

```bash
uv run python benchmarks/run.py
```

See [`benchmarks/README.md`](benchmarks/README.md) for case coverage and a separate
[full-text timing comparison](benchmarks/README.md#full-text-performance) that checks for changes in the JSON report.

## Roadmap

Each item is a self-contained piece of work. Pick one and open an issue to say you're on it.

- [x] **Web links**: check that the page is alive and contains the quoted text
- [x] **References without identifiers**: find them by title (Crossref, PubMed)
- [x] **Retractions**: flag retracted papers via Crossref (`updated-by` / `relation`) and PubMed (`Retracted Publication`)
- [ ] **More registries**: Semantic Scholar, CNKI/Wanfang metadata (`OpenAlex`, `arXiv`, and DataCite `10.48550/arXiv.*` are supported)
- [x] **Full text**: look for quotes in open-access full text (PubMed Central, Europe PMC), not only abstracts
- [ ] **Support check**: does the source support the sentence? Pluggable LLM judge, local models first
- [x] **Benchmark**: offline 30-case fixture benchmark in [`benchmarks/`](benchmarks/README.md) (more public corpora welcome)
- [x] **Numbered & LaTeX citations**: `[1]`, `[1-3]`, `[^1]`, and `\cite{key}` linked to reference lists or `.bib` files (including missing-entry & uncited-entry detection)
- [x] **Author cross-checking & BibTeX/LaTeX**: `.bib`/`.tex` native support, conservative surname cross-checking, `--diff` incremental git scoping, SARIF 2.1.0, GitHub PR annotations, compact `--format agent` output, and `PostToolUse` hook template
- [ ] **More input formats**: Word / PDF input
- [x] **Integrations**: GitHub Action, pre-commit hook, stdio MCP server (`claimcite mcp`), Agent Skill
- [ ] Browser extension
- [x] **Caching** between runs (30-day on-disk cache, `--no-cache` to bypass)
- [ ] Faster batch lookups

## Verified XERJ Open Ecosystem

| Stage | Project | Role |
|---|---|---|
| **1. Capture** | **[`wasabihu/sessfork`](https://github.com/wasabihu/sessfork)** | Silent background Chromium auth fork (`sessfork-mcp` / `sessfork-browser`) and secret-redacting authenticated web ingestion into local XERJ. |
| **2. Search Engine & Open Models** | **[`xerj-org/xerj`](https://github.com/xerj-org/xerj)**<br>**[`wasabihu/xerj-bilingual-fin-law-384`](https://huggingface.co/wasabihu/xerj-bilingual-fin-law-384)** *(MIT)*<br>**[`wasabihu/VeriCorpus-Reranker-0.6B`](https://huggingface.co/wasabihu/VeriCorpus-Reranker-0.6B)** *(Apache-2.0)* | Single-binary Rust ES-compatible search engine paired with compact bilingual CJK/EN financial & legal embedding and cross-encoder reranker models. |
| **3. Read-Only Agent Firewall** | **[`wasabihu/kbwall`](https://github.com/wasabihu/kbwall)** | `~1 MB` air-gapped, loopback-only read-only Rust MCP firewall for XERJ that emits canonical `xerj://` byte-span evidence handles. |
| **4. Citation & Corpus Verification** | **[`wasabihu/claimcite`](https://github.com/wasabihu/claimcite)**<br>**[`wasabihu/vericorpus`](https://github.com/wasabihu/vericorpus)** | Zero-dependency citation & `xerj://` UTF-8 span verifier paired with audit-grade statutory, financial, and clinical retrieval corpora. |

## Related project

Looking to build a minimal, audited AI agent runtime in Python? Check out our sister project: **[cairnkit](https://github.com/wasabihu/cairnkit)** (includes a citation-verifying tool example wired cleanly with `claimcite`).

## Contributing

Contributions of every size are welcome, including AI-assisted ones. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT

<!-- mcp-name: io.github.wasabihu/claimcite -->
