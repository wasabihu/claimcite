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

## 2. Optional Local `xerj://` Evidence Verification

Pass `XERJ_URL` (loopback-only by default) via process environment variables — never as tool arguments:

```json
{
  "mcpServers": {
    "claimcite": {
      "command": "uvx",
      "args": ["claimcite", "mcp"],
      "env": {
        "XERJ_URL": "http://127.0.0.1:9200"
      }
    }
  }
}
```

## Tools Exposed (`readOnlyHint: true`, `destructiveHint: false`)

- `check_citations`: Verify every DOI, PMID, arXiv ID, `xerj://` span, web link, or title reference in a Markdown or plain-text string.
- `check_files`: Verify citations across one or more local `.md`, `.markdown`, or `.txt` files or directories (`format: "md" | "json"`, `lang: "en" | "zh"`).
