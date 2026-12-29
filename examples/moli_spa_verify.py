#!/usr/bin/env python3
"""Optional Moli headless browser bridge for JS-rendered SPA citation verification.

Why this exists:
    Plain HTTP (`urllib`) only sees an empty shell (e.g. ``<div id="app"></div>``)
    on client-side rendered Single-Page Applications (SPAs), so verbatim web quote
    checks fail on dynamic academic portals, statutory viewers, and earnings pages.

    This standalone, zero-dependency script uses the optional local ``moli`` CLI
    (https://github.com/lexmount/moli) to render SPA URLs, hands the rendered DOM
    to ``claimcite`` for deterministic quote verification, and seals the verdict
    into an offline, tamper-evident ``claimcite.bundle/v1`` JSON proof bundle.

Core ``claimcite`` stays strictly pure Python 3.10+ stdlib (``dependencies = []``).

Usage:
    # 1. Self-contained end-to-end demo (local ephemeral SPA server + tamper test)
    python3 examples/moli_spa_verify.py --demo

    # 2. Verify a verbatim quote against a public JS-rendered SPA URL
    python3 examples/moli_spa_verify.py \\
        --url https://example.org/spa-report \\
        --quote "exact sentence rendered by JavaScript" \\
        --bundle audit.bundle.json

    # 3. Verify a Markdown draft whose web links require JS rendering
    python3 examples/moli_spa_verify.py \\
        --markdown draft.md \\
        --bundle audit.bundle.json
"""

from __future__ import annotations

import argparse
import http.server
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO
from urllib.parse import urlparse

# Allow running directly from a source checkout without installing the package first.
_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if _REPO_SRC.is_dir() and str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from claimcite.bundle import dumps_bundle, verify_bundle_file
from claimcite.check import check_documents
from claimcite.net import NotFound, _ensure_safe_url, http_get
from claimcite.report import to_json, to_markdown
from claimcite.sources import Lookup
from claimcite.web import _TextExtractor

MAX_RENDERED_BYTES = 10 * 1024 * 1024
DEFAULT_WAIT_MODE = "networkidle"
DEFAULT_TIMEOUT_MS = 15_000
MIN_TIMEOUT_MS = 1_000
MAX_TIMEOUT_MS = 120_000
ALLOWED_WAIT_MODES = frozenset(
    {"networkidle", "domstable", "idle", "load", "domcontentloaded", "done"}
)

DEMO_TITLE = "2026 Clinical & Statutory Verification Bulletin"
DEMO_QUOTE = (
    "Automated citation verification reduced fabricated references by 94.6% across 1,280 drafts."
)
DEMO_SHELL_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Clinical Bulletin SPA</title>
</head>
<body>
  <div id="app">Loading clinical bulletin...</div>
  <script>
    fetch("/api/report.json")
      .then(function (resp) { return resp.json(); })
      .then(function (data) {
        var root = document.getElementById("app");
        var article = document.createElement("article");
        var h1 = document.createElement("h1");
        h1.textContent = data.title;
        var p = document.createElement("p");
        p.textContent = data.body;
        article.appendChild(h1);
        article.appendChild(p);
        root.innerHTML = "";
        root.appendChild(article);
      });
  </script>
