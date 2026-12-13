"""Compare what the document says about each citation with what the registry says."""

from __future__ import annotations

import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from .evidence import UNKNOWN, evidence_level
from .extract import TITLE_RE, extract_references
from .models import Finding, QuoteCheck, QuoteSpan, Record, Reference, XerjResult
from .sources import Lookup, LookupFailed
from .text import (
    CJK,
    SourceTextCache,
    compare_authors,
    compare_titles,
    is_number,
    letters,
    match_quote,
    quote_excerpt,
    quote_found,
)
from .web import check_page
from .xerj import XERJ_STATUS_MAP, extract_source_field, parse_xerj_uri, verify_xerj_span

__all__ = ["check_documents", "check_reference", "check_text", "compare_titles", "quote_found"]

_RETRACTED_PREFIX = re.compile(
    r"^(?:\[?\s*retracted(?:\s+article)?\s*\]?\s*[:—–-]\s*|retracted\s*:\s*)",
    re.IGNORECASE,
)
_TITLE_PUNCT = str.maketrans(
    {
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "―": "-",
        "−": "-",
    }
)


def check_reference(
    ref: Reference,
    lookup: Lookup,
    web: bool = True,
    search: bool = True,
    *,
    corpus_verifier: object | None = None,
    verifiers: object | None = None,
    source_texts: SourceTextCache | None = None,
) -> Finding:
    if ref.kind == "marker":
        f = Finding(ref, status="error")
        for q in ref.quotes:
            _record_quote(f, q, None, None, "dangling_citation")
        f.quote_checks.sort(key=lambda check: check.line)
        return f
    f = _check_source_reference(
        ref,
        lookup,
        web=web,
        search=search,
        corpus_verifier=corpus_verifier,
        verifiers=verifiers,
        source_texts=source_texts if source_texts is not None else SourceTextCache(),
    )
    f.source_status = f.status
    if ref.quotes and not f.quote_checks:
        _other_quotes(f)
    f.quote_checks.sort(key=lambda check: check.line)
    if ref.uncited:
        f.uncited = True
        f.status = "error"
    return f


def _record_quote(
    f: Finding,
    q: str,
    found: bool | None,
    source: str | None,
    reason: str | None = None,
    excerpt: str | None = None,
    advisory: str | None = None,
) -> None:
    if found is True and advisory is None and is_number(q):
        advisory = "number_only"
    for span in f.ref.quote_spans.get(q, [QuoteSpan(f.ref.line, f.ref.line)]):
        f.quote_checks.append(QuoteCheck(span.line, q, found, source, reason, excerpt, advisory))


def _other_quotes(f: Finding) -> None:
    """Account for all quotes, including when the source itself could not be checked."""
    result = f.web or f.xerj or f.corpus
    answers = dict(result.quotes if result else f.quotes)
    for q in f.ref.quotes:
        found = answers.get(q)
        source = "web" if f.web else f.ref.kind
        excerpt = None
        reason = None
        if found and result:
            excerpt = result.excerpts.get(q)
        elif found is None:
            if f.web and not letters(q):
                reason = "empty_quote"
            elif f.web and f.web.state == "alive":
                reason = f.web.detail or ("web_language_mismatch" if CJK.search(q) else "unreadable")
            elif result:
                reason = result.state
            elif f.ref.kind == "url":
                reason = "web_skipped"
            elif f.exists is False:
                reason = "identifier_not_found"
            else:
                reason = f.note or ("lookup_failed" if f.error else "unavailable")
        hint = f.web.advisories.get(q) if f.web else None
        _record_quote(f, q, found, source if found is not None else None, reason, excerpt, hint)


