# Security Policy

`claimcite` reads local documents, queries public scholarly registries and cited web pages, optionally verifies local `xerj://` evidence spans, and exposes a stdio MCP server (`claimcite mcp`). Because citations and documents often come from untrusted or AI-generated sources, security boundaries are enforced in code rather than left to prompts.

## Reporting a Vulnerability

Please **do not open a public issue** for security vulnerabilities.

Report vulnerabilities privately through GitHub Security Advisories:
https://github.com/wasabihu/claimcite/security/advisories/new

Please include the affected version or commit, your OS and Python version, and minimal reproduction steps. You can expect an initial response within 7 days.

## Threat Model

### What `claimcite` is designed to protect against

- **Prompt-injected MCP tool arguments escalating local access**:
  - `check_files` in `src/claimcite/mcp.py` enforces `additionalProperties: false` and reads `CLAIMCITE_ALLOWED_ROOT` and `XERJ_*` configuration strictly from the server's process environment — never from MCP tool arguments.
  - **Symlink suffix-bypass & special-file reads**: for both direct paths and directory walks, `check_files` canonicalizes paths, checks that both the given and resolved target suffixes are in `DOCUMENT_SUFFIXES` (`.md`, `.markdown`, `.txt`, `.bib`, `.tex`), opens the canonical target with `O_RDONLY | O_NOFOLLOW | O_NONBLOCK` (where supported by the OS), enforces a `10 MiB` file-size cap, and verifies `stat.S_ISREG` on the opened descriptor before reading. Symlinks such as `fake.md -> ~/.ssh/id_rsa`, `fake.bib -> .env`, or `fake.tex -> /etc/hosts`, as well as FIFOs and device files, are rejected without reading their contents or leaking the resolved target path.
  - **LaTeX bibliography LFI confinement (`src/claimcite/bibtex.py`, `src/claimcite/workspace.py`)**: LaTeX `\input` and `\include` directives are never followed. Companion `.bib` files referenced by `\bibliography{...}` or `\addbibresource{...}` must be relative `.bib` paths confined to the `.tex` file's directory tree (and `CLAIMCITE_ALLOWED_ROOT` when set), rejecting absolute paths, `..` traversal, control characters, and escaping or non-`.bib` symlinks fail-closed.
  - **Git diff isolation (`src/claimcite/gitdiff.py`)**: `--diff` is strictly CLI-only and is never exposed as an MCP tool argument. `git` is invoked with `shell=False` and `validate_git_ref()` rejects flag-like refs starting with `-`, whitespace, and control characters to prevent option injection.
  - **Prompt-injection hardening in `--format agent` (`src/claimcite/report.py`)**: strips ANSI escape sequences and ASCII control characters from external registry titles, authors, and excerpts, caps field lengths, and includes an explicit `untrusted_data_notice`.
  - **Optional canonical root confinement (`CLAIMCITE_ALLOWED_ROOT`)**: when set (one or more directory paths separated by `os.pathsep`), `check_files` enforces fail-closed canonicalized containment (`Path.resolve().is_relative_to(root)`) across direct files, directories, companion `.bib` files, and directory walks. It blocks `../` traversal, path-prefix collisions (e.g. `/workspace/docs2` vs `/workspace/docs`), and symlinks escaping any allowed root, returning a uniform bilingual (EN/ZH) error without leaking whether outside files exist or what a symlink points to. If `CLAIMCITE_ALLOWED_ROOT` is set to an empty string, contains an empty path separator entry, or points to a nonexistent path or non-directory, `check_files` fails closed cleanly.
- **SSRF to local/private/metadata targets during registry and web checks (`src/claimcite/net.py`)**:
  - `_ensure_safe_url()` allows only `http` and `https` schemes (blocking `file://`, `ftp://`, `gopher://`, etc.), rejects `localhost` / `*.localhost`, and blocks any literal non-global IP (`127.0.0.0/8`, `::1`, RFC 1918 private ranges, cloud IMDS/link-local `169.254.169.254` / `fe80::/10`, IPv6 ULA `fc00::/7`, and literal `198.18.0.0/15`).
  - Before issuing a live request, `_ensure_safe_url(..., resolve_dns=True)` resolves the hostname via `socket.getaddrinfo()` and requires **every** resolved address to pass `_is_allowed_resolved_ip()` (preventing multi-record or dual-stack private-IP smuggling).
  - `_SafeRedirectHandler` re-validates every HTTP redirect target with the same scheme/host/DNS rules.
  - Responses are bounded to `MAX_BYTES = 10 MiB`, with 1 KiB binary early-exit on `%PDF-`, NUL bytes, and binary `Content-Type` prefixes (`application/pdf`, `application/zip`, `application/gzip`, `application/octet-stream`, `image/`, `audio/`, `video/`).