</body>
</html>
"""


class MoliNotFoundError(RuntimeError):
    """Raised when the optional ``moli`` CLI binary is not available."""


class UnsafeTargetUrlError(ValueError):
    """Raised when a target URL violates scheme or SSRF safety rules."""


class MoliRenderError(RuntimeError):
    """Raised when ``moli fetch`` fails to render a target page."""


def _has_control_or_space(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 or ch.isspace() for ch in value)


def _is_exact_demo_loopback(url: str, allowed_loopback_origin: str | None) -> bool:
    if not allowed_loopback_origin:
        return False
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    return (
        parsed.scheme == "http"
        and parsed.hostname == "127.0.0.1"
        and origin == allowed_loopback_origin
    )


def validate_target_url(
    url: str,
    *,
    resolve_dns: bool = True,
    allowed_loopback_origin: str | None = None,
) -> str:
    """Validate that *url* is a safe public http(s) URL (or the active ``--demo`` origin)."""
    if not isinstance(url, str) or not url:
        raise UnsafeTargetUrlError("URL must be a non-empty string")
    if _has_control_or_space(url):
        raise UnsafeTargetUrlError("URL must not contain whitespace or control characters")
    if url.startswith("-"):
        raise UnsafeTargetUrlError("URL must not start with '-'")

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise UnsafeTargetUrlError(f"unsupported URL scheme: {parsed.scheme or 'none'}")
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeTargetUrlError("URLs with embedded credentials are not allowed")
    if not parsed.netloc or not parsed.hostname:
        raise UnsafeTargetUrlError("URL is missing a host")

    if _is_exact_demo_loopback(url, allowed_loopback_origin):
        return url

    try:
        _ensure_safe_url(url, resolve_dns=resolve_dns)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise UnsafeTargetUrlError(str(exc)) from exc
    return url


def resolve_moli_binary(moli_bin: str = "moli") -> str:
    """Return the resolved path to ``moli``, or raise a clear actionable error."""
    found = shutil.which(moli_bin)
    if found:
        return found
    raise MoliNotFoundError(
        f"Optional headless browser '{moli_bin}' was not found on PATH.\n"
        "  - Static web pages do not need Moli: run `claimcite check <file>` directly.\n"
        "  - For JS-rendered SPAs, install Moli (https://github.com/lexmount/moli) "
        "or pass `--moli-bin /path/to/moli`."
    )


def build_moli_command(
    url: str,
    *,
    moli_bin: str = "moli",
    wait_mode: str = DEFAULT_WAIT_MODE,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    wait_selector: str | None = None,
    block_private_networks: bool = True,
) -> list[str]:
    """Construct an argv list for ``moli fetch`` without shell interpolation."""
    if wait_mode not in ALLOWED_WAIT_MODES:
        allowed = ", ".join(sorted(ALLOWED_WAIT_MODES))
        raise ValueError(f"invalid wait mode {wait_mode!r}; expected one of: {allowed}")
    if not (MIN_TIMEOUT_MS <= timeout_ms <= MAX_TIMEOUT_MS):
        raise ValueError(
            f"timeout_ms must be between {MIN_TIMEOUT_MS} and {MAX_TIMEOUT_MS}, got {timeout_ms}"
        )
    if wait_selector is not None and (
        not wait_selector.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in wait_selector)
    ):
        raise ValueError("wait_selector must be non-empty and free of control characters")

    cmd = [
        moli_bin,
        "fetch",
        "--dump",
        "html",
        "--wait",
        wait_mode,
        "--fail",
        "--block-host-file-access",
        "--http-max-response-size",
        str(MAX_RENDERED_BYTES),
        "--timeout-ms",
        str(timeout_ms),
    ]
    if block_private_networks:
        cmd.append("--block-private-networks")
    if wait_selector is not None:
        cmd.extend(["--wait-selector", wait_selector])
    cmd.extend(["--", url])
    return cmd


def render_with_moli(
    url: str,
    *,
    moli_bin: str = "moli",
    wait_mode: str = DEFAULT_WAIT_MODE,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    wait_selector: str | None = None,
    resolve_dns: bool = True,
    allowed_loopback_origin: str | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> str:
    """Validate *url*, render it via local ``moli fetch --dump html``, and return HTML."""
    safe_url = validate_target_url(
        url,
        resolve_dns=resolve_dns,
        allowed_loopback_origin=allowed_loopback_origin,
    )
    resolved_bin = resolve_moli_binary(moli_bin)
    is_demo = _is_exact_demo_loopback(safe_url, allowed_loopback_origin)
    cmd = build_moli_command(
        safe_url,
        moli_bin=resolved_bin,
        wait_mode=wait_mode,
        timeout_ms=timeout_ms,
        wait_selector=wait_selector,
        block_private_networks=not is_demo,
    )
    try:
        proc = runner(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=(timeout_ms / 1000.0) + 10.0,
        )
    except subprocess.TimeoutExpired as exc:
        raise MoliRenderError(f"moli timed out after {timeout_ms}ms") from exc
    except OSError as exc:
        raise MoliRenderError(f"failed to launch moli: {exc}") from exc

    stderr_first = (proc.stderr or "").strip().splitlines()
    reason = stderr_first[0] if stderr_first else f"exit code {proc.returncode}"
    if proc.returncode == 22 and "HTTP status 404" in (proc.stderr or ""):
        raise NotFound(safe_url)
    if proc.returncode != 0:
        raise MoliRenderError(f"moli fetch failed ({reason})")

    html = proc.stdout or ""
    if len(html.encode("utf-8")) > MAX_RENDERED_BYTES:
        raise MoliRenderError(f"rendered HTML exceeds {MAX_RENDERED_BYTES} bytes")
    return html


class MoliLookup(Lookup):
    """``Lookup`` subclass routing web page fetches through local Moli.

    DOI, PMID, arXiv, Crossref, OpenAlex, and ``/robots.txt`` continue using plain
    HTTP so heavy browser rendering is reserved strictly for target web pages.
    """

    def __init__(
        self,
        moli_fetch: Callable[[str], str],
        *,
        robots_http: Callable[[str], str] = http_get,
        http: Callable[[str], str] = http_get,
        workers: int = 1,
    ) -> None:
        super().__init__(http=http, workers=workers)
        self._moli_fetch = moli_fetch
        self._robots_http = robots_http

    def web_http(self, url: str) -> str:
        with self._web_lock:
            if url in self._web_cache:
                cached = self._web_cache[url]
                if isinstance(cached, BaseException):
                    raise cached
                return cached
        try:
            if urlparse(url).path == "/robots.txt":
                body = self._robots_http(url)
            else:
                body = self._moli_fetch(url)
        except BaseException as exc:
            with self._web_lock:
                self._web_cache[url] = exc
            raise
        with self._web_lock:
            self._web_cache[url] = body
        return body


def _wrap_quote(raw_quote: str) -> str:
    cleaned = " ".join(raw_quote.split())
    if '"' not in cleaned:
        return f'"{cleaned}"'
    if "“" not in cleaned and "”" not in cleaned:
        return f"“{cleaned}”"
    return f"「{cleaned}」"


def build_url_citation_markdown(url: str, quotes: Sequence[str]) -> str:
    """Synthesize a clean Markdown citation snippet linking *quotes* to *url*."""
    non_empty = [" ".join(q.split()) for q in quotes if q and q.strip()]
    if not non_empty:
        return f"Source: {url}\n"
    lines = [f"Claim {idx}: {_wrap_quote(q)} [1]" for idx, q in enumerate(non_empty, start=1)]
    lines.extend(["", "## References", "", f"[1] {url}", ""])
    return "\n".join(lines)


def _extract_visible_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    return parser.text()


def _make_demo_handler() -> type[http.server.BaseHTTPRequestHandler]:
    api_payload = json.dumps({"title": DEMO_TITLE, "body": DEMO_QUOTE}).encode("utf-8")
    shell_payload = DEMO_SHELL_HTML.encode("utf-8")
    robots_payload = b"User-agent: *\nAllow: /\n"

    class _DemoSpaHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/robots.txt":
                body, ctype = robots_payload, "text/plain; charset=utf-8"
            elif self.path == "/api/report.json":
                body, ctype = api_payload, "application/json; charset=utf-8"
            elif self.path == "/report":
                body, ctype = shell_payload, "text/html; charset=utf-8"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    return _DemoSpaHandler


def _make_demo_plain_http(demo_origin: str) -> Callable[[str], str]:
    """Plain urllib fetcher confined strictly to the ephemeral ``--demo`` origin."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _fetch(url: str) -> str:
        if not _is_exact_demo_loopback(url, demo_origin):
            raise UnsafeTargetUrlError(f"demo fetcher refused non-demo URL: {url}")
        with opener.open(url, timeout=5.0) as resp:
            return resp.read(MAX_RENDERED_BYTES).decode("utf-8")

    return _fetch


