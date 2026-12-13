"""Linear-time, zero-dependency BibTeX (.bib) and LaTeX (.tex) citation parser.

Security & performance invariants:
- Single-pass O(n) character scanner (no backtracking regexes on nested braces).
- Enforces hard size (10 MiB) and brace nesting depth (64) limits.
- Never follows LaTeX ``\\input`` or ``\\include`` directives.
- Companion ``.bib`` resolution strictly forbids absolute paths, ``..`` traversal,
  NUL/control characters, non-``.bib`` targets, and escapes outside the ``.tex``
  directory or configured ``CLAIMCITE_ALLOWED_ROOT`` directories.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .extract import (
    ARXIV_RE,
    CORPUS_RE,
    DOI_RE,
    PMID_RE,
    XERJ_RE,
    _clean_arxiv,
    _clean_id,
    extract_references,
)
from .models import Reference

MAX_BIB_BYTES = 10 * 1024 * 1024
MAX_BRACE_DEPTH = 64
MAX_ENTRIES = 100_000

_BOOK_TYPES = frozenset(
    {"book", "inbook", "incollection", "proceedings", "manual", "booklet", "phdthesis", "mastersthesis"}
)
_BARE_ARXIV_ID = re.compile(r"^(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z]{2})?/\d{7})(?:v\d+)?$", re.IGNORECASE)
_YEAR_DIGITS = re.compile(r"(?<!\d)(1[89]\d{2}|20\d{2})(?!\d)")
_BIB_START_RE = re.compile(r"^\s*(?:%[^\n]*\n|\s)*@[a-zA-Z]+\s*[{(]")

# Common LaTeX accent and punctuation macros translated conservatively to Unicode.
_ACCENT_MAP: dict[tuple[str, str], str] = {
    ('"', "a"): "ä", ('"', "e"): "ë", ('"', "i"): "ï", ('"', "o"): "ö", ('"', "u"): "ü", ('"', "y"): "ÿ",
    ('"', "A"): "Ä", ('"', "E"): "Ë", ('"', "I"): "Ï", ('"', "O"): "Ö", ('"', "U"): "Ü",
    ("'", "a"): "á", ("'", "e"): "é", ("'", "i"): "í", ("'", "o"): "ó", ("'", "u"): "ú", ("'", "y"): "ý",
    ("'", "c"): "ć", ("'", "n"): "ń", ("'", "s"): "ś", ("'", "z"): "ź",
    ("'", "A"): "Á", ("'", "E"): "É", ("'", "I"): "Í", ("'", "O"): "Ó", ("'", "U"): "Ú",
    ("`", "a"): "à", ("`", "e"): "è", ("`", "i"): "ì", ("`", "o"): "ò", ("`", "u"): "ù",
    ("^", "a"): "â", ("^", "e"): "ê", ("^", "i"): "î", ("^", "o"): "ô", ("^", "u"): "û",
    ("~", "a"): "ã", ("~", "n"): "ñ", ("~", "o"): "õ", ("~", "A"): "Ã", ("~", "N"): "Ñ", ("~", "O"): "Õ",
    ("c", "c"): "ç", ("c", "C"): "Ç", ("c", "s"): "ş", ("c", "S"): "Ş",
    ("v", "c"): "č", ("v", "s"): "š", ("v", "z"): "ž", ("v", "C"): "Č", ("v", "S"): "Š", ("v", "Z"): "Ž",
    ("u", "a"): "ă", ("u", "g"): "ğ", ("=", "a"): "ā", ("=", "o"): "ō", ("=", "u"): "ū",
}
_SPECIAL_MACROS = {
    "ss": "ß",
    "o": "ø",
    "O": "Ø",
    "aa": "å",
    "AA": "Å",
    "ae": "æ",
    "AE": "Æ",
    "oe": "œ",
    "OE": "Œ",
    "l": "ł",
    "L": "Ł",
}
_LATEX_ACCENT_BRACED = re.compile(r"\{\\([\"'`^~cvu=])\{?([A-Za-z])\}?\}")
_LATEX_ACCENT_BARE = re.compile(r"\\([\"'`^~])\{?([A-Za-z])\}?")
_LATEX_SPECIAL = re.compile(r"\{\\(" + "|".join(_SPECIAL_MACROS) + r")\}")
_LATEX_STYLE_CMD = re.compile(r"\\(?:emph|textit|textbf|textrm|textsf|texttt|textsc|underline)\s*\{")
_LATEX_ESCAPED_PUNCT = re.compile(r"\\([&%$#_])")

_TEX_CITE_RE = re.compile(
    r"\\(?:no)?(?:foot|full|auto|paren|text|super|smart)?cite[a-zA-Z]*\*?"
    r"(?:\s*\[[^\]]*\]){0,2}\s*\{([^{}]+)\}"
)
_TEX_BIB_CMD_RE = re.compile(
    r"\\(?:bibliography|addbibresource)(?:\s*\[[^\]]*\])?\s*\{([^{}]+)\}"
)
_TEX_VERBATIM_BEGIN = re.compile(r"\\begin\{(verbatim|lstlisting|minted|comment)\*?\}")
_TEX_THEBIB_RE = re.compile(
    r"\\begin\{thebibliography\}\s*(?:\{[^{}]*\})?(.*?)\\end\{thebibliography\}",
    re.DOTALL,
)
_TEX_BIBITEM_RE = re.compile(r"\\bibitem(?:\s*\[[^\]]*\])?\s*\{([^{}]+)\}")


@dataclass
class BibEntry:
    entry_type: str
    key: str
    line: int
    fields: dict[str, str] = field(default_factory=dict)


@dataclass
class TexCitations:
    cited_lines: dict[str, list[int]] = field(default_factory=dict)
    nocite_all: bool = False
    bib_specs: list[str] = field(default_factory=list)
    inline_refs: list[Reference] = field(default_factory=list)
    has_thebibliography: bool = False


class UnsafeBibPathError(ValueError):
    """Raised when a LaTeX bibliography reference attempts path traversal or escapes confinement."""


def looks_like_bibtex(text: str) -> bool:
    """Fast prefix check used only for unlabeled text (stdin / MCP check_citations)."""
    return bool(_BIB_START_RE.match(text[:4096]))


def clean_latex_text(raw: str) -> str:
    """Convert common LaTeX accents and strip protective braces in O(n) time."""
    if not raw:
        return ""
    s = _LATEX_ACCENT_BRACED.sub(
        lambda m: _ACCENT_MAP.get((m.group(1), m.group(2)), m.group(2)), raw
    )
    s = _LATEX_ACCENT_BARE.sub(
        lambda m: _ACCENT_MAP.get((m.group(1), m.group(2)), m.group(2)), s
    )
    s = _LATEX_SPECIAL.sub(lambda m: _SPECIAL_MACROS[m.group(1)], s)
    s = _LATEX_ESCAPED_PUNCT.sub(r"\1", s)
    s = _LATEX_STYLE_CMD.sub("{", s)
    s = s.replace("---", "—").replace("--", "–").replace("~", " ")
    out = [ch for ch in s if ch not in "{}"]
    return re.sub(r"\s+", " ", "".join(out)).strip()


def split_bib_authors(raw: str) -> list[str]:
    """Split a BibTeX ``author`` field on top-level ``and`` without breaking ``{Group and Co}``."""
    if not raw or not raw.strip():
        return []
    authors: list[str] = []
    depth = 0
    start = 0
    n = len(raw)
    i = 0
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth = min(depth + 1, MAX_BRACE_DEPTH)
        elif ch == "}" and depth > 0:
            depth -= 1
        elif depth == 0 and raw[i : i + 3].lower() == "and":
            prev_ws = i > 0 and raw[i - 1].isspace()
            next_ws = i + 3 < n and raw[i + 3].isspace()
            if prev_ws and next_ws:
                part = clean_latex_text(raw[start:i])
                if part and part.lower() != "others":
                    authors.append(part)
                i += 3
                start = i
                continue
        i += 1
    tail = clean_latex_text(raw[start:])
    if tail and tail.lower() != "others":
        authors.append(tail)
    return authors


def parse_bibtex(text: str) -> list[BibEntry]:
    """Parse BibTeX entries with an O(n) single-pass scanner."""
    if len(text.encode("utf-8", errors="ignore")) > MAX_BIB_BYTES:
        return []
    n = len(text)
    i = 0
    lineno = 1
    strings: dict[str, str] = {}
    entries: list[BibEntry] = []

    def advance(k: int = 1) -> None:
        nonlocal i, lineno
        end = min(n, i + k)
        lineno += text.count("\n", i, end)
        i = end

    def skip_ws_and_comments(*, allow_comments: bool = False) -> None:
        nonlocal i, lineno
        while i < n:
            ch = text[i]
            if ch in " \t\r\n":
                if ch == "\n":
                    lineno += 1
                i += 1
            elif allow_comments and ch == "%":
                nl = text.find("\n", i)
                if nl == -1:
                    i = n
                else:
                    lineno += 1
                    i = nl + 1
            else:
                break

    def read_ident(stop_chars: str) -> str:
        nonlocal i
        start = i
        while i < n and text[i] not in stop_chars and not text[i].isspace():
            i += 1
        return text[start:i]

    def read_braced() -> str:
        nonlocal i, lineno
        if i >= n or text[i] != "{":
            return ""
        i += 1
        start = i
        depth = 1
        while i < n and depth > 0:
            ch = text[i]
            if ch == "\n":
                lineno += 1
            elif ch == "\\" and i + 1 < n:
                if text[i + 1] == "\n":
                    lineno += 1
                i += 2
                continue
            elif ch == "{":
                depth += 1
                if depth > MAX_BRACE_DEPTH:
                    # Bail out cleanly to end of balanced group or EOF without recursion.
                    i += 1
                    return text[start : i - 1]
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    val = text[start:i]
                    i += 1
                    return val
            i += 1
        return text[start:i]

    def read_quoted() -> str:
        nonlocal i, lineno
        if i >= n or text[i] != '"':
            return ""
        i += 1
        start = i
        depth = 0
        while i < n:
            ch = text[i]
            if ch == "\n":
                lineno += 1
            elif ch == "\\" and i + 1 < n:
                if text[i + 1] == "\n":
                    lineno += 1
                i += 2
                continue
            elif ch == "{":
                depth = min(depth + 1, MAX_BRACE_DEPTH)
            elif ch == "}" and depth > 0:
                depth -= 1
            elif ch == '"' and depth == 0:
                val = text[start:i]
                i += 1
                return val
            i += 1
        return text[start:i]

    def read_value(close_delim: str) -> str:
        parts: list[str] = []
        while i < n:
            skip_ws_and_comments()
            if i >= n or text[i] in (close_delim, ","):
                break
            ch = text[i]
            if ch == "{":
                parts.append(read_braced())
            elif ch == '"':
                parts.append(read_quoted())
            else:
                tok = read_ident(f",#{close_delim}")
                if tok:
                    # Single-level @string macro lookup (no recursive expansion).
                    parts.append(strings.get(tok.lower(), tok))
                else:
                    break
            skip_ws_and_comments()
            if i < n and text[i] == "#":
                advance(1)
                continue
            break
        return "".join(parts)

    def skip_balanced(open_delim: str, close_delim: str) -> None:
        nonlocal i, lineno
        if i >= n or text[i] != open_delim:
            return
        i += 1
        depth = 1
        while i < n and depth > 0:
            ch = text[i]
            if ch == "\n":
                lineno += 1
            elif ch == "\\" and i + 1 < n:
                if text[i + 1] == "\n":
                    lineno += 1
                i += 2
                continue
            elif ch == open_delim:
                depth = min(depth + 1, MAX_BRACE_DEPTH)
            elif ch == close_delim:
                depth -= 1
            i += 1

    while i < n and len(entries) < MAX_ENTRIES:
        skip_ws_and_comments(allow_comments=True)
        if i >= n:
            break
        at_pos = text.find("@", i)
        if at_pos == -1:
            break
        # Ignore '@' inside top-level '%' comments.
        line_start = text.rfind("\n", 0, at_pos) + 1
        comment_pos = text.find("%", line_start, at_pos)
        if comment_pos != -1:
            nl = text.find("\n", at_pos)
            advance((nl + 1 - i) if nl != -1 else (n - i))
            continue

        advance(at_pos - i)
        entry_line = lineno
        advance(1)  # consume '@'
        etype = read_ident("{}(\r\n\t ").lower()
        skip_ws_and_comments()
        if not etype or i >= n or text[i] not in "{(":
            continue
        open_delim = text[i]
        close_delim = "}" if open_delim == "{" else ")"
        if etype in ("comment", "preamble"):
            skip_balanced(open_delim, close_delim)
            continue

        advance(1)  # consume open_delim
        skip_ws_and_comments()
        if etype == "string":
            k = read_ident(f"={close_delim}").strip().lower()
            skip_ws_and_comments()
            if i < n and text[i] == "=":
                advance(1)
                val = read_value(close_delim)
                if k:
                    strings[k] = val
            while i < n and text[i] != close_delim:
                advance(1)
            if i < n:
                advance(1)
            continue

        cite_key = read_ident(f",{close_delim}").strip()
        skip_ws_and_comments()
        fields: dict[str, str] = {}
        if i < n and text[i] == ",":
            advance(1)
            while i < n:
                skip_ws_and_comments()
                if i >= n:
                    break
                if text[i] == close_delim:
                    advance(1)
                    break
                fname = read_ident(f"=,{close_delim}").strip().lower()
                skip_ws_and_comments()
                if i < n and text[i] == "=":
                    advance(1)
                    fval = read_value(close_delim)
                    if fname:
                        fields[fname] = fval
                elif not fname:
                    advance(1)
                skip_ws_and_comments()
                if i < n and text[i] == ",":
                    advance(1)
        elif i < n and text[i] == close_delim:
            advance(1)

        if cite_key:
            entries.append(BibEntry(entry_type=etype, key=cite_key, line=entry_line, fields=fields))
    return entries


def _entry_to_reference(entry: BibEntry) -> Reference | None:
    f = entry.fields
    raw_title = f.get("title", "")
    title = clean_latex_text(raw_title) or None
    year_m = _YEAR_DIGITS.search(f.get("year") or f.get("date") or "")
    year = int(year_m.group(1)) if year_m else None
    authors = split_bib_authors(f.get("author") or f.get("editor") or "")
    is_book = entry.entry_type in _BOOK_TYPES
    ctx = f"@{entry.entry_type}{{{entry.key}}}"

    # 1. Explicit DOI field
    raw_doi = clean_latex_text(f.get("doi", ""))
    if raw_doi and (m := DOI_RE.search(raw_doi)):
        return Reference(
            kind="doi",
            id=_clean_id(m.group(1)).lower(),
            line=entry.line,
            year=year,
            title=title,
            context=ctx,
            book=is_book,
            label=entry.key,
            authors=authors,
        )

    # 2. Explicit arXiv eprint field or arXiv URL
    raw_eprint = clean_latex_text(f.get("eprint", ""))
    archive_prefix = clean_latex_text(f.get("archiveprefix", "")).lower()
    if raw_eprint and (not archive_prefix or archive_prefix == "arxiv"):
        if m := ARXIV_RE.search(raw_eprint):
            aid = _clean_arxiv(m.group(1))
        elif _BARE_ARXIV_ID.match(raw_eprint):
            aid = _clean_arxiv(raw_eprint)
        else:
            aid = None
        if aid:
            return Reference(
                kind="arxiv",
                id=aid,
                line=entry.line,
                year=year,
                title=title,
                context=ctx,
                book=is_book,
                label=entry.key,
                authors=authors,
            )

    # 3. Explicit PMID field
    raw_pmid = clean_latex_text(f.get("pmid", ""))
    if raw_pmid and raw_pmid.isdigit():
        return Reference(
            kind="pmid",
            id=raw_pmid,
            line=entry.line,
            year=year,
            title=title,
            context=ctx,
            book=is_book,
            label=entry.key,
            authors=authors,
        )

    # 4. URL / howpublished field (check for DOI / arXiv / PubMed / xerj:// inside URL first)
    raw_url = clean_latex_text(f.get("url") or f.get("howpublished") or "")
    if raw_url:
        if m := XERJ_RE.search(raw_url):
            return Reference(
                kind="xerj",
                id=_clean_id(m.group(0)),
                line=entry.line,
                year=year,
                title=title,
                context=ctx,
                book=is_book,
                label=entry.key,
                authors=authors,
            )
        if m := CORPUS_RE.search(raw_url):
            return Reference(
                kind="corpus",
                id=_clean_id(m.group(0)),
                line=entry.line,
                year=year,
                title=title,
                context=ctx,
                book=is_book,
                label=entry.key,
                authors=authors,
            )
        if m := DOI_RE.search(raw_url):
            return Reference(
                kind="doi",
                id=_clean_id(m.group(1)).lower(),
                line=entry.line,
                year=year,
                title=title,
                context=ctx,
                book=is_book,
                label=entry.key,
                authors=authors,
            )
        if m := ARXIV_RE.search(raw_url):
            return Reference(
                kind="arxiv",
                id=_clean_arxiv(m.group(1)),
                line=entry.line,
                year=year,
                title=title,
                context=ctx,
                book=is_book,
                label=entry.key,
                authors=authors,
            )
        if m := PMID_RE.search(raw_url):
            return Reference(
                kind="pmid",
                id=m.group(1) or m.group(2),
                line=entry.line,
                year=year,
                title=title,
                context=ctx,
                book=is_book,
                label=entry.key,
                authors=authors,
            )
        if raw_url.startswith(("http://", "https://")):
            return Reference(
                kind="url",
                id=_clean_id(raw_url.split()[0]),
                line=entry.line,
                year=year,
                title=title,
                context=ctx,
                book=is_book,
                label=entry.key,
                authors=authors,
            )

    # 5. Unlinked BibTeX entry -> search by title
    if not title and not authors:
        return None
    venue = clean_latex_text(f.get("journal") or f.get("booktitle") or f.get("publisher") or "")
    search_parts = [", ".join(authors), f"({year})" if year else "", title or "", venue]
    search_ctx = ". ".join(p for p in search_parts if p) or ctx
    return Reference(
        kind="text",
        id=title or entry.key,
        line=entry.line,
        year=year,
        title=title,
        context=search_ctx,
        book=is_book,
        label=entry.key,
        authors=authors,
    )


def extract_bib_references(text: str) -> list[Reference]:
    """Extract normalized ``Reference`` objects from a BibTeX document."""
    refs: list[Reference] = []
    for entry in parse_bibtex(text):
        ref = _entry_to_reference(entry)
        if ref is not None:
            refs.append(ref)
    return refs


def _strip_tex_comment(line: str) -> str:
    """Strip unescaped LaTeX '%' comments from a single line."""
    i = 0
    n = len(line)
    while i < n:
        if line[i] == "\\":
            i += 2
            continue
        if line[i] == "%":
            return line[:i]
        i += 1
    return line


def parse_tex_citations(text: str) -> TexCitations:
    """Scan a LaTeX file for \\cite keys, \\bibliography targets, and inline \\bibitem blocks.

    Never reads external files and deliberately ignores \\input / \\include directives.
    """
    result = TexCitations()
    verbatim_env: str | None = None
    in_thebib = False
    cleaned_lines: list[str] = []

    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        if verbatim_env is not None:
            cleaned_lines.append("")
            if f"\\end{{{verbatim_env}}}" in raw_line or f"\\end{{{verbatim_env}*}}" in raw_line:
                verbatim_env = None
            continue
        line = _strip_tex_comment(raw_line)
        if vm := _TEX_VERBATIM_BEGIN.search(line):
            cleaned_lines.append("")
            env = vm.group(1)
            if f"\\end{{{env}}}" not in line[vm.end() :] and f"\\end{{{env}*}}" not in line[vm.end() :]:
                verbatim_env = env
            continue
        cleaned_lines.append(line)
        if "\\begin{thebibliography}" in line:
            in_thebib = True
            result.has_thebibliography = True
        if "\\end{thebibliography}" in line:
            in_thebib = False
        if not in_thebib:
            for cm in _TEX_CITE_RE.finditer(line):
                cmd = cm.group(0).split("{", 1)[0]
                is_nocite = cmd.startswith("\\nocite")
                for raw_key in cm.group(1).split(","):
                    key = raw_key.strip()
                    if not key:
                        continue
                    if is_nocite and key == "*":
                        result.nocite_all = True
                        continue
                    lines = result.cited_lines.setdefault(key, [])
                    if lineno not in lines:
                        lines.append(lineno)
            for bm in _TEX_BIB_CMD_RE.finditer(line):
                for raw_spec in bm.group(1).split(","):
                    spec = raw_spec.strip()
                    if spec and spec not in result.bib_specs:
                        result.bib_specs.append(spec)

    # Extract inline \bibitem entries inside \begin{thebibliography}...\end{thebibliography}
    cleaned_text = "\n".join(cleaned_lines)
    for tb in _TEX_THEBIB_RE.finditer(cleaned_text):
        body = tb.group(1)
        body_start_line = cleaned_text.count("\n", 0, tb.start(1)) + 1
        matches = list(_TEX_BIBITEM_RE.finditer(body))
        for idx, bm in enumerate(matches):
            key = bm.group(1).strip()
            item_start = bm.end()
            item_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
            item_text = clean_latex_text(body[item_start:item_end])
            item_line = body_start_line + body.count("\n", 0, bm.start())
            if not item_text:
                continue
            parsed = extract_references(f"## References\n- {item_text}\n")
            if parsed:
                ref = parsed[0]
                ref.line = item_line
                ref.label = key
                result.inline_refs.append(ref)
            else:
                result.inline_refs.append(
                    Reference(kind="text", id=item_text, line=item_line, context=item_text, label=key)
                )

    return result


def resolve_companion_bib_paths(
    tex_path: Path,
    bib_specs: list[str],
    *,
    allowed_roots: tuple[Path, ...] | None = None,
) -> tuple[list[Path], list[str]]:
    """Resolve relative ``.bib`` paths declared inside ``tex_path`` safely.

    Returns ``(existing_safe_paths, rejected_specs)``. Any absolute path, ``..`` segment,
    control character, non-``.bib`` suffix, or symlink escaping ``tex_path.parent`` (or
    ``allowed_roots`` when set) is rejected fail-closed.
    """
    tex_dir = tex_path.resolve(strict=False).parent
    safe_paths: list[Path] = []
    rejected: list[str] = []
    seen: set[Path] = set()

    for raw_spec in bib_specs:
        spec = raw_spec.strip()
        if not spec:
            continue
        if "\x00" in spec or any(ord(ch) < 32 for ch in spec):
            rejected.append(raw_spec)
            continue
        # Reject absolute paths, drive prefixes, and parent directory traversal.
        if spec.startswith(("/", "\\")) or ":" in spec or "\\" in spec:
            rejected.append(raw_spec)
            continue
        rel = Path(spec if spec.lower().endswith(".bib") else f"{spec}.bib")
        if rel.is_absolute() or ".." in rel.parts or rel.suffix.lower() != ".bib":
            rejected.append(raw_spec)
            continue

        candidate = tex_dir / rel
        try:
            resolved = candidate.resolve(strict=False)
        except (OSError, RuntimeError, ValueError):
            rejected.append(raw_spec)
            continue

        if not resolved.is_relative_to(tex_dir):
            rejected.append(raw_spec)
            continue
        if allowed_roots is not None and not any(resolved.is_relative_to(r) for r in allowed_roots):
            rejected.append(raw_spec)
            continue
        if resolved.suffix.lower() != ".bib":
            rejected.append(raw_spec)
            continue

        # Missing companion .bib (e.g. standalone .tex snippet) is skipped without reading.
        if not candidate.exists() and not candidate.is_symlink():
            continue
        # Dangling symlink or non-regular target under the tex dir fails closed as rejected.
        if not resolved.exists() or resolved.is_dir():
            rejected.append(raw_spec)
            continue
        if resolved not in seen:
            seen.add(resolved)
            safe_paths.append(candidate)

    return safe_paths, rejected
