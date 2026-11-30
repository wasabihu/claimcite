"""Zero-dependency Model Context Protocol (MCP) server over stdio."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, BinaryIO

from . import __version__
from .check import check_documents, check_text
from .report import to_agent, to_json, to_markdown
from .sources import Lookup
from .workspace import (
    CANNOT_READ,
    DOCUMENT_SUFFIXES,
    INVALID_ALLOWED_ROOT,
    NO_DOCUMENTS,
    OUTSIDE_ALLOWED_ROOT,
    UNSUPPORTED_FILE,
    format_documents_report,
    load_companion_bibs,
    make_default_lookup,
    read_regular_document,
)
from .xerj import xerj_config_from_env

SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL = "2024-11-05"

_COMMON_OPTIONS = {
    "format": {"type": "string", "enum": ["md", "json", "agent"], "default": "md"},
    "lang": {"type": "string", "enum": ["en", "zh"], "default": "en"},
    "web": {
        "type": "boolean",
        "default": True,
        "description": "Fetch ordinary web links and check for quoted text.",
    },
    "search": {
        "type": "boolean",
        "default": True,
        "description": "Search Crossref and PubMed by title for references without identifiers.",
    },
    "no_cache": {
        "type": "boolean",
        "default": False,
        "description": "Bypass the on-disk lookup cache for this check.",
    },
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "check_citations",
        "description": (
            "Verify every citation in Markdown or plain text: check whether each DOI, PMID, "
            "arXiv ID, local xerj:// evidence span, web link, or bibliographic reference exists "
            "(via PubMed, Crossref, OpenAlex, arXiv, and process-configured local XERJ), whether "
            "the paper is retracted, whether titles and years match, whether quoted text appears "
            "in the abstract, OA full text, XERJ span, or web page, and whether numbered/footnote "
            "markers or entries are missing or uncited."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Markdown or plain text to verify."},
                **_COMMON_OPTIONS,
            },
            "required": ["text"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Verify citations in text",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    },
    {
        "name": "check_files",
        "description": (
            "Verify citations in one or more local Markdown, text, BibTeX (.bib), or LaTeX (.tex) "
            "files or folders against PubMed, Crossref, OpenAlex, arXiv, OA full text, and "
            "process-configured local XERJ spans. When CLAIMCITE_ALLOWED_ROOT is configured in "
            "the server environment, paths (including companion .bib files) are confined to those "
            "directories. Returns a Markdown, JSON, or compact agent report covering existence, "
            "retractions, title/year/author match, quotes, and citation consistency."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "description": "File paths or directories containing .md, .markdown, .txt, .bib, or .tex files.",
                },
                **_COMMON_OPTIONS,
            },
            "required": ["paths"],
            "additionalProperties": False,
        },
        "annotations": {
            "title": "Verify citations in files",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    },
]


class _FrameParseError(Exception):
    """Malformed JSON or framing on stdin."""


class _AllowedRootError(ValueError):
    """Invalid, empty, or nonexistent CLAIMCITE_ALLOWED_ROOT configuration."""


def parse_allowed_roots(environ: Mapping[str, str] | None = None) -> tuple[Path, ...] | None:
    """Parse CLAIMCITE_ALLOWED_ROOT strictly from process env (os.pathsep-separated dirs).

    Returns None when unset. Raises _AllowedRootError (fail closed) on empty, invalid,
    nonexistent, or non-directory entries.
    """
    env = os.environ if environ is None else environ
    if "CLAIMCITE_ALLOWED_ROOT" not in env:
        return None
    raw = env["CLAIMCITE_ALLOWED_ROOT"]
    if not raw or not raw.strip():
        raise _AllowedRootError("CLAIMCITE_ALLOWED_ROOT is empty")
    entries = [part.strip() for part in raw.split(os.pathsep)]
    if any(not entry for entry in entries):
        raise _AllowedRootError("CLAIMCITE_ALLOWED_ROOT contains an empty entry")
    roots: list[Path] = []
    for entry in entries:
        if "\x00" in entry:
            raise _AllowedRootError("CLAIMCITE_ALLOWED_ROOT contains a NUL byte")
        try:
            resolved = Path(entry).expanduser().resolve(strict=True)
        except (OSError, RuntimeError, ValueError) as exc:
            raise _AllowedRootError(f"invalid allowed root: {entry}") from exc
        if not resolved.is_dir():
            raise _AllowedRootError(f"allowed root is not a directory: {entry}")
        roots.append(resolved)
    return tuple(roots)


def _resolve_candidate(raw_path: str) -> Path | None:
    if "\x00" in raw_path:
        return None
    try:
        return Path(raw_path).resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        return None


def _is_within_roots(resolved: Path, roots: tuple[Path, ...]) -> bool:
    return any(resolved.is_relative_to(root) for root in roots)


def _mcp_documents(dir_path: str) -> list[str]:
    """Walk dir_path for Markdown/text files, including matching-suffix symlinks.

    Including symlinks (via lstat before stat) ensures escaping, dangling, or
    directory-target symlinks inside a walked folder fail closed uniformly instead
    of being silently skipped.
    """
    root = Path(dir_path)
    found = (
        f
        for f in root.rglob("*")
        if f.suffix.lower() in DOCUMENT_SUFFIXES
        and not any(part.startswith(".") for part in f.relative_to(root).parts)
        and (f.is_symlink() or f.is_file())
    )
    return sorted(str(f) for f in found)


def _read_regular_document(resolved: Path, display_path: str, lang: str) -> tuple[str | None, str | None]:
    return read_regular_document(resolved, display_path, lang)


class MCPServer:
    """In-process and stdio JSON-RPC 2.0 handler for claimcite MCP tools."""

    def __init__(
        self,
        lookup_factory: Callable[..., Lookup] = make_default_lookup,
        *,
        default_no_cache: bool = False,
    ) -> None:
        self.lookup_factory = lookup_factory
        self.default_no_cache = default_no_cache

    def handle_message(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") not in (None, "2.0"):
            return _jsonrpc_error(None, -32600, "Invalid Request")
        method = message.get("method")
        if not isinstance(method, str):
            return _jsonrpc_error(message.get("id"), -32600, "Invalid Request")
        # Notifications omit "id" and expect no response frame.
        if "id" not in message:
            return None
        req_id = message["id"]
        params = message.get("params")
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return _jsonrpc_error(req_id, -32602, "params must be an object")

        if method == "initialize":
            client_proto = params.get("protocolVersion")
            proto = client_proto if client_proto in SUPPORTED_PROTOCOLS else DEFAULT_PROTOCOL
            return _jsonrpc_ok(
                req_id,
                {
                    "protocolVersion": proto,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "claimcite", "version": __version__},
                },
            )
        if method == "ping":
            return _jsonrpc_ok(req_id, {})
        if method == "tools/list":
            return _jsonrpc_ok(req_id, {"tools": TOOLS})
        if method == "tools/call":
            return self._call_tool(req_id, params)
        return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")

    def _call_tool(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(name, str) or not isinstance(arguments, dict):
            return _jsonrpc_error(req_id, -32602, "Invalid tools/call parameters")
        if name not in {"check_citations", "check_files"}:
            return _jsonrpc_error(req_id, -32602, f"Unknown tool: {name}")

        allowed = set(_COMMON_OPTIONS) | ({"text"} if name == "check_citations" else {"paths"})
        unknown = sorted(k for k in arguments if k not in allowed)
        if unknown:
            return _tool_error(f"Unexpected argument(s): {', '.join(unknown)}.", req_id)

        fmt = arguments.get("format", "md")
        lang = arguments.get("lang", "en")
        if fmt not in ("md", "json", "agent"):
            return _tool_error("Invalid 'format': expected 'md', 'json', or 'agent'.", req_id)
        if lang not in ("en", "zh"):
            return _tool_error("Invalid 'lang': expected 'en' or 'zh'.", req_id)

        web = bool(arguments.get("web", True))
        search = bool(arguments.get("search", True))
        no_cache = bool(arguments.get("no_cache", self.default_no_cache))
        # XERJ settings are wired strictly from process environment variables only, never tool args.
        if self.lookup_factory is make_default_lookup:
            lookup = make_default_lookup(no_cache=no_cache, xerj_config=xerj_config_from_env())
        else:
            lookup = self.lookup_factory(no_cache=no_cache)

        # Corpus & plugin settings are read strictly from process env (never MCP tool args).
        corpus_cfg = None
        if "CLAIMCITE_CORPUS_ROOT" in os.environ:
            from .corpus import CorpusConfigError, corpus_config_from_env

            try:
                corpus_cfg = corpus_config_from_env()
            except CorpusConfigError as exc:
                return _tool_error(f"claimcite: {exc}", req_id)

        verifiers = None
        if "CLAIMCITE_PLUGINS" in os.environ:
            from .verifiers import VerifierPluginError, load_verifier_registry, plugins_from_env

            try:
                verifiers = load_verifier_registry(plugins_from_env())
            except VerifierPluginError as exc:
                return _tool_error(f"claimcite: {exc}", req_id)

        if name == "check_citations":
            text = arguments.get("text")
            if not isinstance(text, str):
                return _tool_error("Invalid 'text': expected a string.", req_id)
            findings = check_text(
                text, lookup, web=web, search=search, corpus_config=corpus_cfg, verifiers=verifiers
            )
            if fmt == "json":
                out = to_json(findings)
            elif fmt == "agent":
                out = to_agent({"-": findings})
            else:
                out = to_markdown(findings, lang)
            return _tool_ok(out, req_id)

        raw_paths = arguments.get("paths")
        if (
            not isinstance(raw_paths, list)
            or not raw_paths
            or not all(isinstance(p, str) and p for p in raw_paths)
        ):
            return _tool_error("Invalid 'paths': expected a non-empty list of path strings.", req_id)

        try:
            allowed_roots = parse_allowed_roots()
        except _AllowedRootError:
            return _tool_error(INVALID_ALLOWED_ROOT[lang], req_id)

        texts: dict[str, str] = {}
        any_dir = False
        for given in raw_paths:
            if given == "-":
                return _tool_error("Path '-' (stdin) is reserved for the MCP stdio transport.", req_id)
            resolved_given = _resolve_candidate(given)
            if resolved_given is None:
                if allowed_roots is not None:
                    return _tool_error(OUTSIDE_ALLOWED_ROOT[lang].format(path=given), req_id)
                return _tool_error(CANNOT_READ[lang].format(path=given, reason="Invalid path"), req_id)

            if allowed_roots is not None and not _is_within_roots(resolved_given, allowed_roots):
                return _tool_error(OUTSIDE_ALLOWED_ROOT[lang].format(path=given), req_id)

            try:
                is_dir = resolved_given.is_dir()
            except OSError as exc:
                reason = exc.strerror if exc.strerror else type(exc).__name__
                return _tool_error(CANNOT_READ[lang].format(path=given, reason=reason), req_id)
            if is_dir:
                any_dir = True
                paths = _mcp_documents(given)
                if not paths:
                    return _tool_error(NO_DOCUMENTS[lang].format(path=given), req_id)
            else:
                given_path = Path(given)
                if (
                    given_path.suffix.lower() not in DOCUMENT_SUFFIXES
                    or resolved_given.suffix.lower() not in DOCUMENT_SUFFIXES
                ):
                    return _tool_error(UNSUPPORTED_FILE[lang].format(path=given), req_id)
                paths = [given]

            for path in paths:
                resolved = resolved_given if not is_dir else _resolve_candidate(path)
                if resolved is None:
                    if allowed_roots is not None:
                        return _tool_error(OUTSIDE_ALLOWED_ROOT[lang].format(path=path), req_id)
                    return _tool_error(CANNOT_READ[lang].format(path=path, reason="Invalid path"), req_id)
                if allowed_roots is not None and not _is_within_roots(resolved, allowed_roots):
                    return _tool_error(OUTSIDE_ALLOWED_ROOT[lang].format(path=path), req_id)
                if resolved.suffix.lower() not in DOCUMENT_SUFFIXES:
                    return _tool_error(UNSUPPORTED_FILE[lang].format(path=path), req_id)
                content, err = _read_regular_document(resolved, path, lang)
                if err is not None:
                    return _tool_error(err, req_id)
                assert content is not None
                texts[path] = content

        texts, bib_err = load_companion_bibs(texts, lang=lang, allowed_roots=allowed_roots)
        if bib_err is not None:
            return _tool_error(bib_err, req_id)

        several = len(texts) > 1 or any_dir
        results = check_documents(
            texts, lookup, web=web, search=search, corpus_config=corpus_cfg, verifiers=verifiers
        )
        return _tool_ok(format_documents_report(results, fmt=fmt, lang=lang, several=several), req_id)

    def serve(self, stdin: BinaryIO, stdout: BinaryIO) -> int:
        while True:
            try:
                message, framing = _read_frame(stdin)
            except _FrameParseError:
                _write_frame(stdout, _jsonrpc_error(None, -32700, "Parse error"), "jsonl")
                continue
            if message is None:
                return 0
            response = self.handle_message(message)
            if response is not None:
                _write_frame(stdout, response, framing)


def _jsonrpc_ok(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _tool_ok(text: str, req_id: Any) -> dict[str, Any]:
    return _jsonrpc_ok(req_id, {"content": [{"type": "text", "text": text}], "isError": False})


def _tool_error(text: str, req_id: Any) -> dict[str, Any]:
    return _jsonrpc_ok(req_id, {"content": [{"type": "text", "text": text}], "isError": True})


def _read_exact(stream: BinaryIO, size: int) -> bytes:
    buf = bytearray()
    while len(buf) < size:
        chunk = stream.read(size - len(buf))
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def _read_frame(stream: BinaryIO) -> tuple[Any | None, str]:
    while True:
        line = stream.readline()
        if not line:
            return None, "jsonl"
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith((b"{", b"[")):
            try:
                return json.loads(stripped.decode("utf-8")), "jsonl"
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise _FrameParseError from exc
        headers: dict[str, str] = {}
        current: bytes | None = line
        while current is not None:
            text = current.decode("ascii", errors="replace").strip()
            if not text:
                break
            if ":" in text:
                k, v = text.split(":", 1)
                headers[k.strip().lower()] = v.strip()
            current = stream.readline()
            if not current:
                break
        try:
            length = int(headers["content-length"])
        except (KeyError, ValueError) as exc:
            raise _FrameParseError from exc
        if length < 0:
            raise _FrameParseError
        payload = _read_exact(stream, length)
        if len(payload) != length:
            return None, "lsp"
        try:
            return json.loads(payload.decode("utf-8")), "lsp"
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _FrameParseError from exc


def _write_frame(stream: BinaryIO, payload: dict[str, Any], framing: str) -> None:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if framing == "lsp":
        stream.write(f"Content-Length: {len(data)}\r\n\r\n".encode("ascii"))
        stream.write(data)
    else:
        stream.write(data)
        stream.write(b"\n")
    stream.flush()


def run_mcp_server(*, no_cache: bool = False) -> int:
    server = MCPServer(default_no_cache=no_cache)
    return server.serve(sys.stdin.buffer, sys.stdout.buffer)