def _registry_quotes(
    f: Finding, record: Record, lookup: Lookup | None, source_texts: SourceTextCache
) -> None:
    """Keep the abstract answer independent of title and full-text fallback."""
    fulltext = None
    attempted = False
    for q in f.ref.quotes:
        if not letters(q):
            f.quotes.append((q, None))
            _record_quote(f, q, None, None, "empty_quote")
            continue
        found, hint = match_quote(q, record.abstract, cache=source_texts)
        f.abstract_matches[q] = found
        source, original = "abstract", record.abstract
        if not found and (title := match_quote(q, record.title, cache=source_texts))[0]:
            found, hint = title
            source, original = "title", record.title
        elif found is False or (not record.abstract and not CJK.search(q)):
            if not attempted and callable(getattr(lookup, "fulltext", None)):
                attempted = True
                fulltext = lookup.fulltext(record)
                f.fulltext_checked = bool(fulltext)
            if fulltext:
                hit, fulltext_hint = match_quote(q, fulltext, cache=source_texts)
                if hit is not None:
                    source = "abstract+fulltext" if found is False and not hit else "fulltext"
                    found, hint, original = hit, fulltext_hint, fulltext
        reason = None
        if found is None:
            source = None
            reason = "language_mismatch" if record.abstract and CJK.search(q) else "no_text"
        excerpt = quote_excerpt(q, original, cache=source_texts) if found and original else None
        f.quotes.append((q, found))
        _record_quote(f, q, found, source, reason, excerpt, hint)


def _check_corpus_reference(ref: Reference, corpus_verifier: object | None) -> Finding:
    from .corpus import CORPUS_STATUS_MAP, CorpusConfig, CorpusVerifier

    verifier = (
        corpus_verifier if isinstance(corpus_verifier, CorpusVerifier) else CorpusVerifier(CorpusConfig())
    )
    result = verifier.verify_uri(ref.id, quotes=ref.quotes)
    status = CORPUS_STATUS_MAP.get(result.state, "unchecked")
    exists: bool | None = None
    if result.state in ("verified", "quote_mismatch", "sha256_mismatch", "offset_out_of_range"):
        exists = True
    elif result.state in ("doc_not_found", "pack_not_found"):
        exists = False
    error = result.detail if status == "unchecked" else None
    return Finding(ref, status=status, exists=exists, error=error, corpus=result)


def _check_source_reference(
    ref: Reference,
    lookup: Lookup,
    web: bool = True,
    search: bool = True,
    *,
    source_texts: SourceTextCache,
    corpus_verifier: object | None = None,
    verifiers: object | None = None,
) -> Finding:
    if ref.kind == "xerj":
        return _check_xerj_reference(ref, lookup)
    if ref.kind == "corpus":
        return _check_corpus_reference(ref, corpus_verifier)
    if ref.kind == "text":
        return _check_text_reference(ref, lookup, search, source_texts)
    if ref.kind == "url" and not web:
        return Finding(ref, status="unchecked")
    if ref.kind == "url":
        page_http = getattr(lookup, "web_http", getattr(lookup, "http", None))
        result = check_page(ref, page_http, source_texts=source_texts)
        status = {"alive": "ok", "dead": "warning", "blocked": "unchecked", "failed": "unchecked"}[
            result.state
        ]
        if result.state == "alive" and any(ok is False for _, ok in result.quotes):
            status = "warning"
        error = result.detail if result.state == "failed" else None
        return Finding(ref, status=status, web=result, error=error)
    if ref.kind not in ("doi", "pmid", "arxiv"):
        if verifiers is not None:
            from .verifiers import VerifierContext

            plugin_finding = verifiers.verify(ref, VerifierContext(web=web, search=search))
            if plugin_finding is not None:
                spec = verifiers.for_kind(ref.kind)
                if spec is not None and not plugin_finding.plugin:
                    plugin_finding.plugin = spec.name
                return plugin_finding
        return Finding(ref, status="unchecked", error=f"no verifier enabled for scheme '{ref.kind}'")

    try:
        if ref.kind == "doi":
            record = lookup.doi(ref.id)
        elif ref.kind == "pmid":
            record = lookup.pmid(ref.id)
        else:
            record = lookup.arxiv(ref.id)
    except LookupFailed as e:
        return Finding(ref, status="unchecked", error=str(e))
    if record is None:
        return Finding(ref, status="error", exists=False)
    return _compare(Finding(ref, status="ok", exists=True, record=record), lookup, source_texts)


