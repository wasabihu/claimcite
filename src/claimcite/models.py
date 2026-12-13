from __future__ import annotations

from dataclasses import dataclass
from dataclasses import field as dc_field


@dataclass(frozen=True)
class QuoteSpan:
    line: int
    end_line: int
    marker_line: int | None = None

    def touches(self, lines: set[int]) -> bool:
        return self.marker_line in lines or any(n in lines for n in range(self.line, self.end_line + 1))


@dataclass
class Reference:
    """One citation as written in the document."""

    kind: str  # "doi" | "pmid" | "arxiv" | "url" | "xerj" | "text" | "marker"
    id: str  # normalised DOI (lower case), PMID digits, bare arXiv ID, URL, or xerj:// URI
    line: int
    year: int | None = None
    title: str | None = None  # title as the author wrote it
    quotes: list[str] = dc_field(default_factory=list)  # text the author says comes from the source
    context: str = ""  # the citation text this was parsed from
    book: bool = False  # a written-out reference that looks like a book (no volume or pages)
    label: str | None = None  # label in a numbered/footnote list ("1", "^note") or BibTeX key
    used_lines: list[int] = dc_field(default_factory=list)  # body line numbers citing [label]
    uncited: bool = False  # True when a numbered/footnote/BibTeX entry is never cited in the text
    authors: list[str] = dc_field(default_factory=list)  # author names/surnames as stated in document
    quote_spans: dict[str, list[QuoteSpan]] = dc_field(default_factory=dict)

    @property
    def quote_lines(self) -> dict[str, list[int]]:
        return {text: [s.line for s in spans] for text, spans in self.quote_spans.items()}


@dataclass
class Record:
    """What a registry (PubMed, Crossref) says the identifier points to."""

    source: str
    title: str | None = None
    year: int | None = None
    years: list[int] = dc_field(default_factory=list)  # every known publication year (online, print, issue)
    doi: str | None = None
    pmid: str | None = None
    pmcid: str | None = None
    arxiv: str | None = None
    abstract: str | None = None
    pub_types: list[str] = dc_field(default_factory=list)
    humans: bool = False
    animals: bool = False
    retracted: bool = False
    retraction_doi: str | None = None
    authors: list[str] = dc_field(default_factory=list)


@dataclass(frozen=True)
class Evidence:
    key: str
    rank: int  # lower = stronger study design
    label_en: str
    label_zh: str


@dataclass
class WebResult:
    """What a web-page lookup found (issue #1)."""

    state: str  # "alive" | "dead" | "blocked" | "failed"
    status_code: int | None = None
    detail: str | None = None
    quotes: list[tuple[str, bool | None]] = dc_field(default_factory=list)
    excerpts: dict[str, str] = dc_field(default_factory=dict)
    advisories: dict[str, str] = dc_field(default_factory=dict)


@dataclass
class XerjResult:
    """What a local XERJ span-verification lookup found."""

    state: str  # verified | quote_mismatch | offset_out_of_range | doc_not_found | field_missing | invalid_uri | auth_error | xerj_unconfigured | network_error
    index: str | None = None
    doc_id: str | None = None
    field: str | None = None
    offset_mode: str | None = None  # "b" | "c"
    start: int | None = None
    end: int | None = None
    matched_excerpt: str | None = None
    detail: str | None = None
    quotes: list[tuple[str, bool | None]] = dc_field(default_factory=list)
    excerpts: dict[str, str] = dc_field(default_factory=dict)


@dataclass
class CorpusResult:
    """What an offline MANIFEST.tsv ``corpus://`` verification found."""

    state: str  # verified | quote_mismatch | sha256_mismatch | offset_out_of_range | doc_not_found | pack_not_found | manifest_invalid | invalid_uri | unsafe_path | corpus_unconfigured | io_error
    pack: str | None = None
    rel_path: str | None = None
    expected_sha256: str | None = None
    actual_sha256: str | None = None
    offset_mode: str | None = None  # "b" | "c" | "l" | None
    start: int | None = None
    end: int | None = None
    matched_excerpt: str | None = None
    detail: str | None = None
    quotes: list[tuple[str, bool | None]] = dc_field(default_factory=list)
    excerpts: dict[str, str] = dc_field(default_factory=dict)


@dataclass(frozen=True)
class QuoteCheck:
    """A comparison at one occurrence in the citing document."""

    line: int
    text: str
    found: bool | None
    source: str | None
    reason: str | None = None
    excerpt: str | None = None
    advisory: str | None = None  # A limitation of a successful match, independent of the verdict.


@dataclass
class Finding:
    ref: Reference
    status: str  # "ok" | "warning" | "error" | "unchecked"
    exists: bool | None = None
    retracted: bool = False
    record: Record | None = None
    title_match: str = "not_stated"  # match | partial | mismatch | not_stated | not_comparable | unknown
    year_match: bool | None = None
    author_match: str = "not_stated"  # match | mismatch | not_stated | not_comparable | unknown
    quotes: list[tuple[str, bool | None]] = dc_field(default_factory=list)
    fulltext_checked: bool = False
    evidence: Evidence | None = None
    error: str | None = None  # set when a registry could not be reached
    web: WebResult | None = None
    xerj: XerjResult | None = None
    corpus: CorpusResult | None = None
    plugin: str | None = None
    found_via: str | None = None  # "crossref" | "pubmed": a written-out reference found by title search
    note: str | None = None  # not_found | book | cjk | no_title | search_off (written-out references only)
    uncited: bool = False
    source_status: str | None = None  # before structural errors such as an uncited entry
    abstract_matches: dict[str, bool | None] = dc_field(default_factory=dict)
    quote_checks: list[QuoteCheck] = dc_field(default_factory=list)
