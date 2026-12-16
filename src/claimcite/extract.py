"""Find citations in plain text / Markdown and the metadata the author wrote next to them.

Supported citation forms:
  - DOI: https://doi.org/10.x/y, doi:10.x/y, or a bare 10.x/y
  - PMID: "PMID: 123" or https://pubmed.ncbi.nlm.nih.gov/123
  - arXiv: "arXiv:1706.03762" or https://arxiv.org/abs/1706.03762
  - local XERJ spans: xerj://<index>/<doc_id>#b=<start>[-<end>][&f=<field>] (and #c=, #offset=)
  - any other http(s) link (fetched and checked for availability and quoted text)

Soft-wrapped paragraphs and indented multi-line list items are unwrapped while keeping exact
source line numbers. Quotes and years written either before or in the same sentence after an
identifier are attached, and numbered markers (``[1]``, ``[^note]``, ``[1-3]``) as well as
unambiguous author-year citations (``(Hölzel et al., 2011)``, ``Hölzel et al. (2011)``) link
body quotes to the matching reference-list entry.
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from typing import NamedTuple

from .models import QuoteSpan, Reference
from .text import is_number

_ASCII_TOKEN = r"[^\s<>\"'\u0080-\uffff]+"
# No re.I here: case-folding would make the non-ASCII exclusion also drop "s" and "k" (ſ, K).
DOI_RE = re.compile(r"(?i:https?://(?:dx\.)?doi\.org/|\bdoi:\s*)?\b(10\.\d{4,9}/" + _ASCII_TOKEN + ")")
PMID_RE = re.compile(
    r"\bPMID:?\s*(\d{1,9})\b|https?://pubmed\.ncbi\.nlm\.nih\.gov/(\d{1,9})/?", re.IGNORECASE
)
_ARXIV_ID = r"(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z]{2})?/\d{7})(?:v\d+)?"
ARXIV_RE = re.compile(
    r"(?:\barxiv:\s*|https?://(?:export\.)?arxiv\.org/(?:abs|pdf|html)/)("
    + _ARXIV_ID
    + r")(?:/|\.pdf)?(?!\.\d|[\w-])",
    re.IGNORECASE,
)
URL_RE = re.compile(r"https?://" + _ASCII_TOKEN)
# Inline (?i:...) only on the scheme: global re.I would fold Kelvin K / long-s into the non-ASCII exclusion.
XERJ_RE = re.compile(r"(?i:xerj://)" + _ASCII_TOKEN)
CORPUS_RE = re.compile(r"(?i:corpus://)" + _ASCII_TOKEN)
_LINK_LABEL_ONLY = re.compile(r"\s*\[[^\]\n]+\]\s*")
# A publisher link carries the DOI followed by the name of the page: .../10.3389/fpsyg.2021.744551/full
PAGE_SUFFIX = re.compile(
    r"(?:/(?:full|abstract|fulltext|pdf|epdf|pdfdirect|html|summary|references|figures))+$|\.pdf$",
    re.IGNORECASE,
)

YEAR_RE = re.compile(r"\((\d{4})(?:-\d{1,2}(?:-\d{1,2})?)?[a-z]?\)")
RIGHT_YEAR_RE = re.compile(r"(?:\(|[,，]\s*)((?:1[89]|20)\d{2})[a-z]?\s*[)）]")
TITLE_RE = re.compile(r"\(\d{4}[^)]*\)\.\s*(.+?)(?:\.\s|\.?\s*$|[：:]\s*[「“\"])")
# "Journal of X, 41(2), 181-202": the author gave the journal, not the title.
JOURNAL_ONLY = re.compile(r"^[^.?!]{3,150},\s*\d+\s*(?:\(\d+\))?\s*(?:,\s*[eE]?\d+(?:[-–]\d+)?)?$")
# "Is it true? Psychological Science, 26": title ends at the question mark.
TITLE_THEN_JOURNAL = re.compile(r"^(.+?[?!])\s+[A-Z][^?!]*,\s*\d+.*$")
QUOTE_RES = [re.compile(r"「(.+?)」"), re.compile(r"“(.+?)”"), re.compile(r'"([^"]*)"')]
LEADING_NOISE = re.compile(
    r"^(?:\s|[.；;,，、]|（[^）]*）|\([^)]*\)(?=\s*[；;])|[-*]\s*|来源[：:]|Sources?:)+", re.IGNORECASE
)

# A reference-list entry: "[1] …", "[^note]: …", "1. …" or "1) …" at the start of a line.
DEF_RE = re.compile(r"^\s*(?:\[(\^?[\w-]+)\]:?|(\d{1,3})[.)])\s+")
_BRACKET_DEF_RE = re.compile(r"^\s*\[\^?[\w-]+\]:?\s")
_MARK_INNER = r"\^[\w-]+|\d{1,3}(?:\s*[-–,]\s*\d{1,3})*"
# A marker in the body: [1], [^note], [1, 2], [1-3], or adjacent [1][2]. Not Markdown "[x](…)", "[x][ref]" or "[x]:".
MARK_RE = re.compile(rf"\[({_MARK_INNER})\](?![(:]|\[(?!(?:{_MARK_INNER})\]))")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE_RE = re.compile(r"`[^`]*`")
SENTENCE_END = re.compile(r"[。！？!?]|\.(?=\s|$)")
CLAUSE_STOP = re.compile(r"[。！？!?；;]|(?<!\b(?:al|vs|cf))\.(?=\s|$)", re.IGNORECASE)

_TRAILING = ".,;:!?"
_PAIRS = ((")", "("), ("]", "["), ("}", "{"))

# A heading that starts a reference list: "## References", "📄 参考文献", "参考文献与出处", "Sources:" on its own line.
_REF_NOUN = (
    r"(?:references?|bibliography|works cited|literature cited|cited literature|sources|citations"
    r"|参考文献|参考资料|引用文献|文献|资料来源|引用来源|出处)"
)
REF_HEADING = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:\*\*)?\s*(?:[^\x00-\x7f\u3000-\u303f\uff00-\uffef\u4e00-\u9fff]+\s*)?"
    r"(?:\d+[.、]?\s*)?"
    + _REF_NOUN
    + r"(?:\s*(?:and|&|与|及|和|/)\s*"
    + _REF_NOUN
    + r")?\s*[:：]?\s*(?:\*\*)?\s*$",
    re.IGNORECASE,
)
HEADING = re.compile(r"^\s*#{1,6}\s")
LIST_MARK = re.compile(r"^\s*(?:[-*+]\s+|\[(?:\^?[\w-]+)\]:?\s+|\d{1,3}[.)]\s+)")
ANY_YEAR = re.compile(r"(?<!\d)(1[89]\d{2}|20\d{2})(?!\d)")
# Chinese national standard GB/T 7714: "作者. 题名[J]. 刊名, 2020, 52(3): 301-310."
GBT_TITLE = re.compile(r"(?:^|[.。]\s*)([^.。\[\]]+?)\s*\[(?:[JMCDNRSPGZA]|EB)(?:/OL)?\]")
# MLA: Smith, John. "Title of the Paper." Journal …
MLA_TITLE = re.compile(r"[“\"]([^”\"]{8,}?)[.,]?[”\"]")
# Harvard without the full stop: "Smith, J. (2019) Title. Journal"
HARVARD_TITLE = re.compile(r"\((?:1[89]|20)\d{2}[a-z]?\)\s+([^.?!]{8,}[?!]?)")
# Vancouver / PubMed style: "Hölzel BK, Carmody J, et al. Title. Journal. 2011;191(1):36-43."
AUTHORS_END = re.compile(r"(?:\bet al|\b[A-Z]{1,3}|等)$")

_FIRST_SURNAME = re.compile(
    r"^([A-ZÀ-ÖØ-Þa-zà-öø-ÿ][\w'’-]{1,30}|[\u4e00-\u9fff]{2,4})"
    r"(?=\s+(?:[A-Z]{1,4}\b|et\s+al\b|and\b|&|等)|[.,，\s(（])"
)
_PAREN_GROUP = re.compile(r"[\(（]([^()（）]{4,120}?)[\)）]")
_PAREN_CITE = re.compile(
    r"^\s*(?:see\s+|e\.g\.,?\s+|cf\.\s+)?"
    r"([A-ZÀ-ÖØ-Þ][\w'’-]{1,30}|[\u4e00-\u9fff]{2,4})"
    r"(?:\s+(?:et\s+al\.?|等|(?:&|and)\s+[A-ZÀ-ÖØ-Þ][\w'’-]{1,30}))?"
    r"\s*[,，]?\s*((?:1[89]|20)\d{2})[a-z]?\s*$",
    re.IGNORECASE,
)
_NARRATIVE_CITE = re.compile(
    r"\b([A-ZÀ-ÖØ-Þ][\w'’-]{1,30}|[\u4e00-\u9fff]{2,4})"
    r"(?:\s+(?:et\s+al\.?|等|(?:&|and)\s+[A-ZÀ-ÖØ-Þ][\w'’-]{1,30}))?"
    r"\s*[\(（]((?:1[89]|20)\d{2})[a-z]?[\)）]"
)
_AUTHOR_STOP_WORDS = frozenset(
    {
        "see",
        "in",
        "the",
        "for",
        "from",
        "with",
        "and",
        "or",
        "by",
        "of",
        "to",
        "on",
        "at",
        "as",
        "a",
        "an",
        "table",
        "figure",
        "fig",
        "box",
        "section",
        "chapter",
        "appendix",
        "study",
        "trial",
        "report",
        "guideline",
        "guidelines",
        "review",
        "analysis",
        "meta",
        "evidence",
        "data",
        "results",
        "summary",
        "note",
        "notes",
        "draft",
        "source",
        "sources",
        "reference",
        "references",
        "citation",
        "citations",
        "paper",
        "article",
        "journal",
        "update",
        "erratum",
        "retraction",
        "clinical",
        "daily",
        "new",
        "prior",
        "earlier",
        "recent",
        "current",
        "who",
        "cdc",
        "fda",
        "nih",
        "nice",
        "ema",
        "unesco",
        "unicef",
        "lancet",
        "nature",
        "science",
        "jama",
        "bmj",
        "nejm",
        "editors",
        "editor",
        "author",
        "authors",
        "group",
        "team",
        "panel",
        "committee",
        "board",
        "council",
        "world",
        "national",
        "american",
        "european",
        "international",
        "institute",
        "center",
        "centre",
        "university",
        "ministry",
        "department",
        "agency",
        "office",
        "commission",
        "foundation",
        "association",
        "society",
        "academy",
        "college",
        "organization",
        "organisation",
        "aspree",
        "sprint",
    }
)
_SURNAME_PART = r"(?:(?:van|von|de|del|della|der|di|du|la|le|st\.?|al|el|mc|mac)\s+)?[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]{1,28}"
_INITIALS_PART = r"(?:[A-Z]\.?(?:\s*[A-Z]\.?){0,3})"
_AUTHOR_WITH_INIT_RE = re.compile(
    rf"^(?:({_SURNAME_PART})\s*,\s*{_INITIALS_PART}|({_SURNAME_PART})\s+{_INITIALS_PART})$"
)
_SINGLE_SURNAME_RE = re.compile(rf"^({_SURNAME_PART})$")
_ET_AL_TAIL = re.compile(r"(?:,\s*|\s+)(?:et\s+al\.?|等)\s*$", re.IGNORECASE)
_CLAUSE_BREAK_FOR_AUTHOR = re.compile(r"[。！？!?；;:\n]|(?<!\b[A-Z])(?<!\bet al)\.\s+")


def _parse_author_list(raw: str, *, allow_bare_surname: bool = False) -> list[str]:
    """Conservatively extract stated author surnames from an author block."""
    cand = LIST_MARK.sub("", raw, count=1).replace("*", "").replace("_", "").strip()
    cand = LEADING_NOISE.sub("", cand).strip(" ,.;:")
    if not cand or len(cand) > 200 or any(ch in cand for ch in '"\'“”「」()[]{}<>/@0123456789'):
        return []
    has_et_al = bool(_ET_AL_TAIL.search(cand))
    if has_et_al:
        cand = _ET_AL_TAIL.sub("", cand).strip(" ,.;:")
        if not cand:
            return []

    # Split "Last, F., Other, G." vs "Kim Y, Je Y" vs "Smith & Jones".
    tokens: list[str] = []
    # Normalize " & " / " and " into commas when not part of a single phrase.
    norm_cand = re.sub(r"\s*(?:&|\band\b)\s*", ", ", cand)
    raw_parts = [p.strip() for p in re.split(r"\s*[,;、]\s*", norm_cand) if p.strip()]
    if not raw_parts:
        return []

    # Re-combine "Surname" + "D." / "J. A." pairs produced by APA "Kahneman, D.".
    merged: list[str] = []
    i = 0
    while i < len(raw_parts):
        cur = raw_parts[i]
        if i + 1 < len(raw_parts) and re.fullmatch(_INITIALS_PART, raw_parts[i + 1]):
            merged.append(f"{cur}, {raw_parts[i + 1]}")
            i += 2
        else:
            merged.append(cur)
            i += 1

    # Require all entries to look like person names to avoid capturing prose clauses or titles.
    for item in merged:
        m = _AUTHOR_WITH_INIT_RE.match(item)
        if m:
            surname = (m.group(1) or m.group(2) or "").strip()
        elif (has_et_al or allow_bare_surname) and (sm := _SINGLE_SURNAME_RE.match(item)):
            surname = sm.group(1).strip()
        else:
            return []
        if surname.lower() in _AUTHOR_STOP_WORDS:
            return []
        if surname not in tokens:
            tokens.append(surname)
    return tokens


def _extract_stated_authors(seg: str, year_m: re.Match | None) -> list[str]:
    if year_m is None:
        return []
    prefix = seg[: year_m.start()].strip()
    if not prefix:
        return []
    tail = _CLAUSE_BREAK_FOR_AUTHOR.split(prefix)[-1].strip()
    if not tail:
        return []
    after_year = seg[year_m.end() :].lstrip()
    allow_bare = after_year.startswith(".") and len(tail.split()) <= 3
    return _parse_author_list(tail, allow_bare_surname=allow_bare)


class _Quote(NamedTuple):
    text: str
    start: int
    end: int


@dataclass
class _Block:
    text: str
    line_breaks: list[int]
    start_line: int
    end_line: int
    in_ref_section: bool
    is_list_item: bool
    is_table: bool
    label: str | None
    _linked: set[tuple[int, int]] = field(default_factory=set)

    def line_at(self, pos: int) -> int:
        # Blocks join consecutive lines. Each inserted space belongs to the following line.
        return self.start_line + bisect_right(self.line_breaks, pos)

    def link_quotes(
        self, ref: Reference, quotes: list[_Quote], offset: int = 0, marker_line: int | None = None
    ) -> None:
        """A numbered and an author-year marker can identify the very same occurrence."""
        for text, start, end in quotes:
            pos = offset + start
            key = (id(ref), pos)
            if key in self._linked:
                continue
            self._linked.add(key)
            if text not in ref.quote_spans:
                ref.quotes.append(text)
            span = QuoteSpan(self.line_at(pos), self.line_at(offset + end - 1), marker_line)
            ref.quote_spans.setdefault(text, []).append(span)


def _body_lines(text: str) -> list[str]:
    """Blank a closed YAML header without shifting citation or diff line numbers."""
    lines = text.splitlines()
    if not lines or lines[0].lstrip("\ufeff").rstrip() != "---":
        return lines
    has_field = False
    for i in range(1, len(lines)):
        line = lines[i].rstrip()
        if line in ("---", "..."):
            if has_field:
                lines[: i + 1] = [""] * (i + 1)
            break
        if re.match(r"^[\w.-]+:(?:\s|$)", line):
            has_field = True
        elif line and not line.startswith((" ", "\t", "#", "- ")):
            break  # A Markdown horizontal rule followed by ordinary prose.
    return lines


def _build_blocks(lines: list[str]) -> list[_Block]:
    blocks: list[_Block] = []
    cur_parts: list[str] = []
    cur_start = 0
    cur_in_ref = False
    cur_is_list = False
    cur_label: str | None = None
    in_ref = False
    fenced = False

    def flush() -> None:
        nonlocal cur_parts, cur_is_list, cur_label
        if not cur_parts:
            return
        line_breaks = []
        length = 0
        for i in range(len(cur_parts) - 1):
            length += len(cur_parts[i])
            line_breaks.append(length)
            length += 1  # Space inserted by join.
        blocks.append(
            _Block(
                text=" ".join(cur_parts),
                line_breaks=line_breaks,
                start_line=cur_start,
                end_line=cur_start + len(cur_parts) - 1,
                in_ref_section=cur_in_ref,
                is_list_item=cur_is_list,
                is_table=False,
                label=cur_label,
            )
        )
        cur_parts = []
        cur_is_list = False
        cur_label = None

    for lineno, raw_line in enumerate(lines, start=1):
        if FENCE_RE.match(raw_line):
            flush()
            fenced = not fenced
            continue
        if fenced:
            continue
        if not raw_line.strip():
            flush()
            continue
        if REF_HEADING.match(raw_line):
            flush()
            in_ref = True
            continue
        if HEADING.match(raw_line):
            flush()
            in_ref = False
            continue
        masked = INLINE_CODE_RE.sub(lambda m: " " * len(m.group(0)), raw_line)
        if masked.lstrip().startswith("|"):
            flush()
            blocks.append(
                _Block(
                    text=masked,
                    line_breaks=[],
                    start_line=lineno,
                    end_line=lineno,
                    in_ref_section=in_ref,
                    is_list_item=False,
                    is_table=True,
                    label=None,
                )
            )
            continue
        if LIST_MARK.match(raw_line):
            flush()
            def_m = DEF_RE.match(raw_line)
            cur_in_ref = in_ref
            cur_is_list = True
            cur_label = (def_m.group(1) or def_m.group(2)) if def_m else None
            cur_start = lineno
            cur_parts = [masked.strip()]
            continue
        if cur_parts:
            if (cur_is_list and raw_line[:1].isspace()) or (not cur_is_list and not in_ref):
                cur_parts.append(masked.strip())
                continue
            flush()
        cur_in_ref = in_ref
        cur_is_list = False
        cur_label = None
        cur_start = lineno
        cur_parts = [masked.strip()]

    flush()
    return blocks


def _clean_id(raw: str) -> str:
    while True:
        trimmed = raw.rstrip(_TRAILING + "*")
        for close_ch, open_ch in _PAIRS:
            while trimmed.endswith(close_ch) and trimmed.count(close_ch) > trimmed.count(open_ch):
                trimmed = trimmed[:-1].rstrip(_TRAILING + "*")
        if trimmed == raw:
            return raw
        raw = trimmed


def _clean_arxiv(raw: str) -> str:
    return re.sub(r"v\d+$", "", raw.strip().lower())


class _SpanCursor:
    """Test successive markers in source order, keeping overlapping patterns independent.

    Matches that end at or before ``end`` are discarded, so ``end`` must never decrease between calls.
    """

    def __init__(self, text: str, patterns: Sequence[re.Pattern[str]]):
        self._streams = [rx.finditer(text) for rx in patterns]
        self._current = [next(stream, None) for stream in self._streams]

    def contains(self, start: int, end: int) -> bool:
        for i, match in enumerate(self._current):
            while match is not None and match.end() <= end:
                match = self._current[i] = next(self._streams[i], None)
            if match is not None and match.start() < start:
                return True
        return False


def _link_spans(text: str) -> _SpanCursor:
    return _SpanCursor(text, (URL_RE, XERJ_RE, CORPUS_RE))


class _Claimed:
    """Identifier spans found by earlier patterns, searchable without a scan per new match.

    One pattern's own matches never overlap each other, so a pattern is checked against a
    snapshot taken before it runs. PMID spans may overlap earlier hits, hence the merged cover.
    """

    def __init__(self, hits: list[tuple[int, int, str, str]]):
        self._starts = sorted(s for s, *_ in hits)
        self._cover_starts: list[int] = []
        self._cover_ends: list[int] = []
        for s, e, *_ in sorted(hits):
            if self._cover_ends and s <= self._cover_ends[-1]:
                self._cover_ends[-1] = max(self._cover_ends[-1], e)
            else:
                self._cover_starts.append(s)
                self._cover_ends.append(e)

    def covers(self, pos: int) -> bool:
        """Some earlier span satisfies ``s <= pos < e``."""
        i = bisect_right(self._cover_starts, pos) - 1
        return i >= 0 and pos < self._cover_ends[i]

    def overlaps(self, start: int, end: int) -> bool:
        """Some earlier span satisfies ``s <= start < e`` or ``start <= s < end``."""
        if self.covers(start):
            return True
        i = bisect_left(self._starts, start)
        return i < len(self._starts) and self._starts[i] < end


def _is_quotation(m: re.Match[str]) -> bool:
    # Pair straight quotes before filtering, so "ok" and "76%" never yield " and ".
    return m[0][0] != '"' or len(m[1]) >= 4 or is_number(m[1])


def _quotes_before(line: str, start: int, end: int) -> list[_Quote]:
    """Quotes in the sentence that closes at ``end``, not earlier than ``start``."""
    spans = sorted(
        (m.start(), m.end(), re.sub(r"\s+", " ", m.group(1)).strip())
        for rx in QUOTE_RES
        for m in rx.finditer(line, start, end)
        if _is_quotation(m)
    )
    for m in SENTENCE_END.finditer(line, start, end):
        inside = any(s <= m.start() < e for s, e, _ in spans)
        tail = line[m.end() : end]
        if not inside and any(ch.isalnum() for ch in tail) and not _LINK_LABEL_ONLY.fullmatch(tail):
            start = m.end()  # a sentence ended before the citation; its quotes belong to something else
    # In '"first"[1], then "second" PMID: ...' the earlier quote already has its own source.
    for (_, prev_end, _), (next_start, _, _) in pairwise(spans):
        between = line[prev_end:next_start]
        if _has_own_marker(between) or any(
            rx.search(between) for rx in (DOI_RE, PMID_RE, ARXIV_RE, URL_RE, XERJ_RE, CORPUS_RE)
        ):
            start = max(start, next_start)
    return [_Quote(q, s, e) for s, e, q in spans if s >= start]


def _has_own_marker(after: str) -> bool:
    rest = after.lstrip()
    if MARK_RE.match(rest):
        return True
    if pm := _PAREN_GROUP.match(rest):
        return any(_PAREN_CITE.match(part) for part in re.split(r"\s*[;；]\s*", pm.group(1)))
    return False


def _quotes_in_clause(clause: str) -> list[_Quote]:
    spans = sorted(
        (m.start(), m.end(), re.sub(r"\s+", " ", m.group(1)).strip())
        for rx in QUOTE_RES
        for m in rx.finditer(clause)
        if _is_quotation(m)
    )
    return [_Quote(q, start, end) for start, end, q in spans if not _has_own_marker(clause[end:])]


def _first_clause(tail: str, has_next_hit: bool) -> str:
    spans = [(m.start(), m.end()) for rx in QUOTE_RES for m in rx.finditer(tail)]
    for m in CLAUSE_STOP.finditer(tail):
        if not any(s <= m.start() < e for s, e in spans):
            return tail[: m.start()]
    return "" if has_next_hit else tail


def _describe(segment: str) -> tuple[int | None, str | None, list[_Quote], str, list[str]]:
    noise = LEADING_NOISE.match(segment)
    start = noise.end() if noise else 0
    seg = segment[start:].rstrip(" <[(")
    year_m = YEAR_RE.search(seg)
    title_m = TITLE_RE.search(seg)
    title = title_m.group(1).strip().rstrip(".") if title_m else None
    if title and JOURNAL_ONLY.match(title):
        title = None
    elif title and (m := TITLE_THEN_JOURNAL.match(title)):
        title = m.group(1)
    quotes = _quotes_before(segment, start, start + len(seg))
    if title and any(q.text in title for q in quotes):
        title = None
    authors = _extract_stated_authors(seg, year_m)
    return (int(year_m.group(1)) if year_m else None), title or None, quotes, seg.strip(), authors


def extract_references(text: str) -> list[Reference]:
    lines = _body_lines(text)
    blocks = _build_blocks(lines)
    refs: list[Reference] = []
    block_first_ref: dict[int, Reference] = {}
    blocks_with_ids: set[int] = set()

    for b_idx, blk in enumerate(blocks):
        line = blk.text
        hits: list[tuple[int, int, str, str]] = []
        for m in XERJ_RE.finditer(line):
            hits.append((m.start(), m.end(), "xerj", _clean_id(m.group(0))))
        claimed = _Claimed(hits)
        for m in CORPUS_RE.finditer(line):
            if not claimed.overlaps(m.start(), m.end()):
                hits.append((m.start(), m.end(), "corpus", _clean_id(m.group(0))))
        links = None
        claimed = _Claimed(hits)
        for m in DOI_RE.finditer(line):
            if claimed.overlaps(m.start(), m.end()):
                continue
            doi = _clean_id(m.group(1))
            if m.start() == m.start(1):
                links = links or _link_spans(line)
                if links.contains(m.start(), m.start()):
                    doi = PAGE_SUFFIX.sub("", doi)
            hits.append((m.start(), m.end(), "doi", doi.lower()))
        claimed = _Claimed(hits)
        for m in PMID_RE.finditer(line):
            if not claimed.covers(m.start()):
                hits.append((m.start(), m.end(), "pmid", m.group(1) or m.group(2)))
        claimed = _Claimed(hits)
        for m in ARXIV_RE.finditer(line):
            if not claimed.overlaps(m.start(), m.end()):
                hits.append((m.start(), m.end(), "arxiv", _clean_arxiv(m.group(1))))
        claimed = _Claimed(hits)
        for m in URL_RE.finditer(line):
            if not claimed.overlaps(m.start(), m.end()):
                hits.append((m.start(), m.end(), "url", _clean_id(m.group(0))))
        if not hits:
            continue
        blocks_with_ids.add(b_idx)
        hits.sort()
        prev_end = 0
        for idx, (start, end, kind, ident) in enumerate(hits):
            year, title, quotes, ctx, authors = _describe(line[prev_end:start])
            quote_offset = prev_end
            quotes = [q for q in quotes if not _has_own_marker(line[quote_offset + q.end:start])]
            next_start = hits[idx + 1][0] if idx + 1 < len(hits) else len(line)
            right = _first_clause(line[end:next_start], has_next_hit=(idx + 1 < len(hits)))
            consumed_right = 0
            if right:
                if year is None and (ry := (RIGHT_YEAR_RE.search(right) or YEAR_RE.search(right))):
                    year = int(ry.group(1))
                    consumed_right = len(right)
                if not quotes and (rq := _quotes_in_clause(right)):
                    quotes = rq
                    quote_offset = end
                    consumed_right = len(right)
            lineno = blk.line_at(start)
            ref = Reference(kind, ident, lineno, year, title, context=ctx, authors=authors)
            blk.link_quotes(ref, quotes, quote_offset)
            refs.append(ref)
            block_first_ref.setdefault(b_idx, ref)
            prev_end = end + consumed_right

    for b_idx, blk in enumerate(blocks):
        if b_idx in blocks_with_ids or blk.is_table:
            continue
        labelled = blk.label is not None and bool(_BRACKET_DEF_RE.match(blk.text))
        if not (blk.in_ref_section or labelled):
            continue
        mark = LIST_MARK.match(blk.text)
        offset = mark.end() if mark else 0
        raw = blk.text[offset:]
        entry = raw.replace("*", "")
        offset_in_entry = len(entry) - len(entry.lstrip())
        entry = entry.strip()
        year_m = ANY_YEAR.search(entry)
        if len(entry) < 20 or not year_m:
            continue
        stated_year, title, quotes, ctx, authors = _describe(entry)
        if not title:
            title, quotes = _text_title(entry, quotes)
        if not authors:
            parts = re.split(r"\.\s+", entry)
            if len(parts) >= 3 and AUTHORS_END.search(parts[0].strip()):
                authors = _parse_author_list(parts[0].strip())
        year = stated_year or int(year_m.group(1))
        ref = Reference(
            "text",
            ctx,
            blk.start_line,
            year,
            title,
            context=ctx,
            book=_looks_like_book(entry, title),
            authors=authors,
        )
        if quotes and "*" in raw:
            # _describe saw a stripped entry with Markdown emphasis removed.
            positions = [i for i, char in enumerate(raw) if char != "*"]
            quotes = [
                _Quote(q.text, positions[q.start + offset_in_entry], positions[q.end - 1 + offset_in_entry] + 1)
                for q in quotes
            ]
        else:
            offset += offset_in_entry
        blk.link_quotes(ref, quotes, offset)
        refs.append(ref)
        block_first_ref.setdefault(b_idx, ref)

    _attach_numbered_citations(blocks, block_first_ref, refs, _has_ref_heading(lines))
    refs.sort(key=lambda r: r.line)
    _attach_author_year_quotes(blocks, blocks_with_ids, refs)
    for ref in refs:
        for spans in ref.quote_spans.values():
            spans.sort(key=lambda span: span.line)
    return refs


def _looks_like_book(entry: str, title: str | None) -> bool:
    """GB/T "[M]", or nothing but a publisher after the title: "Thinking, fast and slow. Farrar, Straus and Giroux." """
    if re.search(r"\[M\]", entry):
        return True
    if not title or title not in entry:
        return False
    rest = ANY_YEAR.sub("", entry[entry.index(title) + len(title) :])
    return not re.search(r"\d", rest)


def _text_title(entry: str, quotes: list[_Quote]) -> tuple[str | None, list[_Quote]]:
    if m := GBT_TITLE.search(entry):
        return m.group(1).strip(), quotes
    if m := MLA_TITLE.search(entry):
        title = m.group(1).strip()
        return title, [q for q in quotes if q.text.rstrip(".,") != title]
    if m := HARVARD_TITLE.search(entry):
        return m.group(1).strip(), quotes
    parts = re.split(r"\.\s+", entry)
    if len(parts) >= 3 and AUTHORS_END.search(parts[0].strip()):
        return parts[1].strip(), quotes
    return None, quotes


def _labels(raw: str) -> list[str]:
    """``1-3`` -> 1, 2, 3; ``1, 4`` -> 1, 4; ``^note`` -> ^note."""
    if raw.startswith("^"):
        return [raw]
    out: list[str] = []
    for part in re.split(r"\s*,\s*", raw):
        m = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", part)
        if m and 0 < int(m[2]) - int(m[1]) < 50:
            out += [str(i) for i in range(int(m[1]), int(m[2]) + 1)]
        else:
            out.append(part.strip())
    return out


def _has_ref_heading(lines: list[str]) -> bool:
    fenced = False
    for raw_line in lines:
        if FENCE_RE.match(raw_line):
            fenced = not fenced
            continue
        if not fenced and REF_HEADING.match(raw_line):
            return True
    return False


def _looks_like_interval(
    text: str, start: int, end: int, raw: str, defined_labels: dict[str, int]
) -> bool:
    """True when ``[a-b]`` or ``[a, b]`` reads like a numeric range/IQR rather than citations."""
    if raw.startswith("^"):
        return False
    for part in re.split(r"\s*,\s*", raw):
        rm = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", part.strip())
        if rm and (int(rm[2]) <= int(rm[1]) or int(rm[2]) - int(rm[1]) >= 50):
            return True
    labels = _labels(raw)
    if labels and labels[0] == "0" and "0" not in defined_labels:
        return True
    if re.search(r"[-–,]", raw):
        prefix = text[max(0, start - 30) : start]
        suffix = text[end : end + 15]
        if re.search(
            r"\b(?:iqr|ci|median|mean|sd|se|range|interval|scale|aged?|between)\b[^.;!?()]{0,15}$",
            prefix,
            re.IGNORECASE,
        ):
            return True
        if re.match(r"\s*(?:%|years?|months?|weeks?|days?|mg|kg|ml|mm|cm|scale|range)\b", suffix, re.IGNORECASE):
            return True
        # A trailing number like "in 2020 [1, 2]" may still be a citation when its labels are defined.
        if not any(lbl in defined_labels for lbl in labels) and re.search(r"\d(?:[.,·]\d+)?%?\s*$", prefix):
            return True
    return False


def _attach_numbered_citations(
    blocks: list[_Block],
    block_first_ref: dict[int, Reference],
    refs: list[Reference],
    saw_ref_heading: bool,
) -> None:
    explicit_defs = [
        b_idx
        for b_idx, blk in enumerate(blocks)
        if blk.label is not None and (blk.in_ref_section or _BRACKET_DEF_RE.match(blk.text))
    ]
    selected_defs = (
        explicit_defs
        if explicit_defs or saw_ref_heading
        else [
            b_idx
            for b_idx, blk in enumerate(blocks)
            if blk.label is not None and b_idx in block_first_ref and not MARK_RE.search(blk.text)
        ]
    )

    by_label: dict[str, Reference] = {}
    defined_labels: dict[str, int] = {}
    def_blocks: set[int] = set()
    for b_idx in selected_defs:
        lbl = blocks[b_idx].label
        assert lbl is not None
        defined_labels.setdefault(lbl, b_idx)
        def_blocks.add(b_idx)
        ref = block_first_ref.get(b_idx)
        if ref and lbl not in by_label:
            by_label[lbl] = ref
            ref.label = lbl

    used_lines_by_label: dict[str, set[int]] = {}
    link_used_labels: set[str] = set()
    dangling: dict[str, Reference] = {}
    saw_numeric_body_marker = False
    has_numeric_defs = any(not k.startswith("^") for k in defined_labels)

    for b_idx, blk in enumerate(blocks):
        if b_idx in def_blocks or blk.in_ref_section or "[" not in blk.text:
            continue
        links = _link_spans(blk.text) if "://" in blk.text else None
        quote_spans = _SpanCursor(blk.text, QUOTE_RES)
        prev = 0
        prev_mark_end = -1
        quotes: list[_Quote] = []
        for m in MARK_RE.finditer(blk.text):
            if links and links.contains(m.start(), m.start()):
                continue
            # Treat "[text][1]" as a Markdown reference link, unlike adjacent "[1][2]".
            if m.start() > 0 and blk.text[m.start() - 1] == "]" and m.start() != prev_mark_end:
                ref_labels = _labels(m.group(1))
                link_used_labels.update(ref_labels)
                link_open = blk.text.rfind("[", prev, m.start())
                link_quotes = _quotes_before(blk.text, prev, link_open if link_open != -1 else m.start())
                for lbl in ref_labels:
                    ref = by_label.get(lbl)
                    if ref and ref.kind in ("xerj", "corpus") and link_quotes:
                        blk.link_quotes(ref, link_quotes, marker_line=blk.line_at(m.start()))
                prev = m.end()
                continue
            raw = m.group(1)
            labels = _labels(raw)
            lineno = blk.line_at(m.start())
            inside_quote = quote_spans.contains(m.start(), m.end())
            if m.start() != prev_mark_end:  # adjacent [1][2] share the preceding quotes
                quotes = [] if inside_quote else _quotes_before(blk.text, prev, m.start())
            prev_mark_end = m.end()
            if not inside_quote:
                prev = m.end()
            if _looks_like_interval(blk.text, m.start(), m.end(), raw, defined_labels):
                continue
            for lbl in labels:
                if not lbl.startswith("^") and not inside_quote:
                    saw_numeric_body_marker = True
                if lbl in defined_labels:
                    used_lines_by_label.setdefault(lbl, set()).add(lineno)
                    ref = by_label.get(lbl)
                    if ref and quotes:
                        blk.link_quotes(ref, quotes, marker_line=lineno)
                else:
                    if inside_quote and not lbl.startswith("^"):
                        continue
                    if lbl.startswith("^") or saw_ref_heading or has_numeric_defs:
                        if lbl not in dangling:
                            dangling[lbl] = Reference("marker", lbl, lineno, label=lbl)
                        marker = dangling[lbl]
                        if not marker.used_lines or marker.used_lines[-1] != lineno:
                            marker.used_lines.append(lineno)
                        blk.link_quotes(marker, quotes, marker_line=lineno)

    for lbl, def_b_idx in defined_labels.items():
        lines = sorted(used_lines_by_label.get(lbl, ()))
        is_cited = bool(lines) or (lbl in link_used_labels)
        should_check_uncited = lbl.startswith("^") or saw_numeric_body_marker
        is_uncited = should_check_uncited and not is_cited
        if ref := by_label.get(lbl):
            ref.used_lines = lines
            ref.uncited = is_uncited
        elif is_uncited:
            entry = LIST_MARK.sub("", blocks[def_b_idx].text, count=1).replace("*", "").strip()
            refs.append(
                Reference(
                    "text",
                    entry,
                    blocks[def_b_idx].start_line,
                    context=entry,
                    label=lbl,
                    uncited=True,
                )
            )

    refs.extend(dangling.values())


def _extract_first_surname(context: str) -> str | None:
    cleaned = LIST_MARK.sub("", context, count=1).replace("*", "").strip()
    cleaned = LEADING_NOISE.sub("", cleaned).strip()
    m = _FIRST_SURNAME.match(cleaned)
    return m.group(1).lower() if m else None


def _attach_author_year_quotes(
    blocks: list[_Block], blocks_with_ids: set[int], refs: list[Reference]
) -> None:
    by_key: dict[tuple[str, int], Reference | None] = {}
    for ref in refs:
        if ref.year is None:
            continue
        surname = _extract_first_surname(ref.context)
        if not surname:
            continue
        key = (surname, ref.year)
        if key not in by_key:
            by_key[key] = ref
        elif by_key[key] is not ref:
            by_key[key] = None  # ambiguous author-year pair: never guess
    if not any(v is not None for v in by_key.values()):
        return

    for b_idx, blk in enumerate(blocks):
        if blk.in_ref_section or blk.label is not None or b_idx in blocks_with_ids:
            continue
        line = blk.text
        prev = 0
        for pm in _PAREN_GROUP.finditer(line):
            saw_cite = False
            matched_refs: list[Reference] = []
            for part in re.split(r"\s*[;；]\s*", pm.group(1)):
                cm = _PAREN_CITE.match(part)
                if cm:
                    saw_cite = True
                    target = by_key.get((cm.group(1).lower(), int(cm.group(2))))
                    if target is not None:
                        matched_refs.append(target)
            if saw_cite:
                quotes = _quotes_before(line, prev, pm.start())
                prev = pm.end()
                for target in matched_refs:
                    blk.link_quotes(target, quotes, marker_line=blk.line_at(pm.start()))

        for nm in _NARRATIVE_CITE.finditer(line):
            target = by_key.get((nm.group(1).lower(), int(nm.group(2))))
            if target is None:
                continue
            clause = _first_clause(line[nm.end() :], has_next_hit=False)
            blk.link_quotes(target, _quotes_in_clause(clause), nm.end(), blk.line_at(nm.start()))
