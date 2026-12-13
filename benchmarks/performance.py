"""Time full-text checks with recorded XML, validating every reported occurrence."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
from pathlib import Path
from statistics import median
from time import perf_counter

from claimcite import __version__
from claimcite.check import check_documents
from claimcite.sources import Lookup, parse_jats_fulltext, parse_pubmed
from claimcite.text import quote_found
from claimcite.workspace import format_documents_report

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
ROUTES = {
    f"{EFETCH}?db=pubmed&id=38555664&retmode=xml": FIXTURES / "pubmed_oa_38555664.xml",
    f"{EFETCH}?db=pmc&id=11098530&retmode=xml": FIXTURES / "pmc_fulltext_PMC11098530.xml",
}


def passages() -> list[str]:
    article, fulltext = ROUTES.values()
    record = parse_pubmed(article.read_text(encoding="utf-8"))["38555664"]
    body = parse_jats_fulltext(fulltext.read_text(encoding="utf-8"))
    assert body
    words, quotes = body.split(), []
    for i in range(5, len(words) - 11, 32):
        q = " ".join(words[i : i + 10]).strip(".,")
        if any(c in q for c in '“”"[]「」….') or len(q) < 32 or q not in body or q in quotes:
            continue
        if not quote_found(q, record.abstract) and not quote_found(q, record.title):
            quotes.append(q)
        if len(quotes) == 50:
            return quotes
    raise ValueError("Expected 50 distinct full-text passages")


def document(quotes: list[str]) -> str:
    return "\n\n".join([f'Excerpt "{q}"[1].' for q in quotes] + ["## References\n[1] PMID: 38555664\n"])


def trial(docs: dict[str, str]) -> tuple[str, float]:
    calls = []

    def replay(url: str) -> str:
        calls.append(url)
        return ROUTES[url].read_text(encoding="utf-8")

    start = perf_counter()
    result = check_documents(docs, lookup=Lookup(replay), web=False, search=False)
    report = format_documents_report(result, fmt="json", several=True)
    elapsed = (perf_counter() - start) * 1000
    assert calls == list(ROUTES)
    return report, elapsed


def measure(quotes: list[str], mode: str, runs: int) -> dict:
    expected = [not (mode == "mixed" and i % 5 == 0) for i in range(len(quotes))]
    inputs = [q if ok else "deliberate mismatch " + q for q, ok in zip(quotes, expected)]
    if mode == "many-docs":
        docs = {f"d{i}.md": document([q]) for i, q in enumerate(inputs)}
    else:
        docs = {"one.md": document(inputs)}
    baseline, _ = trial(docs)
    payload = json.loads(baseline)
    checks = [q for doc in payload["files"] for f in doc["findings"] for q in f["quote_checks"]]
    assert len(checks) == len(inputs)
    assert payload["coverage"]["quotes"]["checked"] == len(inputs)
    assert payload["summary"]["warning"] == int(mode == "mixed")
    assert not payload["summary"]["error"] and not payload["summary"]["unchecked"]
    for i, q in enumerate(checks):
        assert q["text"] == inputs[i] and q["found"] is expected[i]
        assert q["line"] == (1 if mode == "many-docs" else 1 + 2 * i)
        if expected[i]:
            assert q["source"] == "fulltext" and q["excerpt"] == inputs[i]
        else:
            assert q["source"] == "abstract+fulltext" and q["excerpt"] is None
    samples = []
    for _ in range(runs):
        report, ms = trial(docs)
        assert report == baseline
        samples.append(round(ms, 3))
    return {
        "median_ms": median(samples),
        "samples_ms": samples,
        "json_sha256": hashlib.sha256(baseline.encode()).hexdigest(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument("--baseline", type=Path, help="Compare to an earlier JSON report")
    args = parser.parse_args()
    if not __debug__ or args.runs < 1:
        parser.error("Run with assertions enabled and a positive trial count")
    os.environ.pop("NCBI_API_KEY", None)
    quotes = passages()
    cases = {f"distinct-{n}": measure(quotes[:n], "distinct", args.runs) for n in (1, 5, 10, 20, 50)}
    cases["mixed"] = measure(quotes, "mixed", args.runs)
    cases["many-docs"] = measure(quotes, "many-docs", args.runs)
    cases["repeat"] = measure([quotes[0]] * 1000, "repeat", args.runs)
    if args.baseline:
        previous = json.loads(args.baseline.read_text(encoding="utf-8"))["cases"]
        if previous.keys() != cases.keys():
            parser.error("Benchmark cases changed. Run both versions with the same benchmark script.")
        for name, case in cases.items():
            if previous[name]["json_sha256"] != case["json_sha256"]:
                parser.error(f"Output changed for {name}. Review the difference before comparing timings.")
            case["speedup"] = round(previous[name]["median_ms"] / case["median_ms"], 2)
    print(json.dumps({"version": __version__, "python": platform.python_version(), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