- **Private knowledge-base leakage or unauthorized mutation via `xerj://` (`src/claimcite/xerj.py`)**:
  - Host-free URI contract (`xerj://<index>/<doc_id>#b=...` / `#c=...` / `#offset=...`): documents never specify `host:port`, and `parse_xerj_uri()` rejects system indices (`_*`), path traversal (`.` / `..`), illegal characters (`/\*?#:`), whitespace, control characters, malformed percent-encoding, and unknown/duplicate fragment parameters.
  - Loopback-only by default (`localhost`, `127.0.0.0/8`, `::1`): remote hosts require explicit `--xerj-allow-remote` / `XERJ_ALLOW_REMOTE` and enforce `https://` unless `--xerj-allow-insecure-http` / `XERJ_ALLOW_INSECURE_HTTP` is also explicitly passed. Embedded URL credentials, query strings, and fragments are rejected.
  - `_build_xerj_opener()` bypasses `HTTP_PROXY` / `ALL_PROXY` / OS proxy settings (`urllib.request.ProxyHandler({})`) and blocks all `3xx` redirects (`_NoRedirectHandler`), so `Authorization` headers and loopback requests never leak to proxies or redirect targets.
  - Read-only requests only (`POST /_mget` in batches of 100, fallback `GET /{index}/_doc/{doc_id}`), bounded to `10 MiB` per response, and **never written to the 30-day SQLite registry cache**.
- **Offline `corpus://` MANIFEST.tsv verification confinement (`src/claimcite/corpus.py`)**:
  - Host-free URI contract (`corpus://<pack>/<rel_path_or_id>[#b=... | #c=... | #L...][&sha256=...]`); corpus root directories come strictly from CLI `--corpus-root` or process env `CLAIMCITE_CORPUS_ROOT` (never MCP tool arguments).
  - Rejects `..`, absolute paths, hidden path segments (`.` prefix), backslashes, and control characters in both URI targets and `MANIFEST.tsv` entries, verifies `Path.resolve().is_relative_to(pack_dir)`, opens every manifest (`≤ 50 MiB`) and target file (`≤ 10 MiB`) with `O_RDONLY | O_NOFOLLOW | O_NONBLOCK` + `stat.S_ISREG`, streams SHA-256 in 64 KiB chunks only for cited files, and **never writes local corpus files into the 30-day SQLite registry cache**.
- **Opt-in external verifier plugin isolation (`src/claimcite/verifiers.py`)**:
  - External `claimcite.verifiers` entry points are **disabled by default** (zero automatic third-party code loading). Plugins load only when explicitly allowlisted via CLI `--enable-plugin` or process env `CLAIMCITE_PLUGINS` (never MCP tool arguments), fail closed on invalid or missing plugin names, and cannot override reserved core schemes (`doi`, `pmid`, `arxiv`, `url`, `http`, `https`, `xerj`, `corpus`, `text`, `marker`).
- **Tamper-evident audit bundles (`src/claimcite/bundle.py`)**:
  - `--bundle` writes document SHA-256 digests and structured findings (never raw private documents), sealed with canonical JSON SHA-256 for offline verification via `claimcite verify-bundle`.
- **Credential persistence & concurrent cache safety (`src/claimcite/cache.py`)**:
  - `cache_key()` strips `api_key` and `mailto` query parameters before writing to `~/.cache/claimcite/v1/cache.sqlite3`. Failed lookups and local `xerj://` responses are never cached.
  - SQLite uses `PRAGMA journal_mode = WAL` (falling back gracefully on filesystems without WAL) and `PRAGMA busy_timeout = 5000`, and degrades gracefully on transient lock contention instead of permanently disabling the cache.

