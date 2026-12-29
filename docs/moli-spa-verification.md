# Optional Moli Headless SPA Verification

`claimcite` verifies static web pages using pure Python 3.10+ standard library HTTP (`urllib`), with `dependencies = []` and zero browser runtime requirements.

However, many modern academic portals, statutory/regulatory viewers, and investor disclosure pages are client-side Single-Page Applications (SPAs): a plain HTTP `GET` only receives an empty shell such as `<div id="app">Loading…</div>`, while the actual cited text is injected by JavaScript after `fetch()`. As a result, plain HTTP quote verification cannot see the rendered text and reports a missing-quote warning.

[`examples/moli_spa_verify.py`](../examples/moli_spa_verify.py) is a standalone, zero-dependency bridge that optionally invokes the local [`moli`](https://github.com/lexmount/moli) headless browser CLI to render JS-driven pages, feeds the rendered DOM into `claimcite` for deterministic quote checking, and seals the audit verdict into a tamper-evident `claimcite.bundle/v1` JSON proof bundle verifiable completely offline.

## Architecture

```text
target URL / Markdown draft
  │
  ├─► Python SSRF & scheme check (http/https only, blocks private/loopback/metadata IPs)
  ├─► robots.txt check via plain HTTP (never spawns a browser on Disallow)
  ├─► Optional local `moli fetch --dump html --wait networkidle --fail
  │        --block-private-networks --block-host-file-access -- <URL>`
  ├─► claimcite deterministic quote matching (`web.check_page` via `MoliLookup`)
  └─► Optional `claimcite.bundle/v1` SHA-256 seal → offline `claimcite verify-bundle --check-docs`
```

Core `claimcite` stays strictly pure stdlib (`dependencies = []`) and never spawns a browser during normal `claimcite check` runs. Static web pages, DOIs, PMIDs, arXiv IDs, `xerj://`, and `corpus://` citations do not need Moli.

## Prerequisites

- Python 3.10+ with `claimcite` (from a source checkout or installed via `pipx` / `uv tool`)
- Optional: local [`moli`](https://github.com/lexmount/moli) CLI on `PATH` (verified on `moli 1.1.37`)

If `moli` is not installed, `examples/moli_spa_verify.py` exits with code `2` and prints installation and static-fallback guidance instead of failing obscurely.

## Quickstart: Self-Contained End-to-End Demo

Run the reproducible local SPA demo (starts an ephemeral `127.0.0.1` HTTP server, compares plain `urllib` vs. Moli rendering, seals `claimcite.bundle/v1`, verifies it offline, and proves 1-byte tamper detection on both the bundle JSON and the citing Markdown document):

```bash
python3 examples/moli_spa_verify.py --demo
```

Observed output (`moli 1.1.37`):

```text
[demo] Local SPA server listening at http://127.0.0.1:51763/report
[1/4] Plain urllib baseline -> status=warning quote_found=False visible_shell='Clinical Bulletin SPA Loading clinical bulletin...'
[2/4] Moli headless render  -> status=ok quote_found=True excerpt='Automated citation verification reduced fabricated references by 94.6% across 1,280 drafts.'
[3/4] Offline verify-bundle -> valid=True schema=claimcite.bundle/v1 docs_checked=1 sha256=e4991553d455d45f
[4/4] 1-byte tamper checks  -> bundle_tamper_caught=True doc_tamper_caught=True
[demo] PASS: SPA rendered via Moli, verified by claimcite, sealed & tamper-checked.
```

## Real-World Usage

### 1. Verify quotes on a public JS-rendered SPA URL

```bash
python3 examples/moli_spa_verify.py \
  --url https://example.org/spa-bulletin \
  --quote "Exact sentence rendered by client-side JavaScript" \
  --wait networkidle \
  --bundle spa-audit.bundle.json

# Verify the proof bundle offline later
claimcite verify-bundle spa-audit.bundle.json
```

If the page renders asynchronously after a specific container mounts, pass `--wait-selector "article"` or `--wait domstable`.

### 2. Verify a Markdown document containing mixed citations

```bash
python3 examples/moli_spa_verify.py \
  --markdown draft.md \
  --lang en \
  --bundle draft-audit.bundle.json

# Re-verify both bundle integrity and that draft.md has not changed
claimcite verify-bundle draft-audit.bundle.json --check-docs
```

In `--markdown` mode, `MoliLookup` routes only `http://`/`https://` page fetches to Moli; DOIs, PMIDs, arXiv IDs, Crossref/OpenAlex/PubMed metadata, and `/robots.txt` stay on standard HTTP.

## Security & Honest Boundaries

- **Two-layer SSRF protection**: Public mode rejects non-`http(s)` schemes, embedded credentials, `localhost`, private/link-local/cloud-metadata IPs, and DNS resolutions to non-public IPs in Python **before** launching Moli, and also passes `--block-private-networks` and `--block-host-file-access` directly to `moli fetch` so client-side or HTTP redirects cannot reach private networks or local files.
- **Scoped `--demo` loopback**: `--demo` permits loopback requests **only** to the exact `http://127.0.0.1:<ephemeral_port>` server spawned for that run; no CLI flag disables SSRF guards for user URLs.
- **No shell interpolation & bounded output**: `moli` is executed via `subprocess.run(argv, ...)` with `--` terminating options, a bounded timeout (`1,000–120,000 ms`), and a `10 MiB` HTML cap.
- **What this does not do**: It does not check paraphrases (only quoted text), does not bypass authentication walls or CAPTCHAs, and does not replace default zero-browser `claimcite check` for ordinary static web pages.