def run_demo(
    *,
    moli_bin: str = "moli",
    wait_mode: str = DEFAULT_WAIT_MODE,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
    bundle_out: Path | None = None,
    stream: TextIO = sys.stdout,
) -> int:
    """Run an end-to-end local SPA verification + tamper-evident bundle demo."""
    resolve_moli_binary(moli_bin)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _make_demo_handler())
    port = server.server_address[1]
    demo_origin = f"http://127.0.0.1:{port}"
    demo_url = f"{demo_origin}/report"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        with tempfile.TemporaryDirectory(prefix="claimcite-moli-demo-") as tmp_str:
            tmp_dir = Path(tmp_str)
            draft_path = tmp_dir / "draft.md"
            draft_text = build_url_citation_markdown(demo_url, [DEMO_QUOTE])
            draft_path.write_text(draft_text, encoding="utf-8")
            plain_http = _make_demo_plain_http(demo_origin)

            print(f"[demo] Local SPA server listening at {demo_url}", file=stream)

            # Stage 1: Plain urllib sees only the empty SPA shell.
            raw_shell = plain_http(demo_url)
            shell_visible = _extract_visible_text(raw_shell)
            baseline_results = check_documents(
                {str(draft_path): draft_text},
                lookup=Lookup(http=plain_http, workers=1),
                web=True,
                search=False,
            )
            baseline_finding = baseline_results[str(draft_path)][0]
            baseline_found = baseline_finding.quote_checks[0].found
            print(
                f"[1/4] Plain urllib baseline -> status={baseline_finding.status} "
                f"quote_found={baseline_found} visible_shell={shell_visible!r}",
                file=stream,
            )
            if baseline_finding.status != "warning" or baseline_found is not False:
                print("[error] Expected plain urllib baseline to miss dynamic SPA quote.", file=sys.stderr)
                return 1

            # Stage 2: Moli renders JS + fetch('/api/report.json'), claimcite verifies quote.
            moli_lookup = MoliLookup(
                lambda target: render_with_moli(
                    target,
                    moli_bin=moli_bin,
                    wait_mode=wait_mode,
                    timeout_ms=timeout_ms,
                    resolve_dns=False,
                    allowed_loopback_origin=demo_origin,
                ),
                robots_http=plain_http,
                http=plain_http,
                workers=1,
            )
            moli_results = check_documents(
                {str(draft_path): draft_text},
                lookup=moli_lookup,
                web=True,
                search=False,
            )
            moli_finding = moli_results[str(draft_path)][0]
            moli_qcheck = moli_finding.quote_checks[0]
            print(
                f"[2/4] Moli headless render  -> status={moli_finding.status} "
                f"quote_found={moli_qcheck.found} excerpt={moli_qcheck.excerpt!r}",
                file=stream,
            )
            if moli_finding.status != "ok" or moli_qcheck.found is not True:
                print("[error] Expected Moli-rendered SPA verification to pass.", file=sys.stderr)
                return 1

            # Stage 3: Seal into tamper-evident claimcite.bundle/v1 & verify offline.
            bundle_path = tmp_dir / "audit.bundle.json"
            bundle_json = dumps_bundle({str(draft_path): draft_text}, moli_results) + "\n"
            bundle_path.write_text(bundle_json, encoding="utf-8")
            if bundle_out is not None:
                bundle_out.parent.mkdir(parents=True, exist_ok=True)
                bundle_out.write_text(bundle_json, encoding="utf-8")

            verified = verify_bundle_file(bundle_path, check_docs=True)
            print(
                f"[3/4] Offline verify-bundle -> valid={verified.valid} "
                f"schema={verified.schema} docs_checked={verified.documents_checked} "
                f"sha256={(verified.bundle_sha256 or '')[:16]}",
                file=stream,
            )
            if not verified.valid or verified.documents_checked != 1:
                print(f"[error] Untampered bundle failed verification: {verified.errors}", file=sys.stderr)
                return 1

            # Stage 4: Flip 1 byte in bundle JSON AND 1 byte in draft.md -> both caught offline.
            tampered_bundle_path = tmp_dir / "tampered.bundle.json"
            raw_bytes = bytearray(bundle_json.encode("utf-8"))
            target_needle = b'"ok": 1'
            needle_pos = raw_bytes.find(target_needle)
            if needle_pos < 0:
                print("[error] Could not locate verdict marker for 1-byte tamper test.", file=sys.stderr)
                return 1
            raw_bytes[needle_pos + len(target_needle) - 1] = ord("2")
            tampered_bundle_path.write_bytes(bytes(raw_bytes))
            tampered_bundle_res = verify_bundle_file(tampered_bundle_path)

            draft_path.write_text(draft_text + " ", encoding="utf-8")
            tampered_doc_res = verify_bundle_file(bundle_path, check_docs=True)

            print(
                f"[4/4] 1-byte tamper checks  -> bundle_tamper_caught={not tampered_bundle_res.valid} "
                f"doc_tamper_caught={not tampered_doc_res.valid}",
                file=stream,
            )
            if tampered_bundle_res.valid or tampered_doc_res.valid:
                print("[error] Tamper detection failed to reject modified artifact.", file=sys.stderr)
                return 1

            print("[demo] PASS: SPA rendered via Moli, verified by claimcite, sealed & tamper-checked.", file=stream)
            return 0
    finally:
        server.shutdown()
        server.server_close()


