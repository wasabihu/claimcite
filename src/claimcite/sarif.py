"""Zero-dependency SARIF 2.1.0 exporter for GitHub Code Scanning and IDE diagnostics."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import __version__
from .models import Finding
from .report import diagnostic_message, diagnostics

SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
SARIF_VERSION = "2.1.0"

_RULE_DEFS: dict[str, tuple[str, str, str]] = {
    "CC001": ("IdentifierNotFound", "Cited identifier does not exist in its registry", "error"),
    "CC002": ("PaperRetracted", "Cited paper has been retracted", "error"),
    "CC003": ("TitleMismatch", "Stated title does not match the registered paper", "error"),
    "CC004": ("DanglingCitation", "In-text citation marker has no matching reference entry", "error"),
    "CC005": ("UncitedReference", "Reference entry is never cited in the document body", "error"),
    "CC006": ("XerjSpanError", "Local XERJ evidence span or quote verification failed", "error"),
    "CC007": ("CorpusIntegrityError", "Local corpus MANIFEST.tsv SHA-256 or span verification failed", "error"),
    "CC101": ("TitlePartialMatch", "Stated title only partially matches registry metadata", "warning"),
    "CC102": ("YearMismatch", "Stated publication year differs from registry metadata", "warning"),
    "CC103": ("AuthorMismatch", "Stated author does not match registry authors", "warning"),
    "CC104": ("QuoteNotFound", "Quoted text was not found in the source abstract or full text", "warning"),
    "CC105": ("UnlinkedReferenceNotFound", "Unlinked reference title was not found in Crossref or PubMed", "warning"),
    "CC106": ("WebLinkIssue", "Cited web page is unreachable or missing the quoted text", "warning"),
}

_CODE_TO_RULE: dict[str, str] = {
    "identifier_not_found": "CC001",
    "retracted": "CC002",
    "title_mismatch": "CC003",
    "dangling_citation": "CC004",
    "uncited_reference": "CC005",
    "xerj_quote_mismatch": "CC006",
    "xerj_offset_out_of_range": "CC006",
    "xerj_doc_not_found": "CC006",
    "xerj_field_missing": "CC006",
    "xerj_invalid_uri": "CC006",
    "corpus_quote_mismatch": "CC007",
    "corpus_sha256_mismatch": "CC007",
    "corpus_offset_out_of_range": "CC007",
    "corpus_doc_not_found": "CC007",
    "corpus_pack_not_found": "CC007",
    "corpus_manifest_invalid": "CC007",
    "corpus_invalid_uri": "CC007",
    "corpus_unsafe_path": "CC007",
    "title_partial": "CC101",
    "year_mismatch": "CC102",
    "author_mismatch": "CC103",
    "quote_not_found": "CC104",
    "quote_not_found_fulltext": "CC104",
    "unlinked_not_found": "CC105",
    "web_dead": "CC106",
    "web_quote_missing": "CC106",
}


def _primary_rule_id(codes: list[str], status: str) -> str:
    for code in codes:
        if code in _CODE_TO_RULE:
            return _CODE_TO_RULE[code]
    return "CC001" if status == "error" else "CC101"


def _artifact_uri(path_str: str, base_dir: Path | None) -> str:
    if path_str == "-":
        return "stdin"
    p = Path(path_str)
    if base_dir is not None:
        try:
            rel = p.resolve(strict=False).relative_to(base_dir.resolve(strict=False))
            return rel.as_posix()
        except ValueError:
            pass
    return p.as_posix().lstrip("./") or p.name


def to_sarif(
    results: dict[str, list[Finding]],
    *,
    lang: str = "en",
    base_dir: Path | None = None,
) -> str:
    """Format multi-document findings as a SARIF 2.1.0 JSON string.

    Only ``error`` and ``warning`` findings are emitted so Code Scanning stays noise-free.
    """
    sarif_results: list[dict[str, Any]] = []
    used_rules: set[str] = set()

    for path_str, findings in results.items():
        uri = _artifact_uri(path_str, base_dir)
        for f in findings:
            for line, level, codes, quote in diagnostics(f):
                if level not in ("error", "warning"):
                    continue
                rule_id = _primary_rule_id(codes, level)
                used_rules.add(rule_id)
                msg = diagnostic_message(f, quote, lang)
                sarif_results.append(
                    {
                        "ruleId": rule_id,
                        "level": level,
                        "message": {"text": msg},
                        "locations": [
                            {
                                "physicalLocation": {
                                    "artifactLocation": {"uri": uri},
                                    "region": {"startLine": max(1, line)},
                                }
                            }
                        ],
                        "properties": {
                            "citationKind": f.ref.kind,
                            "citationId": f.ref.id,
                            "codes": codes,
                            "referenceLine": f.ref.line,
                        },
                    }
                )

    rules = [
        {
            "id": rid,
            "name": name,
            "shortDescription": {"text": desc},
            "defaultConfiguration": {"level": level},
        }
        for rid, (name, desc, level) in _RULE_DEFS.items()
        if rid in used_rules or not sarif_results
    ]

    payload = {
        "$schema": SARIF_SCHEMA,
        "version": SARIF_VERSION,
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "claimcite",
                        "version": __version__,
                        "informationUri": "https://github.com/wasabihu/claimcite",
                        "rules": rules,
                    }
                },
                "results": sarif_results,
            }
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)
