---
name: claimcite
description: Verify citations, DOIs, PMIDs, arXiv IDs, quotes, retractions, and unlinked bibliography entries in Markdown or plain-text drafts with zero external dependencies. Use before delivering articles, health/science writing, research notes, or AI-generated drafts containing references.
---

# claimcite — Citation Verification Skill

Use `claimcite` to verify that every citation in a draft actually exists, matches the title and year written next to it, has not been retracted, and supports any quoted text.

## When to run it

- Before finalizing an AI-drafted article, literature summary, psychology/medical explainer, or technical blog post that cites papers, DOIs, PMIDs, arXiv preprints, or web links.
- Whenever a document ends with a reference list (`## References`, `参考文献`, `Sources`) whose entries have no DOIs (AI-hallucinated references most often appear here).

## How to run it

### Option 1 — CLI (no API key required)

```bash
# Check one or more files (English or Chinese Markdown report; supports .md, .txt, .bib, .tex)
claimcite check draft.md
claimcite check paper.tex --lang zh

# Incremental git diff mode (only checks added/modified lines & referenced entries)
claimcite check --diff origin/main

# Fast mode: check DOIs, PMIDs, arXiv IDs, and reference lists (skip ordinary web pages)
claimcite check draft.md --no-web

# Compact machine-readable agent output (token-efficient, ANSI/control-char sanitized)
claimcite check draft.md --format agent

# Machine-readable JSON or SARIF 2.1.0 (for scripts, CI, and Code Scanning)
claimcite check draft.md --format json
claimcite check paper.tex --format sarif

# Verify offline MANIFEST.tsv corpus spans (corpus://) and seal an audit bundle
claimcite check memo.md --corpus-root ./corpora --bundle audit.bundle.json
claimcite verify-bundle audit.bundle.json --check-docs

# Verify local xerj:// evidence spans (loopback-only by default; never cached to SQLite)
claimcite check draft.md --xerj-url http://127.0.0.1:9200
```

Exit codes:
- `0`: No failing findings under `--fail-on` (default `error`).
- `1`: One or more findings matched `--fail-on`.
- `2`: Input file could not be read or no documents matched.

### Option 2 — MCP server (`claimcite mcp`)

Add `claimcite` as a stdio MCP server in Claude Code, Codex, Cursor, or Antigravity:

```json
{
  "mcpServers": {
    "claimcite": {
      "command": "claimcite",
      "args": ["mcp"]
    }
  }
}
```

Or without global installation using `uvx`:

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

Exposed read-only MCP tools:
- `check_citations(text, format="md", lang="en", web=True, search=True, no_cache=False)`
- `check_files(paths, format="md", lang="en", web=True, search=True, no_cache=False)`

For `xerj://` span verification over MCP, set `XERJ_URL` (and optionally `XERJ_AUTH`, `XERJ_API_KEY`, or `XERJ_DATA_DIR`) in the MCP server's process environment; XERJ node parameters are intentionally never accepted as MCP tool arguments.

## How to interpret findings and fix the draft

- **Error (`exists: false`, `title_match: "mismatch"`, `retracted: true`, `kind: "marker"`, `uncited: true`, `xerj.state: "quote_mismatch" | "offset_out_of_range" | "doc_not_found" | "field_missing" | "invalid_uri"`)**: High-confidence problem. Replace or remove the nonexistent identifier, fix a swapped DOI/arXiv ID attached to the wrong paper, remove/replace a retracted paper (unless intentionally citing its retraction notice), fix a dangling numbered/footnote citation (`kind: "marker"`) or uncited reference entry (`uncited: true`), or fix a tampered quote / invalid byte span in a `xerj://` citation.
- **Warning (`not_found`, `year_match: false`, `quote_missing`, `web.state: "dead"`)**: Needs human check. An unlinked reference may use an alternate title spelling, a quote may appear only in a paywalled full text (when not in open-access PMC/Europe PMC), or a website may block bots.
- **Not checked (`cjk`, `book`, `search_off`, `web.state: "blocked"`, `xerj.state: "xerj_unconfigured" | "auth_error" | "network_error"`)**: Expected when citing Chinese-language journals (CNKI/Wanfang have no open API), books, pages disallowed by `robots.txt`, or `xerj://` spans when no local XERJ node/auth is configured. Do **not** treat Chinese paraphrases of English papers as missing quotes (`found_in_abstract: null` is expected).
- **Important limit**: Unquoted paraphrases are not checked by `claimcite`; only direct quotes in `"..."`, `“...”`, or `「...」` are matched against abstracts (PubMed, Crossref, OpenAlex `abstract_inverted_index`, arXiv), open-access full text (PMC/Europe PMC), or pages.
