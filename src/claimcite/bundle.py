"""Tamper-evident offline audit bundle exporter and verifier (``claimcite.bundle/v1``).

Design invariants:
- Pure Python stdlib (zero dependencies).
- Stores document SHA-256 digests and structured findings, NEVER full raw private documents.
- Emits ``evidence`` span records aligned with VeriCompile (``start``, ``end``, ``quote``,
  ``doc_id``, ``sha256``, ``offset_mode``) for downstream joint auditing.
- Seals the canonical JSON payload with SHA-256 so ``claimcite verify-bundle`` detects any
  post-audit tampering of verdicts or source documents completely offline.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .models import Finding
from .report import coverage, summary, to_json
from .workspace import read_regular_document

BUNDLE_SCHEMA = "claimcite.bundle/v1"


@dataclass
class BundleVerification:
    valid: bool
    schema: str | None = None
    bundle_sha256: str | None = None
    expected_sha256: str | None = None
    documents_checked: int = 0
    errors: list[str] = field(default_factory=list)


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256_text(text: str) -> tuple[str, int]:
    raw = text.encode("utf-8")
    return hashlib.sha256(raw).hexdigest(), len(raw)


def _evidence_entries(f: Finding) -> list[dict[str, Any]]:
    """Build VeriCompile-aligned span evidence entries for verifiable local sources."""
    entries: list[dict[str, Any]] = []
    if f.corpus is not None:
        c = f.corpus
        ev: dict[str, Any] = {
            "scheme": "corpus",
            "doc_id": f"{c.pack}/{c.rel_path}" if c.pack and c.rel_path else f.ref.id,
            "state": c.state,
            "offset_mode": c.offset_mode,
            "start": c.start,
            "end": c.end,
            "sha256": c.actual_sha256 or c.expected_sha256,
        }
        if c.quotes:
            ev["quotes"] = [{"quote": q, "verified": ok} for q, ok in c.quotes]
        entries.append(ev)
    elif f.xerj is not None:
        x = f.xerj
        ev = {
            "scheme": "xerj",
            "doc_id": f"{x.index}/{x.doc_id}" if x.index and x.doc_id else f.ref.id,
            "field": x.field,
            "state": x.state,
            "offset_mode": x.offset_mode,
            "start": x.start,
            "end": x.end,
        }
        if x.quotes:
            ev["quotes"] = [{"quote": q, "verified": ok} for q, ok in x.quotes]
        entries.append(ev)
    return entries


def build_bundle(
    texts: dict[str, str],
    results: dict[str, list[Finding]],
    *,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Construct a sealed ``claimcite.bundle/v1`` audit dictionary."""
    all_findings = [f for findings in results.values() for f in findings]
    ts = generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    doc_entries = []
    for path in sorted(texts):
        digest, size = _sha256_text(texts[path])
        doc_entries.append({"path": path, "sha256": digest, "bytes": size})

    file_reports = []
    for path, findings in results.items():
        base = json.loads(to_json(findings))
        for f_obj, f_dict in zip(findings, base["findings"]):
            ev = _evidence_entries(f_obj)
            if ev:
                f_dict["evidence_spans"] = ev
        file_reports.append({"path": path, **base})

    body: dict[str, Any] = {
        "schema": BUNDLE_SCHEMA,
        "tool": {"name": "claimcite", "version": __version__},
        "generated_at": ts,
        "summary": summary(all_findings),
        "coverage": coverage(all_findings),
        "documents": doc_entries,
        "files": file_reports,
    }
    digest = hashlib.sha256(_canonical_json(body).encode("utf-8")).hexdigest()
    body["integrity"] = {
        "algorithm": "sha256",
        "canonical_json_sha256": digest,
    }
    return body


def dumps_bundle(
    texts: dict[str, str],
    results: dict[str, list[Finding]],
    *,
    generated_at: str | None = None,
) -> str:
    return json.dumps(build_bundle(texts, results, generated_at=generated_at), ensure_ascii=False, indent=2)


