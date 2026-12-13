"""Shared text normalisation for both registry and web-page checks."""

from __future__ import annotations

import re
import sys
import threading
import unicodedata
from concurrent.futures import Future
from difflib import SequenceMatcher
from itertools import islice

CJK = re.compile(r"[\u3400-\u9fff]")
ELLIPSIS = re.compile(r"\s*(?:…+|\.\.\.+)\s*")


def _typography(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("·", ".").replace("×", "x")
    s = re.sub(r"[‐-―−]", "-", s)
    return re.sub(r"\s+", " ", s).strip()


def norm(s: str) -> str:
    return _typography(s).lower()


def words(s: str) -> str:
    return re.sub(r"[^\w]+", " ", norm(s)).strip()


# Retain mathematical signs and delimit whole numbers so a quote starting
# with "5 mg" cannot match the end of "15 mg" or "3.5 mg".
# Only unspaced commas or consistent groups of three digits are thousands
# separators. "19, 114", "0,125" and "19 2024" must stay separate.
_NUMBER = re.compile(
    r"(?:[<>≤≥≠≪≫≈≃≅≲≳~∼] *)?(?:± *|(?<![\w%‰])(?<![\d%‰] )[-+] *)?"
    r"(?:(?:[1-9]\d{0,2}(?:(?:,\d{3})+|(?: \d{3})+)(?!\d)|\d+)(?:\.\d+)?|\.\d+)"
    r"(?: *[%‰])?(?:[+-](?!\w| *[-+]? *\.?\d))?"
)
_QUOTE_TOKEN = re.compile(
    rf"({_NUMBER.pattern})|[^\W\d_]+|/|(?<=\d) *: *(?=\d)|(?<=[\d%‰]) *- *(?=[-+±]? *\.?\d)"
)
_PREFIXED_UNIT = re.compile(r"[mM](?:g|m|[lL]|s|mol|A|W|Hz|Pa|J|V)")
# Tokenization separates the apostrophe in "wasn't" into "wasn t".
_NEGATION = (
    r"\b(?:no|not|non|never|neither|nor|without|cannot|"
    r"(?:is|are|was|were|do|does|did|has|have|had|ca|could|wo|would|should|must|need|might)n t)\b"
)
_IN_GAP = re.compile(_NEGATION)
# Normalization leaves a space before a word, but a number starts with "|".
_BEFORE_QUOTE = re.compile(_NEGATION + r" ?$")
_NEGATION_WINDOW = len("shouldn t ")


_LOOKAROUND = 16


def is_number(s: str) -> bool:
    value = _typography(s)
    return bool(_NUMBER.fullmatch(value) or re.fullmatch(r"\d+ *: *\d+", value))


def _word_letter(ch: str) -> bool:
    # Latin, Greek and Cyrillic use word spacing. A Chinese quote can start
    # or finish inside an unspaced sentence.
    return ch <= "\u052f" and ch.isalpha()


def _splits_word(text: str, pos: int) -> bool:
    return 0 < pos < len(text) and _word_letter(text[pos - 1]) and _word_letter(text[pos])


def _splits_number(text: str, pos: int, before: str = "", after: str = "") -> bool:
    """Test both sides of a cut, including the edges of a pinned source span."""
    left = text[max(0, pos - _LOOKAROUND) : pos]
    right = text[pos : pos + _LOOKAROUND]
    if len(left) < _LOOKAROUND:
        left = (before + left)[-_LOOKAROUND:]
    if len(right) < _LOOKAROUND:
        right = (right + after)[:_LOOKAROUND]
    if not left or not right or left[-1].isalpha() or right[0].isalpha():
        return False
    if left[-1].isdecimal() and right[0].isdecimal():
        return True
    # Keep boundary whitespace when normalizing each side independently.
    a = _typography(left + "|")[:-1]
    b = _typography("|" + right)[1:]
    return any(m.start() < len(a) < m.end() for m in _NUMBER.finditer(a + b))


def literal_excerpt(
    needle: str, text: str, before: str = "", after: str = "", *, whole_words: bool = False
) -> str | None:
    """Outside context may veto a partial number but cannot supply a match."""
    if not needle:
        return None
    start = text.find(needle)
    while start >= 0:
        end = start + len(needle)
        split = whole_words and (_splits_word(text, start) or _splits_word(text, end))
        if (
            not split
            and not _splits_number(text, start, before, after)
            and not _splits_number(text, end, before, after)
        ):
            return short_excerpt(text[start:end])
        start = text.find(needle, start + 1)
    return None


def letters(s: str) -> str:
    """Normalize typography while keeping word boundaries, ratios and numeric tokens."""
    text = _typography(s).replace("<=", "≤").replace(">=", "≥").replace("!=", "≠")
    parts = []
    number_end = -1
    for m in _QUOTE_TOKEN.finditer(text):
        if m[1]:
            parts.append("|" + m[1].replace(" ", "").replace(",", "") + "|")
            number_end = m.end()
        else:
            token = m[0].strip()
            if parts and _word_letter(parts[-1][-1]) and _word_letter(token[0]):
                parts.append(" ")
            if number_end >= 0 and m.start() <= number_end + 1 and _PREFIXED_UNIT.fullmatch(token):
                # Preserve milli vs mega without making surrounding prose case sensitive.
                parts.append(token[0] + token[1:].lower())
            else:
                parts.append(token.lower())
    return "".join(parts).strip("/")


class SourceTextCache:
    """Reuse only normalized source strings within a single document batch."""

    def __init__(self, max_bytes: int = 8 * 1024 * 1024):
        self._remaining = max_bytes
        self._ready: dict[str, str] = {}
        self._pending: dict[str, Future[str]] = {}
        self._lock = threading.Lock()

    def normalize(self, source: str) -> str:
        if len(source) < 512:
            return letters(source)
        # Account for the original key as well as its normalized value. Never
        # truncate evidence to meet the budget. Uncached text uses the same matcher.
        size = sys.getsizeof(source, len(source) * 4)
        with self._lock:
            if source in self._ready:
                return self._ready[source]
            pending = self._pending.get(source)
            owner = pending is None and size <= self._remaining
            if owner:
                pending = self._pending[source] = Future()
        if pending is None:
            return letters(source)
        if not owner:
            return pending.result()
        try:
            value = letters(source)
            size += sys.getsizeof(value, len(value) * 4)
            with self._lock:
                if size <= self._remaining:
                    self._ready[source] = value
                    self._remaining -= size
        except BaseException as exc:
            pending.set_exception(exc)
            raise
        else:
            pending.set_result(value)
            return value
        finally:
            with self._lock:
                del self._pending[source]


def quote_found(quote: str, haystack: str | None, *, cache: SourceTextCache | None = None) -> bool | None:
    """True/False when we could look, None when there was nothing to look in.

    A quote with Chinese in it cannot be found word for word in a text with no Chinese: it is a
    translation or paraphrase, so the answer is None, not False.
    """
    return match_quote(quote, haystack, cache=cache)[0]


def match_quote(
    quote: str, haystack: str | None, *, cache: SourceTextCache | None = None
) -> tuple[bool | None, str | None]:
    """Return a literal match and any context advisory for the same occurrence."""
    if not haystack or (CJK.search(quote) and not CJK.search(haystack)):
        return None, None
    hay = cache.normalize(haystack) if cache is not None else letters(haystack)
    # Omitted material may separate fragments, but cannot reverse or reuse them.
    cursor = 0
    advisory = None
    for part in map(letters, ELLIPSIS.split(quote)):
        if not part:
            continue
        start = hay.find(part, cursor)
        while start >= 0 and (_splits_word(hay, start) or _splits_word(hay, start + len(part))):
            start = hay.find(part, start + 1)
        if start < 0:
            return False, None
        if cursor:
            if _IN_GAP.search(hay, cursor, start):
                advisory = "negation_context"
        elif _BEFORE_QUOTE.search(hay, max(0, start - _NEGATION_WINDOW), start):
            advisory = "negation_context"
        cursor = start + len(part)
    return (True if cursor else None), advisory


def short_excerpt(raw: str, omitted: bool = False) -> str:
    """Bound evidence independently of the preview of a whole local document."""
    out = " ".join(raw.split())
    if len(out) <= 180 and not omitted:
        return out
    end = min(len(out), 179)
    while end and _splits_number(out, end):
        end -= 1
    return out[:end].rstrip() + "…"


def quote_excerpt(quote: str, haystack: str, *, cache: SourceTextCache | None = None) -> str | None:
    """Return only the source's matched text, never unquoted context or a paraphrase."""
    parts = ELLIPSIS.split(quote)
    first = next((p.strip() for p in parts if letters(p)), "")
    if not first or not haystack:
        return None
    if len(parts) > 1 and not quote_found(quote, haystack, cache=cache):
        return None
    if (exact := literal_excerpt(first, haystack, whole_words=True)) is not None:
        return short_excerpt(first, omitted=True) if len(parts) > 1 else exact
    # Recover offsets only for length-preserving normalization. A rejected
    # numeric suffix must not hide a later, correctly formatted occurrence.
    source = unicodedata.normalize("NFKC", haystack).lower().replace("×", "x")
    if len(source) != len(haystack):
        return None
    key = re.sub(r"[\W_]+", "", letters(first)).lower()
    if not key:
        return None
    chars = (i for i, ch in enumerate(source) if ch.isalnum())
    prev = 0
    for hit in re.finditer(re.escape(key), re.sub(r"[\W_]+", "", source)):
        positions = islice(chars, hit.start() - prev, hit.end() - prev)
        start = next(positions, -1)
        end = max(positions, default=start) + 1
        prev = hit.end()
        if start < 0 or _splits_word(haystack, start) or _splits_word(haystack, end):
            continue
        if _splits_number(haystack, start) or _splits_number(haystack, end):
            continue
        raw = haystack[start:end]
        if letters(raw) == letters(first):
            return short_excerpt(raw, omitted=len(parts) > 1)
    return None


def compare_titles(stated: str | None, actual: str | None) -> str:
    if not stated:
        return "not_stated"
    if not actual:
        return "unknown"
    if CJK.search(stated) and not CJK.search(actual):
        return "not_comparable"
    a, b = words(stated), words(actual)
    ratio = title_ratio(stated, actual)
    if ratio >= 0.9 or (len(a) > 20 and (a in b or b in a)):
        return "match"
    if ratio >= 0.6:
        return "partial"
    return "mismatch"


def title_ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, words(a), words(b)).ratio()