def _check_xerj_reference(ref: Reference, lookup: Lookup) -> Finding:
    parsed, err = parse_xerj_uri(ref.id)
    if parsed is None:
        return Finding(ref, status="error", xerj=XerjResult(state="invalid_uri", detail=err))

    outcome = lookup.xerj_doc(parsed.index, parsed.doc_id)
    if outcome.state in ("auth_error", "xerj_unconfigured", "network_error"):
        detail = outcome.detail or outcome.state
        return Finding(
            ref,
            status="unchecked",
            error=detail,
            xerj=XerjResult(
                state=outcome.state,
                index=parsed.index,
                doc_id=parsed.doc_id,
                field=parsed.field,
                offset_mode=parsed.offset_mode,
                start=parsed.start,
                end=parsed.end,
                detail=detail,
            ),
        )
    if outcome.state == "doc_not_found":
        return Finding(
            ref,
            status="error",
            exists=False,
            xerj=XerjResult(
                state="doc_not_found",
                index=parsed.index,
                doc_id=parsed.doc_id,
                field=parsed.field,
                offset_mode=parsed.offset_mode,
                start=parsed.start,
                end=parsed.end,
                detail=outcome.detail,
            ),
        )

    resolved_field, full_text = extract_source_field(outcome.source, parsed.field)
    if full_text is None:
        detail = (
            f"field '{parsed.field}' missing or non-text"
            if parsed.field
            else "no text field found (probed: text, body, content, code)"
        )
        return Finding(
            ref,
            status="error",
            exists=True,
            xerj=XerjResult(
                state="field_missing",
                index=parsed.index,
                doc_id=parsed.doc_id,
                field=resolved_field,
                offset_mode=parsed.offset_mode,
                start=parsed.start,
                end=parsed.end,
                detail=detail,
            ),
        )

    strict_ws = bool(getattr(getattr(lookup, "xerj_config", None), "strict_whitespace", False))
    result = verify_xerj_span(
        full_text,
        offset_mode=parsed.offset_mode,
        start=parsed.start,
        end=parsed.end,
        quotes=ref.quotes,
        strict_whitespace=strict_ws,
        index=parsed.index,
        doc_id=parsed.doc_id,
        field=resolved_field,
    )
    return Finding(ref, status=XERJ_STATUS_MAP[result.state], exists=True, xerj=result)


def _check_text_reference(
    ref: Reference, lookup: Lookup, search: bool, source_texts: SourceTextCache
) -> Finding:
    if CJK.search(ref.title or ref.context):
        return Finding(ref, status="unchecked", note="cjk")
    if not search:
        return Finding(ref, status="unchecked", note="search_off")
    if not ref.title:
        return Finding(ref, status="unchecked", note="no_title")
    try:
        hit = lookup.find(ref)
    except LookupFailed as e:
        return Finding(ref, status="unchecked", error=str(e))
    if hit is None:
        if ref.book:  # most books are in neither registry: not finding one says nothing
            return Finding(ref, status="unchecked", note="book")
        # Not an error: reports and reworded titles are missing from both registries too.
        return Finding(ref, status="warning", note="not_found")
    via, record = hit
    full: Record | None = None
    try:
        if record.doi:
            full = lookup.doi(record.doi)
        elif record.pmid:
            full = lookup.pmid(record.pmid)
    except LookupFailed:
        pass  # the search result already has the title and year
    f = Finding(ref, status="ok", exists=True, record=full or record, found_via=via)
    return _compare(f, lookup, source_texts)


def _fold_title_span(s: str) -> str:
    folded = unicodedata.normalize("NFKC", s).translate(_TITLE_PUNCT)
    return re.sub(r"\s+", " ", folded).strip().casefold()


