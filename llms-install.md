# claimcite MCP installation

*For AI agents and developers connecting `claimcite` to an MCP client.*

`claimcite` is a zero-dependency citation and verbatim quote verifier (Python 3.10+ stdlib only). Its read-only stdio MCP server (`claimcite mcp`) verifies DOIs, PMIDs, arXiv IDs, web quotes, retractions, reference-list consistency, and local `xerj://` byte-span evidence handles emitted by [`kbwall`](https://github.com/wasabihu/kbwall).

## 1. Connect via `uvx` (Zero Global Install)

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

Or register directly from the CLI:

```bash
claude mcp add claimcite -- uvx claimcite mcp
codex mcp add claimcite -- uvx claimcite mcp
```

## 2. Optional Environment Hardening (`CLAIMCITE_ALLOWED_ROOT` & Local `xerj://`)

Pass optional workspace confinement (`CLAIMCITE_ALLOWED_ROOT`, one or more directories separated by `os.pathsep`) and local XERJ settings (`XERJ_URL`, loopback-only by default) strictly via process environment variables — never as tool arguments:

```json
{
  "mcpServers": {
    "claimcite": {
      "command": "uvx",
      "args": ["claimcite", "mcp"],
      "env": {
        "CLAIMCITE_ALLOWED_ROOT": "/path/to/workspace/docs",
        "XERJ_URL": "http://127.0.0.1:9200"
      }
    }
  }
}
```

When `CLAIMCITE_ALLOWED_ROOT` is set, `check_files` enforces fail-closed canonicalized path containment for both direct files and directory walks, rejecting `..` traversal, escaping symlinks, non-regular files, and invalid/nonexistent roots. See [SECURITY.md](SECURITY.md) for the full threat model.

## Tools Exposed (`readOnlyHint: true`, `destructiveHint: false`)

- `check_citations`: Verify every DOI, PMID, arXiv ID, `xerj://` or `corpus://` span, web link, BibTeX entry, or title reference in a Markdown, BibTeX, or plain-text string.
- `check_files`: Verify citations across one or more local `.md`, `.markdown`, `.txt`, `.bib`, or `.tex` files or directories (`format: "md" | "json" | "agent"`, `lang: "en" | "zh"`).