_NAME_PARTICLES = frozenset(
    {
        "de",
        "del",
        "della",
        "der",
        "des",
        "di",
        "du",
        "la",
        "le",
        "st",
        "van",
        "von",
        "zu",
        "ter",
        "ten",
        "al",
        "el",
        "ben",
        "ibn",
        "mc",
        "mac",
        "o",
    }
)
_NAME_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "phd", "md"})
_COLLECTIVE_STOP = frozenset({"the", "of", "and", "for", "in", "on", "to", "a", "an", "group", "study", "team"})


def fold_author(name: str) -> str:
    """Fold accents and punctuation for conservative surname comparison."""
    decomposed = unicodedata.normalize("NFKD", name)
    no_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    folded = no_marks.lower().replace("ß", "ss").replace("ø", "o").replace("æ", "ae").replace("œ", "oe")
    folded = re.sub(r"['’`]", "", folded)
    folded = re.sub(r"[^\w\s-]", " ", folded)
    return re.sub(r"\s+", " ", folded).strip()


def author_surname_tokens(raw: str) -> set[str]:
    """Extract candidate normalized surname tokens from an author string.

    Handles ``Last, First``, ``First Last``, ``Van Zandvoort``, hyphenated names
    like ``McMillan-Major``, and collective author names without assuming a single format.
    """
    if not raw or not raw.strip():
        return set()
    # BibTeX / APA "Last, First" puts the surname before the first comma.
    if "," in raw:
        head = raw.split(",", 1)[0].strip()
        base = fold_author(head)
    else:
        base = fold_author(raw)
    if not base:
        return set()
    parts = [p for p in base.split() if p not in _NAME_SUFFIXES]
    if not parts:
        return set()
    tokens: set[str] = set()
    if len(parts) == 1:
        tokens.add(parts[0])
    elif "," in raw:
        # Whole pre-comma surname (e.g. "van zandvoort") plus its final segment ("zandvoort").
        tokens.add(" ".join(parts))
        tokens.add(parts[-1])
        if len(parts) >= 2 and parts[-2] in _NAME_PARTICLES:
            tokens.add(f"{parts[-2]} {parts[-1]}")
    else:
        # "First Middle Last" or "Van Zandvoort" or collective name ("The Editors of The Lancet").
        if len(parts) >= 4 or any(p in _COLLECTIVE_STOP for p in parts):
            for p in parts:
                if len(p) >= 3 and p not in _COLLECTIVE_STOP:
                    tokens.add(p)
        tokens.add(parts[-1])
        # Also handle "Surname Initials" if caller passed unstripped initials (e.g. "Kim Y").
        if len(parts) == 2 and len(parts[1]) <= 3 and len(parts[0]) >= 2:
            tokens.add(parts[0])
        if len(parts) >= 2 and parts[-2] in _NAME_PARTICLES:
            tokens.add(f"{parts[-2]} {parts[-1]}")
        if len(parts) == 2 and parts[0] in _NAME_PARTICLES:
            tokens.add(" ".join(parts))
    # Split hyphenated surnames so either half or the joined form matches.
    extra: set[str] = set()
    for tok in tokens:
        if "-" in tok:
            extra.add(tok.replace("-", ""))
            extra.add(tok.replace("-", " "))
            for piece in tok.split("-"):
                if len(piece) >= 2:
                    extra.add(piece)
    tokens.update(extra)
    return {t for t in tokens if len(t) >= 2}