def _complete_title(ref: Reference, registered: str | None, *, retracted: bool = False) -> Reference:
    """Extend a title cut at a period only if the complete title is present at that exact position."""
    if not ref.title or not registered:
        return ref
    match = TITLE_RE.search(ref.context)
    if not match or match[1] != ref.title:
        return ref
    candidates = [registered]
    if retracted:
        stripped = _RETRACTED_PREFIX.sub("", registered).strip()
        if stripped and stripped != registered:
            candidates.append(stripped)
    prefix = _fold_title_span(ref.title) + ". "
    start = match.start(1)
    for cand in candidates:
        target = _fold_title_span(cand.removesuffix("."))
        if not target.startswith(prefix):
            continue
        for end in range(match.end(1), len(ref.context) + 1):
            if end < len(ref.context) and ref.context[end] not in ".,:;。":
                continue
            written = ref.context[start:end]
            if _fold_title_span(written) == target:
                return replace(ref, title=written)
    return ref


def _compare(f: Finding, lookup: Lookup | None, source_texts: SourceTextCache) -> Finding:
    record = f.record
    f.retracted = bool(record.retracted)
    ref = f.ref = _complete_title(f.ref, record.title, retracted=f.retracted)
    f.title_match = compare_titles(ref.title, record.title)
    if f.retracted and record.title and f.title_match in ("partial", "mismatch"):
        # Publishers prepend "RETRACTED: " to the registered title after retraction.
        cleaned_title = _RETRACTED_PREFIX.sub("", record.title).strip()
        if cleaned_title and cleaned_title != record.title:
            f.title_match = compare_titles(ref.title, cleaned_title)
    years = record.years or ([record.year] if record.year else [])
    if ref.year and years:
        # Papers have online, print and issue years; any of them, give or take one, is fine.
        f.year_match = any(abs(ref.year - y) <= 1 for y in years)
    f.author_match = compare_authors(ref.authors, record.authors)
    _registry_quotes(f, record, lookup, source_texts)
    f.evidence = (
        evidence_level(record.pub_types, record.humans, record.animals)
        if record.source == "pubmed"
        else UNKNOWN
    )

    if f.retracted or f.title_match == "mismatch":
        f.status = "error"
    elif (
        f.title_match == "partial"
        or f.year_match is False
        or f.author_match == "mismatch"
        or any(ok is False for _, ok in f.quotes)
    ):
        f.status = "warning"
    return f


def _extract_for_document(path: str, text: str) -> tuple[list[Reference], object | None]:
    """Dispatch document extraction by suffix, lazily importing BibTeX/LaTeX only when needed."""
    suffix = "" if path in ("", "-") else Path(path).suffix.lower()
    if suffix == ".bib":
        from .bibtex import extract_bib_references

        return extract_bib_references(text), None
    if suffix == ".tex":
        from .bibtex import parse_tex_citations

        tex_info = parse_tex_citations(text)
        return list(tex_info.inline_refs), tex_info
    stripped = text.lstrip()
    if stripped.startswith(("@", "%")):
        from .bibtex import extract_bib_references, looks_like_bibtex

        if looks_like_bibtex(text):
            return extract_bib_references(text), None
    return extract_references(text), None