def verify_bundle_data(
    payload: Any,
    *,
    check_docs: bool = False,
    base_dir: Path | None = None,
    allowed_roots: tuple[Path, ...] | None = None,
) -> BundleVerification:
    """Verify the SHA-256 seal of a bundle and optionally re-hash referenced local documents."""
    if not isinstance(payload, dict):
        return BundleVerification(valid=False, errors=["bundle root must be a JSON object"])
    schema = payload.get("schema")
    if schema != BUNDLE_SCHEMA:
        return BundleVerification(
            valid=False,
            schema=str(schema) if schema is not None else None,
            errors=[f"unsupported bundle schema: {schema!r} (expected {BUNDLE_SCHEMA!r})"],
        )
    integrity = payload.get("integrity")
    if not isinstance(integrity, dict):
        return BundleVerification(valid=False, schema=schema, errors=["missing integrity block"])
    if integrity.get("algorithm") != "sha256":
        return BundleVerification(
            valid=False,
            schema=schema,
            errors=[f"unsupported integrity algorithm: {integrity.get('algorithm')!r}"],
        )
    expected = integrity.get("canonical_json_sha256")
    if not isinstance(expected, str) or len(expected) != 64:
        return BundleVerification(valid=False, schema=schema, errors=["invalid canonical_json_sha256"])

    body = {k: v for k, v in payload.items() if k != "integrity"}
    actual = hashlib.sha256(_canonical_json(body).encode("utf-8")).hexdigest()
    errors: list[str] = []
    if actual != expected:
        errors.append(
            f"bundle integrity mismatch: expected {expected[:16]}…, computed {actual[:16]}… (bundle modified)"
        )

    docs_checked = 0
    if check_docs and not errors:
        docs = payload.get("documents")
        if not isinstance(docs, list):
            errors.append("bundle documents field is not a list")
        else:
            root_base = (base_dir or Path.cwd()).resolve()
            for entry in docs:
                if not isinstance(entry, dict):
                    errors.append("malformed document entry in bundle")
                    continue
                raw_path = entry.get("path")
                exp_doc_sha = entry.get("sha256")
                exp_bytes = entry.get("bytes")
                if not isinstance(raw_path, str) or raw_path in ("", "-"):
                    continue
                if "\x00" in raw_path:
                    errors.append(f"unsafe document path in bundle: {raw_path!r}")
                    continue
                p = Path(raw_path)
                if p.is_absolute():
                    cand = p
                else:
                    cand = root_base / p
                    if base_dir is not None and not cand.exists() and not cand.is_symlink():
                        cwd_cand = Path.cwd().resolve() / p
                        if cwd_cand.exists() or cwd_cand.is_symlink():
                            cand = cwd_cand
                try:
                    resolved = cand.resolve(strict=False)
                except (OSError, RuntimeError, ValueError):
                    errors.append(f"cannot resolve document path: {raw_path}")
                    continue
                if allowed_roots is not None and not any(resolved.is_relative_to(r) for r in allowed_roots):
                    errors.append(f"document path outside allowed roots: {raw_path}")
                    continue
                content, err = read_regular_document(resolved, raw_path, "en")
                if err is not None or content is None:
                    errors.append(f"cannot read document {raw_path}: {err}")
                    continue
                doc_sha, doc_bytes = _sha256_text(content)
                docs_checked += 1
                if doc_sha != exp_doc_sha or (isinstance(exp_bytes, int) and doc_bytes != exp_bytes):
                    errors.append(
                        f"document modified since audit ({raw_path}): expected {str(exp_doc_sha)[:16]}…, "
                        f"got {doc_sha[:16]}…"
                    )

    return BundleVerification(
        valid=not errors,
        schema=schema,
        bundle_sha256=actual,
        expected_sha256=expected,
        documents_checked=docs_checked,
        errors=errors,
    )


def verify_bundle_file(
    bundle_path: Path,
    *,
    check_docs: bool = False,
    allowed_roots: tuple[Path, ...] | None = None,
) -> BundleVerification:
    try:
        resolved = bundle_path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        return BundleVerification(valid=False, errors=[f"cannot open bundle {bundle_path}: {exc}"])
    text, err = read_regular_document(resolved, str(bundle_path), "en")
    if err is not None or text is None:
        return BundleVerification(valid=False, errors=[err or f"cannot read bundle {bundle_path}"])
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        return BundleVerification(valid=False, errors=[f"invalid JSON in bundle: {exc}"])
    return verify_bundle_data(
        payload,
        check_docs=check_docs,
        base_dir=resolved.parent,
        allowed_roots=allowed_roots,
    )