def verify_real_target(
    *,
    url: str | None,
    quotes: Sequence[str],
    markdown_path: Path | None,
    bundle_out: Path | None,
    fmt: str,
    lang: str,
    moli_bin: str,
    wait_mode: str,
    timeout_ms: int,
    wait_selector: str | None,
    search: bool,
    stream: TextIO = sys.stdout,
) -> int:
    """Verify a public SPA URL (or a local Markdown file) using Moli + claimcite."""
    resolve_moli_binary(moli_bin)

    if url is not None:
        safe_url = validate_target_url(url, resolve_dns=True)
        doc_key = "-"
        doc_text = build_url_citation_markdown(safe_url, quotes)
        texts = {doc_key: doc_text}
    else:
        assert markdown_path is not None
        doc_key = str(markdown_path)
        doc_text = markdown_path.read_text(encoding="utf-8")
        texts = {doc_key: doc_text}

    moli_lookup = MoliLookup(
        lambda target: render_with_moli(
            target,
            moli_bin=moli_bin,
            wait_mode=wait_mode,
            timeout_ms=timeout_ms,
            wait_selector=wait_selector,
            resolve_dns=True,
        ),
        robots_http=http_get,
        http=http_get,
        workers=1,
    )
    results = check_documents(texts, lookup=moli_lookup, web=True, search=search)
    findings = results[doc_key]

    rendered = to_json(findings) if fmt == "json" else to_markdown(findings, lang=lang)
    print(rendered, file=stream)

    if bundle_out is not None:
        bundle_out.parent.mkdir(parents=True, exist_ok=True)
        bundle_out.write_text(dumps_bundle(texts, results) + "\n", encoding="utf-8")

    has_problem = any(f.status in ("error", "warning") for f in findings)
    return 1 if has_problem else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="moli_spa_verify.py",
        description="Render JS-driven SPA pages with optional local Moli and verify quotes via claimcite.",
    )
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--demo",
        action="store_true",
        help="run the self-contained local SPA server demo + offline bundle tamper check",
    )
    mode.add_argument("--url", help="public http(s) SPA URL to render with Moli and verify")
    mode.add_argument(
        "--markdown",
        type=Path,
        help="local Markdown file whose http(s) web citations are rendered with Moli",
    )
    p.add_argument(
        "--quote",
        action="append",
        default=[],
        help="verbatim quote expected on --url (may be repeated)",
    )
    p.add_argument(
        "--bundle",
        type=Path,
        default=None,
        help="optional output path for a tamper-evident claimcite.bundle/v1 JSON proof bundle",
    )
    p.add_argument("--format", choices=["md", "json"], default="md")
    p.add_argument("--lang", choices=["en", "zh"], default="en")
    p.add_argument(
        "--wait",
        choices=sorted(ALLOWED_WAIT_MODES),
        default=DEFAULT_WAIT_MODE,
        help=f"Moli readiness stage (default: {DEFAULT_WAIT_MODE})",
    )
    p.add_argument(
        "--wait-selector",
        default=None,
        help="optional CSS selector Moli should wait for before dumping HTML",
    )
    p.add_argument(
        "--timeout-ms",
        type=int,
        default=DEFAULT_TIMEOUT_MS,
        help=f"Moli fetch timeout in milliseconds ({MIN_TIMEOUT_MS}..{MAX_TIMEOUT_MS})",
    )
    p.add_argument("--moli-bin", default="moli", help="path or name of the local moli executable")
    p.add_argument(
        "--no-search",
        action="store_true",
        help="skip Crossref/PubMed title search for unlinked references in --markdown",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.quote and not args.url:
        print("moli_spa_verify: --quote can only be used together with --url", file=sys.stderr)
        return 2
    try:
        if args.demo:
            return run_demo(
                moli_bin=args.moli_bin,
                wait_mode=args.wait,
                timeout_ms=args.timeout_ms,
                bundle_out=args.bundle,
            )
        return verify_real_target(
            url=args.url,
            quotes=args.quote,
            markdown_path=args.markdown,
            bundle_out=args.bundle,
            fmt=args.format,
            lang=args.lang,
            moli_bin=args.moli_bin,
            wait_mode=args.wait,
            timeout_ms=args.timeout_ms,
            wait_selector=args.wait_selector,
            search=not args.no_search,
        )
    except (MoliNotFoundError, UnsafeTargetUrlError, ValueError, OSError) as exc:
        print(f"moli_spa_verify: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
