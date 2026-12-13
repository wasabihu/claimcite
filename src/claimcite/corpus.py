"""Zero-dependency offline MANIFEST.tsv corpus verifier (``corpus://``).

Verifies host-free local corpus citations compatible with VeriCorpus ``MANIFEST.tsv``
packs (``path``, ``sha256``, optional ``bytes`` / ``id`` columns):

  - ``corpus://<pack>/<rel_path_or_id>``
  - ``corpus://<pack>/<rel_path_or_id>#b=<start>[-<end>][&sha256=<hex>]``
  - ``corpus://<pack>/<rel_path_or_id>#c=<start>[-<end>][&sha256=<hex>]``
  - ``corpus://<pack>/<rel_path_or_id>#L<start>[-<end>][&sha256=<hex>]``

Security & performance guarantees:
- Host-free URIs: documents never carry host paths; corpus roots come strictly from
  CLI ``--corpus-root`` or process env ``CLAIMCITE_CORPUS_ROOT`` (never MCP args).
- Fail-closed confinement: rejects ``..``, absolute paths, hidden segments, control chars,
  and escaping symlinks across both URI targets and ``MANIFEST.tsv`` path entries.
- Opens every manifest and target file with ``O_RDONLY | O_NOFOLLOW | O_NONBLOCK`` +
  ``stat.S_ISREG`` + hard size caps.
- Streams SHA-256 in 64 KiB chunks ONLY for actually cited files (never hashes entire packs).
- Never writes local corpus contents or hashes into the 30-day SQLite registry cache.
"""

from __future__ import annotations

import csv
import errno
import hashlib
import os
import re
import stat
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from .models import CorpusResult
from .xerj import _local_excerpt, _trim_excerpt, verify_xerj_span

MAX_MANIFEST_BYTES = 50 * 1024 * 1024
MAX_CORPUS_DOC_BYTES = 10 * 1024 * 1024
_HASH_CHUNK_BYTES = 64 * 1024

_PACK_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_HEX_RE = re.compile(r"^[0-9a-f]{8,64}$")
_SPAN_RE = re.compile(r"^(\d+)(?:-(\d+))?$")
_LINE_SPAN_RE = re.compile(r"^L(\d+)(?:-L?(\d+))?$")
_BAD_PCT_RE = re.compile(r"%(?![0-9A-Fa-f]{2})")

CORPUS_STATUS_MAP: dict[str, str] = {
    "verified": "ok",
    "quote_mismatch": "error",
    "sha256_mismatch": "error",
    "offset_out_of_range": "error",
    "doc_not_found": "error",
    "pack_not_found": "error",
    "manifest_invalid": "error",
    "invalid_uri": "error",
    "unsafe_path": "error",
    "corpus_unconfigured": "unchecked",
    "io_error": "unchecked",
}


class CorpusConfigError(ValueError):
    """Raised when corpus root configuration is invalid."""


@dataclass(frozen=True)
class CorpusConfig:
    roots: tuple[Path, ...] = ()
    strict_whitespace: bool = False


@dataclass(frozen=True)
class ParsedCorpusUri:
    pack: str
    target: str
    offset_mode: str | None = None  # "b" | "c" | "l" | None
    start: int | None = None
    end: int | None = None
    expected_sha256: str | None = None


@dataclass(frozen=True)
class ManifestRow:
    rel_path: str
    sha256: str
    bytes_len: int | None = None
    row_id: str | None = None