def _link_tex_and_bib(
    refs_by_path: dict[str, list[Reference]],
    tex_infos: dict[str, object],
) -> dict[tuple[str, str], dict[str, set[int]]]:
    """Bind LaTeX \\cite{key} usages to companion .bib and inline \\bibitem entries.

    Returns a per-entry citation map ``{(bib_path, cite_key): {tex_path: {lines}}}`` so
    incremental ``--diff`` scoping only selects entries touched by changed lines in the
    exact ``.tex`` file that cited them.
    """
    bib_cite_origins: dict[tuple[str, str], dict[str, set[int]]] = {}
    if not tex_infos:
        return bib_cite_origins
    from .bibtex import resolve_companion_bib_paths

    resolved_to_key = {Path(p).resolve(strict=False): p for p in refs_by_path if p not in ("", "-")}
    bib_used_keys: dict[str, set[str]] = {}
    bib_nocite_all: set[str] = set()
    linked_bib_paths: set[str] = set()

    for tex_path_str, tex_info in tex_infos.items():
        tex_refs = refs_by_path[tex_path_str]
        key_to_refs: dict[str, list[Reference]] = {}
        for ref in tex_refs:
            if ref.label:
                key_to_refs.setdefault(ref.label, []).append(ref)

        companion_keys: list[str] = []
        if tex_path_str not in ("", "-") and tex_info.bib_specs:
            safe_paths, _ = resolve_companion_bib_paths(Path(tex_path_str), tex_info.bib_specs)
            for cand in safe_paths:
                matched_key = resolved_to_key.get(cand.resolve(strict=False))
                if matched_key and matched_key not in companion_keys:
                    companion_keys.append(matched_key)
        if tex_info.bib_specs and not companion_keys:
            tex_parent = Path(tex_path_str).parent
            for spec in tex_info.bib_specs:
                norm = spec if spec.lower().endswith(".bib") else f"{spec}.bib"
                cand_str = str(tex_parent / norm)
                if cand_str in refs_by_path and cand_str not in companion_keys:
                    companion_keys.append(cand_str)

        bib_entry_keys: dict[str, set[str]] = {}
        for bib_key in companion_keys:
            linked_bib_paths.add(bib_key)
            if tex_info.nocite_all:
                bib_nocite_all.add(bib_key)
            labels: set[str] = set()
            for ref in refs_by_path[bib_key]:
                if ref.label:
                    key_to_refs.setdefault(ref.label, []).append(ref)
                    labels.add(ref.label)
            bib_entry_keys[bib_key] = labels

        has_known_bibliography = bool(companion_keys or tex_info.has_thebibliography)
        if not has_known_bibliography:
            continue

        for cite_key, lines in tex_info.cited_lines.items():
            targets = key_to_refs.get(cite_key)
            if targets:
                for t in targets:
                    t.used_lines = sorted(set(t.used_lines) | set(lines))
                for bib_key in companion_keys:
                    if cite_key in bib_entry_keys.get(bib_key, ()):
                        bib_used_keys.setdefault(bib_key, set()).add(cite_key)
                        bib_cite_origins.setdefault((bib_key, cite_key), {}).setdefault(
                            tex_path_str, set()
                        ).update(lines)
            else:
                tex_refs.append(
                    Reference(
                        kind="marker",
                        id=cite_key,
                        line=lines[0],
                        label=cite_key,
                        used_lines=list(lines),
                    )
                )

        if not tex_info.nocite_all:
            for ref in tex_refs:
                if ref.kind != "marker" and ref.label and not ref.used_lines:
                    ref.uncited = True
        tex_refs.sort(key=lambda r: r.line)

    for bib_key in linked_bib_paths:
        if bib_key in bib_nocite_all:
            continue
        used = bib_used_keys.get(bib_key, set())
        for ref in refs_by_path[bib_key]:
            if ref.label and ref.label not in used:
                ref.uncited = True
    return bib_cite_origins


def _filter_by_changed_lines(
    refs_by_path: dict[str, list[Reference]],
    changed_lines: dict[str, set[int]],
    bib_cite_origins: dict[tuple[str, str], dict[str, set[int]]],
) -> dict[str, list[Reference]]:
    """Keep only references touched directly or cited by a changed line."""
    resolved_changed = {Path(p).resolve(strict=False): lines for p, lines in changed_lines.items()}

    def lines_for(p: str) -> set[int]:
        if p in changed_lines:
            return changed_lines[p]
        if p not in ("", "-"):
            return resolved_changed.get(Path(p).resolve(strict=False), set())
        return set()

    filtered: dict[str, list[Reference]] = {}
    for path, refs in refs_by_path.items():
        file_changed = lines_for(path)
        kept: list[Reference] = []
        is_bib = Path(path).suffix.lower() == ".bib"
        for r in refs:
            cited_in_tex_diff = False
            if is_bib and r.label:
                origins = bib_cite_origins.get((path, r.label), {})
                cited_in_tex_diff = any(bool(lines_for(tp) & tlines) for tp, tlines in origins.items())
            if r.line in file_changed or cited_in_tex_diff:
                kept.append(r)
                continue
            touched = {
                q: selected
                for q, spans in r.quote_spans.items()
                if (selected := [s for s in spans if s.touches(file_changed)])
            }
            if touched or file_changed.intersection(r.used_lines):
                if r.quote_spans:
                    r.quote_spans = touched
                    r.quotes = list(touched)
                kept.append(r)
        filtered[path] = kept
    return filtered