def compare_authors(stated: list[str], actual: list[str]) -> str:
    """Compare stated author names with registry authors.

    Conservative by design (false alarms are worse than misses): returns ``match`` if any
    stated author surname agrees with any registry author surname, ``not_comparable`` across
    CJK/non-CJK scripts, and ``unknown`` when the registry carries no authors.
    """
    stated_clean = [a.strip() for a in stated if a and a.strip()]
    if not stated_clean:
        return "not_stated"
    actual_clean = [a.strip() for a in actual if a and a.strip()]
    if not actual_clean:
        return "unknown"
    stated_has_cjk = all(bool(CJK.search(a)) for a in stated_clean)
    actual_has_cjk = any(bool(CJK.search(a)) for a in actual_clean)
    if stated_has_cjk and not actual_has_cjk:
        return "not_comparable"

    stated_tokens: set[str] = set()
    for a in stated_clean:
        stated_tokens.update(author_surname_tokens(a))
    actual_tokens: set[str] = set()
    for a in actual_clean:
        actual_tokens.update(author_surname_tokens(a))
    if not stated_tokens or not actual_tokens:
        return "unknown"
    if stated_tokens & actual_tokens:
        return "match"
    # Tolerate minor transliteration / spelling differences only on longer surnames (>= 6 chars).
    long_stated = [s for s in stated_tokens if len(s) >= 6 and " " not in s]
    long_actual = [a for a in actual_tokens if len(a) >= 6 and " " not in a]
    for s in long_stated:
        for a in long_actual:
            if SequenceMatcher(None, s, a).ratio() >= 0.85:
                return "match"
    return "mismatch"