def corpus_config_from_env(
    *,
    roots: Sequence[str] | None = None,
    strict_whitespace: bool | None = None,
    environ: Mapping[str, str] | None = None,
) -> CorpusConfig:
    """Resolve local corpus roots strictly from explicit CLI args or process env."""
    env = os.environ if environ is None else environ
    raw_entries: list[str] = []
    if roots is not None:
        for item in roots:
            raw_entries.extend(item.split(os.pathsep))
    elif "CLAIMCITE_CORPUS_ROOT" in env:
        raw_val = env["CLAIMCITE_CORPUS_ROOT"]
        if not raw_val or not raw_val.strip():
            raise CorpusConfigError("CLAIMCITE_CORPUS_ROOT is empty")
        raw_entries = raw_val.split(os.pathsep)
    else:
        return CorpusConfig(roots=(), strict_whitespace=bool(strict_whitespace))

    resolved_roots: list[Path] = []
    for entry in raw_entries:
        cleaned = entry.strip()
        if not cleaned:
            raise CorpusConfigError("corpus root contains an empty entry")
        if "\x00" in cleaned:
            raise CorpusConfigError("corpus root contains a NUL byte")
        try:
            resolved = Path(cleaned).expanduser().resolve(strict=True)
        except (OSError, RuntimeError, ValueError) as exc:
            raise CorpusConfigError(f"invalid corpus root: {cleaned}") from exc
        if not resolved.is_dir():
            raise CorpusConfigError(f"corpus root is not a directory: {cleaned}")
        if resolved not in resolved_roots:
            resolved_roots.append(resolved)

    sw = strict_whitespace
    if sw is None:
        sw = env.get("CLAIMCITE_CORPUS_STRICT_WHITESPACE", "").strip().lower() in ("1", "true", "yes", "on")
    return CorpusConfig(roots=tuple(resolved_roots), strict_whitespace=bool(sw))


def _has_control(s: str) -> bool:
    return any(ord(ch) < 32 or ch == "\x7f" for ch in s)


def _validate_rel_posix(raw_path: str) -> str | None:
    """Return normalized safe POSIX relative path, or None if unsafe."""
    if not raw_path or _has_control(raw_path) or "\\" in raw_path or ":" in raw_path:
        return None
    if raw_path.startswith("/") or raw_path.endswith("/"):
        return None
    parts = raw_path.split("/")
    for part in parts:
        if not part or part in (".", "..") or part.startswith("."):
            return None
    return "/".join(parts)


def parse_corpus_uri(uri: str) -> tuple[ParsedCorpusUri | None, str | None]:
    """Parse and validate a host-free ``corpus://<pack>/<path_or_id>[#...]`` URI."""
    raw = uri.strip()
    if not raw or _has_control(raw):
        return None, "empty or contains control characters"
    if not raw.lower().startswith("corpus://"):
        return None, "missing corpus:// scheme"
    rest = raw[len("corpus://") :]
    if "?" in rest.split("#", 1)[0]:
        return None, "query strings are not allowed in corpus:// URIs"
    if "#" in rest:
        body, frag = rest.split("#", 1)
    else:
        body, frag = rest, ""
    if "/" not in body:
        return None, "expected corpus://<pack>/<path_or_id>"
    raw_pack, raw_target = body.split("/", 1)
    if _BAD_PCT_RE.search(raw_pack) or _BAD_PCT_RE.search(raw_target):
        return None, "malformed percent-encoding"
    pack = unquote(raw_pack)
    target = unquote(raw_target)
    if not _PACK_RE.match(pack) or pack in (".", ".."):
        return None, f"invalid corpus pack name: {pack!r}"
    safe_target = _validate_rel_posix(target)
    if safe_target is None:
        return None, f"unsafe corpus target path: {target!r}"

    offset_mode: str | None = None
    start: int | None = None
    end: int | None = None
    expected_sha256: str | None = None

    if frag:
        seen_keys: set[str] = set()
        for part in frag.split("&"):
            if not part:
                return None, "empty fragment parameter"
            if "=" in part:
                key, val = part.split("=", 1)
                if key in seen_keys:
                    return None, f"duplicate fragment parameter: {key}"
                seen_keys.add(key)
                if key in ("b", "c", "offset"):
                    if offset_mode is not None:
                        return None, "multiple span selectors in fragment"
                    m = _SPAN_RE.match(val)
                    if not m:
                        return None, f"invalid span value for {key}: {val!r}"
                    offset_mode = "b" if key == "offset" else key
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) is not None else None
                    if key == "offset" and end is not None:
                        return None, "offset= accepts a single integer"
                    if end is not None and end < start:
                        return None, f"span end ({end}) < start ({start})"
                elif key == "sha256":
                    hx = val.lower()
                    if not _HEX_RE.match(hx):
                        return None, f"invalid sha256 parameter: {val!r}"
                    expected_sha256 = hx
                else:
                    return None, f"unknown fragment parameter: {key!r}"
            else:
                lm = _LINE_SPAN_RE.match(part)
                if not lm:
                    return None, f"invalid fragment token: {part!r}"
                if offset_mode is not None:
                    return None, "multiple span selectors in fragment"
                offset_mode = "l"
                start = int(lm.group(1))
                end = int(lm.group(2)) if lm.group(2) is not None else start
                if start < 1 or end < start:
                    return None, f"invalid line range: {part!r}"

    return (
        ParsedCorpusUri(
            pack=pack,
            target=safe_target,
            offset_mode=offset_mode,
            start=start,
            end=end,
            expected_sha256=expected_sha256,
        ),
        None,
    )