def check_documents(
    texts: dict[str, str],
    lookup: Lookup | None = None,
    web: bool = True,
    search: bool = True,
    *,
    changed_lines: dict[str, set[int]] | None = None,
    corpus_config: object | None = None,
    verifiers: object | None = None,
) -> dict[str, list[Finding]]:
    """Verify multiple documents in two passes: extract and batch-prefetch across all files first."""
    lookup = lookup or Lookup()
    refs_by_path: dict[str, list[Reference]] = {}
    tex_infos: dict[str, object] = {}
    plugin_schemes = getattr(verifiers, "schemes", ()) if verifiers else ()
    for path, text in texts.items():
        refs, tex_info = _extract_for_document(path, text)
        if plugin_schemes:
            from .verifiers import extract_plugin_references

            extra = extract_plugin_references(text, plugin_schemes)
            if extra:
                refs = sorted([*refs, *extra], key=lambda r: r.line)
        refs_by_path[path] = refs
        if tex_info is not None:
            tex_infos[path] = tex_info
    bib_cite_origins = _link_tex_and_bib(refs_by_path, tex_infos)
    if changed_lines is not None:
        refs_by_path = _filter_by_changed_lines(refs_by_path, changed_lines, bib_cite_origins)

    all_refs = [r for refs in refs_by_path.values() for r in refs]
    if not all_refs:
        return {path: [] for path in texts}

    dois = [r.id for r in all_refs if r.kind == "doi"]
    pmids = [r.id for r in all_refs if r.kind == "pmid"]
    arxivs = [r.id for r in all_refs if r.kind == "arxiv"]
    xerj_uris = [r.id for r in all_refs if r.kind == "xerj"]
    has_corpus = any(r.kind == "corpus" for r in all_refs)
    if search:
        # One search at a time (Crossref's limit); Lookup.find memoizes repeated contexts.
        for r in all_refs:
            if r.kind == "text" and r.title and not CJK.search(r.title or r.context):
                try:
                    hit = lookup.find(r)
                except LookupFailed:
                    continue
                if hit and hit[1].doi:
                    dois.append(hit[1].doi)
    lookup.prefetch(dois=dois, pmids=pmids, arxivs=arxivs)
    if xerj_uris and callable(getattr(lookup, "prefetch_xerj", None)):
        lookup.prefetch_xerj(xerj_uris)

    corpus_verifier = None
    if has_corpus:
        from .corpus import CorpusConfig, CorpusVerifier

        cfg = corpus_config if isinstance(corpus_config, CorpusConfig) else CorpusConfig()
        corpus_verifier = CorpusVerifier(cfg)

    if verifiers:
        from .verifiers import VerifierContext

        verifiers.prefetch(all_refs, VerifierContext(web=web, search=search))

    source_texts = SourceTextCache()
    with ThreadPoolExecutor(max_workers=lookup.workers) as pool:
        flat_findings = list(
            pool.map(
                lambda ref: check_reference(
                    ref,
                    lookup,
                    web,
                    search,
                    corpus_verifier=corpus_verifier,
                    verifiers=verifiers,
                    source_texts=source_texts,
                ),
                all_refs,
            )
        )

    out: dict[str, list[Finding]] = {}
    idx = 0
    for path, refs in refs_by_path.items():
        nxt = idx + len(refs)
        out[path] = flat_findings[idx:nxt]
        idx = nxt
    return out


def check_text(
    text: str,
    lookup: Lookup | None = None,
    web: bool = True,
    search: bool = True,
    *,
    corpus_config: object | None = None,
    verifiers: object | None = None,
) -> list[Finding]:
    return check_documents(
        {"": text},
        lookup=lookup,
        web=web,
        search=search,
        corpus_config=corpus_config,
        verifiers=verifiers,
    )[""]