### Known Trade-offs and Limitations

- **DNS-rebinding TOCTOU in `src/claimcite/net.py`**: Because Python's stdlib `urllib.request` resolves DNS again when opening the TCP socket, a TOCTOU window exists between `_ensure_safe_url()` calling `socket.getaddrinfo()` and `urllib` connecting. A hostile authoritative nameserver using TTL `0` can return a public IP during preflight and a private/loopback IP during socket connect. When running `claimcite` over untrusted documents in sensitive environments, pass `--no-web` (or `web: false` in MCP) and enforce egress isolation at the firewall, container, or proxy layer.
- **RFC 2544 TUN Fake-IP range (`198.18.0.0/15`)**: `_is_allowed_resolved_ip()` permits `198.18.0.0/15` **only** when returned by DNS for a hostname (literal `198.18.x.x` URLs remain blocked). This avoids breaking hosts running local TUN / Fake-IP DNS proxies that map real public domains onto `198.18.0.0/15`. On networks that host real internal services inside `198.18.0.0/15`, domain names resolving to that range are not blocked by `claimcite`.
- **`CLAIMCITE_ALLOWED_ROOT` is opt-in for backwards compatibility**: When `CLAIMCITE_ALLOWED_ROOT` is unset, `claimcite mcp` `check_files` can read any regular `.md`, `.markdown`, `.txt`, `.bib`, or `.tex` file accessible to the current OS user (while still enforcing symlink suffix and `S_ISREG` checks). Set `CLAIMCITE_ALLOWED_ROOT` whenever connecting `claimcite mcp` to an agent working with untrusted prompts or repositories.

### What `claimcite` does NOT protect against

- **Malware or same-user local processes**: Any process running as your OS user already shares your filesystem permissions, environment variables, and cache directory.
- **Outbound citation metadata disclosure**: Checking DOIs, PMIDs, arXiv IDs, titles, or web links sends those identifiers/queries to public registries or cited hosts unless `--no-web` and `--no-search` are used.
- **Indirect prompt injection in fetched content**: Citation reports echo registry titles, quoted text, and matched excerpts as plain data. Downstream AI agents consuming `claimcite` output must treat report contents as untrusted data, not instructions.
- **Semantic entailment or paraphrase fraud**: `claimcite` checks existence, retractions, title/year consistency, reference-list integrity, and verbatim quotes — not whether a source semantically supports an unquoted claim.

## Not Tested ≠ Clean

Automated unit and fixture tests (`uv run pytest`, `uv run python benchmarks/run.py`) verify offline parsing, SSRF URL/DNS/redirect guards (with mocked DNS/HTTP), `xerj://` URI/loopback/no-redirect/no-cache guarantees, and MCP `check_files` symlink and `CLAIMCITE_ALLOWED_ROOT` confinement on POSIX filesystems.

The following areas are **not** covered by automated verification in this repository and must not be assumed immune:

- Live-network DNS-rebinding race attacks against Python `urllib.request` socket connections.
- Real Windows host edge cases (NTFS directory junctions, symlink/reparse-point privilege differences, drive-relative paths, or `O_NOFOLLOW` absence on Windows).
- Host-level or container-level sandboxing (seccomp, AppArmor, network namespaces).
- Custom TLS certificate pinning or enterprise MITM proxies when `--xerj-allow-remote` is enabled.
- Adversarial fuzzing of Python's stdlib `urllib`, `xml.etree.ElementTree`, and `html.parser` against malformed hostile network payloads.
- **Multi-process heavy write contention** across distinct OS processes sharing `cache.sqlite3` (in-process multi-threaded WAL contention and transient lock degradation are tested).

## Recommended Hardening

- Set `CLAIMCITE_ALLOWED_ROOT` to your project's documentation directory when running `claimcite mcp` with AI coding agents.
- Use `--no-web` (or `web: false`) in CI pipelines or high-security environments where outbound arbitrary HTTP fetches are unwanted.
- Keep `XERJ_URL` on loopback (`http://127.0.0.1:<port>`) and pass credentials only through process environment variables or a `0600` `admin.key` file.

## Supported Versions

Only the latest release receives security fixes.