def _open_regular_bytes(path: Path, *, max_bytes: int) -> tuple[bytes | None, str | None, str | None]:
    """Open regular file without following symlinks, compute streaming SHA-256, and return bytes."""
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_NONBLOCK"):
        flags |= os.O_NONBLOCK
    fd = -1
    try:
        fd = os.open(path, flags)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None, None, "target is not a regular file"
        if st.st_size > max_bytes:
            return None, None, f"file exceeds {max_bytes} bytes"
        fh = os.fdopen(fd, "rb")
        fd = -1
        hasher = hashlib.sha256()
        chunks: list[bytes] = []
        total = 0
        with fh:
            while True:
                chunk = fh.read(_HASH_CHUNK_BYTES)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    return None, None, f"file exceeds {max_bytes} bytes"
                hasher.update(chunk)
                chunks.append(chunk)
        return b"".join(chunks), hasher.hexdigest(), None
    except OSError as exc:
        if exc.errno in (errno.ELOOP, getattr(errno, "EMLINK", errno.ELOOP)):
            return None, None, "target is a symbolic link (not a regular file)"
        reason = exc.strerror if exc.strerror else type(exc).__name__
        return None, None, reason
    finally:
        if fd >= 0:
            os.close(fd)


class _PackManifest:
    def __init__(self, pack_dir: Path, by_path: dict[str, ManifestRow], by_id: dict[str, ManifestRow | None]):
        self.pack_dir = pack_dir
        self.by_path = by_path
        self.by_id = by_id


