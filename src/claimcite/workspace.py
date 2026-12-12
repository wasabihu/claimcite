"""Shared file discovery and multi-document report formatting for CLI and MCP."""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Callable
from pathlib import Path

from .cache import CachedHttp, default_cache_dir
from .models import Finding
from .net import http_get
from .report import LABELS, coverage, coverage_line, summary, to_agent, to_github, to_json, to_markdown
from .sources import Lookup
from .xerj import XerjConfig

DOCUMENT_SUFFIXES = {".md", ".markdown", ".txt", ".bib", ".tex"}
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
CANNOT_READ = {"en": "claimcite: cannot read {path}: {reason}", "zh": "claimcite：读不了 {path}：{reason}"}
NO_DOCUMENTS = {
    "en": "claimcite: no supported documents (.md, .markdown, .txt, .bib, .tex) in {path}",
    "zh": "claimcite：{path} 里没有支持的文档（.md、.markdown、.txt、.bib、.tex）",
}
UNSUPPORTED_FILE = {
    "en": "claimcite: unsupported file type {path} (expected .md, .markdown, .txt, .bib or .tex)",
    "zh": "claimcite：不支持的文件类型 {path}（仅支持 .md、.markdown、.txt、.bib 或 .tex）",
}
OUTSIDE_ALLOWED_ROOT = {
    "en": "claimcite: path is outside CLAIMCITE_ALLOWED_ROOT: {path}",
    "zh": "claimcite：路径超出 CLAIMCITE_ALLOWED_ROOT 允许范围：{path}",
}
INVALID_ALLOWED_ROOT = {
    "en": "claimcite: CLAIMCITE_ALLOWED_ROOT is invalid or does not point to existing directories",
    "zh": "claimcite：CLAIMCITE_ALLOWED_ROOT 配置无效或目录不存在",
}
UNSAFE_BIB_REFERENCE = {
    "en": "claimcite: unsafe or escaping bibliography reference in {path}: {spec}",
    "zh": "claimcite：{path} 中的参考文献路径越界或不安全：{spec}",
}


def read_regular_document(
    resolved: Path,
    display_path: str,
    lang: str = "en",
    *,
    max_bytes: int = MAX_DOCUMENT_BYTES,
) -> tuple[str | None, str | None]:
    """Read a regular UTF-8 document without following symlinks at open time."""
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_NONBLOCK"):
        flags |= os.O_NONBLOCK
    fd = -1
    try:
        fd = os.open(resolved, flags)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None, UNSUPPORTED_FILE[lang].format(path=display_path)
        if st.st_size > max_bytes:
            return None, CANNOT_READ[lang].format(path=display_path, reason=f"File exceeds {max_bytes} bytes")
        fh = os.fdopen(fd, "r", encoding="utf-8")
        fd = -1
        with fh:
            return fh.read(max_bytes + 1), None
    except (OSError, UnicodeDecodeError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else type(exc).__name__
        return None, CANNOT_READ[lang].format(path=display_path, reason=reason)
    finally:
        if fd >= 0:
            os.close(fd)


def load_companion_bibs(
    texts: dict[str, str],
    *,
    lang: str = "en",
    allowed_roots: tuple[Path, ...] | None = None,
) -> tuple[dict[str, str], str | None]:
    """Safely load relative ``.bib`` files declared by ``.tex`` documents in ``texts``.

    Only imports ``claimcite.bibtex`` when at least one ``.tex`` document is present.
    """
    tex_items = [(p, body) for p, body in texts.items() if p != "-" and Path(p).suffix.lower() == ".tex"]
    if not tex_items:
        return texts, None

    from .bibtex import parse_tex_citations, resolve_companion_bib_paths

    existing_resolved = {Path(p).resolve(strict=False): p for p in texts if p != "-"}
    merged = dict(texts)
    for tex_path_str, body in tex_items:
        tex_info = parse_tex_citations(body)
        if not tex_info.bib_specs:
            continue
        safe_paths, rejected = resolve_companion_bib_paths(
            Path(tex_path_str), tex_info.bib_specs, allowed_roots=allowed_roots
        )
        if rejected:
            return merged, UNSAFE_BIB_REFERENCE[lang].format(path=tex_path_str, spec=rejected[0])
        for cand in safe_paths:
            resolved = cand.resolve(strict=False)
            if resolved in existing_resolved:
                continue
            display = str(cand)
            content, err = read_regular_document(resolved, display, lang)
            if err is not None:
                return merged, err
            assert content is not None
            merged[display] = content
            existing_resolved[resolved] = display
    return merged, None


def documents(path: str) -> list[str]:
    """A directory stands for the Markdown and text files in it, hidden folders left out."""
    root = Path(path)
    if path == "-" or not root.is_dir():
        return [path]
    found = (
        f
        for f in root.rglob("*")
        if f.suffix.lower() in DOCUMENT_SUFFIXES
        and f.is_file()
        and not any(part.startswith(".") for part in f.relative_to(root).parts)
    )
    return sorted(str(f) for f in found)


def make_default_lookup(
    no_cache: bool = False,
    http_fn: Callable[[str], str] = http_get,
    xerj_config: XerjConfig | None = None,
) -> Lookup:
    http = http_fn if no_cache else CachedHttp(http_fn, default_cache_dir())
    return Lookup(http=http, xerj_config=xerj_config)


def format_documents_report(
    results: dict[str, list[Finding]],
    *,
    fmt: str = "md",
    lang: str = "en",
    several: bool = False,
    base_dir: Path | None = None,
) -> str:
    if fmt == "agent":
        return to_agent(results)
    if fmt == "github":
        return to_github(results, lang)
    if fmt == "sarif":
        from .sarif import to_sarif

        return to_sarif(results, lang=lang, base_dir=base_dir)
    if fmt == "json":
        reports = [{"path": path, **json.loads(to_json(findings))} for path, findings in results.items()]
        if several or len(reports) != 1:
            all_findings = [f for group in results.values() for f in group]
            return json.dumps(
                {"summary": summary(all_findings), "coverage": coverage(all_findings), "files": reports},
                ensure_ascii=False,
                indent=2,
            )
        reports[0].pop("path")
        return json.dumps(reports[0], ensure_ascii=False, indent=2)

    if not results:
        return to_markdown([], lang)
    sections = []
    if several:
        all_findings = [f for group in results.values() for f in group]
        sections.append(f"**{LABELS[lang]['coverage_all']}** · {coverage_line(all_findings, lang)}\n")
    for path, findings in results.items():
        body = to_markdown(findings, lang)
        sections.append(f"## {path}\n{body}" if several else body)
    return "\n".join(sections) if several else sections[0]