class CorpusVerifier:
    """Offline MANIFEST.tsv SHA-256 and span verifier for local corpus packs."""

    def __init__(self, config: CorpusConfig) -> None:
        self.config = config
        self._manifests: dict[str, _PackManifest | str] = {}

    def _locate_pack_dir(self, pack: str) -> Path | None:
        for root in self.config.roots:
            # Support both `<root>/<pack>/MANIFEST.tsv` and `<root>/MANIFEST.tsv` when root.name == pack.
            cand = root / pack
            try:
                resolved = cand.resolve(strict=False)
            except (OSError, RuntimeError, ValueError):
                continue
            if resolved.is_relative_to(root) and resolved.is_dir() and (resolved / "MANIFEST.tsv").exists():
                return resolved
            if root.name == pack and (root / "MANIFEST.tsv").exists():
                return root
        return None

    def _load_manifest(self, pack: str) -> _PackManifest | str:
        if pack in self._manifests:
            return self._manifests[pack]
        pack_dir = self._locate_pack_dir(pack)
        if pack_dir is None:
            self._manifests[pack] = "pack_not_found"
            return "pack_not_found"

        manifest_path = pack_dir / "MANIFEST.tsv"
        try:
            resolved_manifest = manifest_path.resolve(strict=False)
        except (OSError, RuntimeError, ValueError):
            self._manifests[pack] = "unsafe_path"
            return "unsafe_path"
        if not resolved_manifest.is_relative_to(pack_dir):
            self._manifests[pack] = "unsafe_path"
            return "unsafe_path"

        raw, _, err = _open_regular_bytes(resolved_manifest, max_bytes=MAX_MANIFEST_BYTES)
        if err is not None or raw is None:
            self._manifests[pack] = f"manifest_invalid:{err or 'unreadable'}"
            return self._manifests[pack]
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            self._manifests[pack] = "manifest_invalid:non-utf8"
            return self._manifests[pack]

        reader = csv.DictReader(text.splitlines(), delimiter="\t")
        if not reader.fieldnames or "path" not in reader.fieldnames or "sha256" not in reader.fieldnames:
            self._manifests[pack] = "manifest_invalid:missing path or sha256 header"
            return self._manifests[pack]

        by_path: dict[str, ManifestRow] = {}
        by_id: dict[str, ManifestRow | None] = {}
        for row in reader:
            raw_rel = (row.get("path") or "").strip()
            safe_rel = _validate_rel_posix(raw_rel)
            digest = (row.get("sha256") or "").strip().lower()
            if safe_rel is None:
                self._manifests[pack] = f"unsafe_path:manifest contains unsafe path {raw_rel!r}"
                return self._manifests[pack]
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                self._manifests[pack] = f"manifest_invalid:invalid sha256 for {safe_rel}"
                return self._manifests[pack]
            raw_bytes = (row.get("bytes") or "").strip()
            bytes_len = int(raw_bytes) if raw_bytes.isdigit() else None
            row_id = (row.get("id") or "").strip() or None
            entry = ManifestRow(rel_path=safe_rel, sha256=digest, bytes_len=bytes_len, row_id=row_id)
            by_path[safe_rel] = entry
            if row_id:
                by_id[row_id] = None if row_id in by_id else entry

        loaded = _PackManifest(pack_dir=pack_dir, by_path=by_path, by_id=by_id)
        self._manifests[pack] = loaded
        return loaded

    def verify_uri(self, uri: str, quotes: Sequence[str] = ()) -> CorpusResult:
        parsed, err = parse_corpus_uri(uri)
        if parsed is None:
            return CorpusResult(state="invalid_uri", detail=err)

        if not self.config.roots:
            return CorpusResult(
                state="corpus_unconfigured",
                pack=parsed.pack,
                rel_path=parsed.target,
                offset_mode=parsed.offset_mode,
                start=parsed.start,
                end=parsed.end,
                detail="set --corpus-root or CLAIMCITE_CORPUS_ROOT",
            )

        manifest = self._load_manifest(parsed.pack)
        if isinstance(manifest, str):
            if ":" in manifest:
                state, detail = manifest.split(":", 1)
            else:
                state, detail = manifest, f"pack {parsed.pack!r} not found under configured corpus roots"
            return CorpusResult(
                state=state,
                pack=parsed.pack,
                rel_path=parsed.target,
                offset_mode=parsed.offset_mode,
                start=parsed.start,
                end=parsed.end,
                detail=detail,
            )

        row = manifest.by_path.get(parsed.target)
        if row is None and "/" not in parsed.target:
            row = manifest.by_id.get(parsed.target)
        if row is None:
            return CorpusResult(
                state="doc_not_found",
                pack=parsed.pack,
                rel_path=parsed.target,
                offset_mode=parsed.offset_mode,
                start=parsed.start,
                end=parsed.end,
                detail=f"{parsed.target!r} not listed in {parsed.pack}/MANIFEST.tsv",
            )

        if parsed.expected_sha256 and not row.sha256.startswith(parsed.expected_sha256):
            return CorpusResult(
                state="sha256_mismatch",
                pack=parsed.pack,
                rel_path=row.rel_path,
                expected_sha256=parsed.expected_sha256,
                actual_sha256=row.sha256,
                offset_mode=parsed.offset_mode,
                start=parsed.start,
                end=parsed.end,
                detail=f"manifest sha256 {row.sha256[:16]} does not match URI pin {parsed.expected_sha256}",
            )

        target_path = manifest.pack_dir / row.rel_path
        try:
            resolved_target = target_path.resolve(strict=False)
        except (OSError, RuntimeError, ValueError):
            return CorpusResult(state="unsafe_path", pack=parsed.pack, rel_path=row.rel_path, detail="invalid path")
        if not resolved_target.is_relative_to(manifest.pack_dir):
            return CorpusResult(
                state="unsafe_path",
                pack=parsed.pack,
                rel_path=row.rel_path,
                detail="target symlink escapes corpus pack root",
            )
        if target_path.is_symlink():
            return CorpusResult(
                state="unsafe_path",
                pack=parsed.pack,
                rel_path=row.rel_path,
                detail="target is a symbolic link (not a regular file)",
            )
        if not target_path.exists():
            return CorpusResult(
                state="doc_not_found",
                pack=parsed.pack,
                rel_path=row.rel_path,
                expected_sha256=row.sha256,
                detail="file listed in MANIFEST.tsv is missing on disk",
            )

        raw, actual_sha256, read_err = _open_regular_bytes(target_path, max_bytes=MAX_CORPUS_DOC_BYTES)
        if read_err is not None or raw is None or actual_sha256 is None:
            state = "unsafe_path" if read_err and "not a regular file" in read_err else "io_error"
            return CorpusResult(
                state=state,
                pack=parsed.pack,
                rel_path=row.rel_path,
                expected_sha256=row.sha256,
                detail=read_err or "cannot read corpus document",
            )

        if actual_sha256 != row.sha256 or (row.bytes_len is not None and len(raw) != row.bytes_len):
            return CorpusResult(
                state="sha256_mismatch",
                pack=parsed.pack,
                rel_path=row.rel_path,
                expected_sha256=row.sha256,
                actual_sha256=actual_sha256,
                offset_mode=parsed.offset_mode,
                start=parsed.start,
                end=parsed.end,
                detail=f"file digest {actual_sha256[:16]} differs from MANIFEST.tsv {row.sha256[:16]}",
            )

        try:
            full_text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return CorpusResult(
                state="io_error",
                pack=parsed.pack,
                rel_path=row.rel_path,
                expected_sha256=row.sha256,
                actual_sha256=actual_sha256,
                detail="corpus file is not valid UTF-8",
            )

        # Span & quote verification
        if parsed.offset_mode in ("b", "c"):
            assert parsed.start is not None
            xr = verify_xerj_span(
                full_text,
                offset_mode=parsed.offset_mode,
                start=parsed.start,
                end=parsed.end,
                quotes=quotes,
                strict_whitespace=self.config.strict_whitespace,
                index=parsed.pack,
                doc_id=row.rel_path,
                field="text",
            )
            return CorpusResult(
                state=xr.state,
                pack=parsed.pack,
                rel_path=row.rel_path,
                expected_sha256=row.sha256,
                actual_sha256=actual_sha256,
                offset_mode=xr.offset_mode,
                start=xr.start,
                end=xr.end,
                matched_excerpt=xr.matched_excerpt,
                detail=xr.detail,
                quotes=xr.quotes,
                excerpts=xr.excerpts,
            )

        if parsed.offset_mode == "l":
            assert parsed.start is not None and parsed.end is not None
            lines = full_text.splitlines()
            if parsed.start < 1 or parsed.end > len(lines):
                return CorpusResult(
                    state="offset_out_of_range",
                    pack=parsed.pack,
                    rel_path=row.rel_path,
                    expected_sha256=row.sha256,
                    actual_sha256=actual_sha256,
                    offset_mode="l",
                    start=parsed.start,
                    end=parsed.end,
                    detail=f"line range L{parsed.start}-L{parsed.end} out of range (lines={len(lines)})",
                )
            span_text = "\n".join(lines[parsed.start - 1 : parsed.end])
        else:
            span_text = full_text

        excerpts = {
            q: excerpt
            for q in quotes
            if (excerpt := _local_excerpt(q, span_text, strict_whitespace=self.config.strict_whitespace))
            is not None
        }
        quote_results = [(q, q in excerpts) for q in quotes]
        if any(ok is False for _, ok in quote_results):
            return CorpusResult(
                state="quote_mismatch",
                pack=parsed.pack,
                rel_path=row.rel_path,
                expected_sha256=row.sha256,
                actual_sha256=actual_sha256,
                offset_mode=parsed.offset_mode,
                start=parsed.start,
                end=parsed.end,
                matched_excerpt=_trim_excerpt(span_text),
                detail="quoted text does not match corpus document",
                quotes=quote_results,
                excerpts=excerpts,
            )

        return CorpusResult(
            state="verified",
            pack=parsed.pack,
            rel_path=row.rel_path,
            expected_sha256=row.sha256,
            actual_sha256=actual_sha256,
            offset_mode=parsed.offset_mode,
            start=parsed.start,
            end=parsed.end,
            matched_excerpt=_trim_excerpt(span_text),
            quotes=quote_results,
            excerpts=excerpts,
        )
