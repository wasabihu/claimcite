# claimcite Offline Benchmark

A small, deterministic 30-case benchmark built exclusively from real recorded responses in [`tests/fixtures/`](../tests/fixtures/) (no synthetic API payloads and no network calls required at run time).

## Running it

```bash
uv run python benchmarks/run.py
uv run python benchmarks/run.py --json
```

It exits `0` only when all 30 cases match their expected verification status (`ok`, `warning`, `error`, `not_checked`).

## Case coverage (`cases.jsonl`)

| Status | Count | Covered failure & verification modes |
|---|---:|---|
| `ok` | 12 | Valid DOI, valid PMID, bare `arXiv:` ID, DataCite `10.48550/arXiv.*` DOI, OpenAlex DataCite DOI, Crossref-without-abstract enriched via OpenAlex `abstract_inverted_index`, unlinked title search, live web quote, retraction notice itself (not flagged), CJK summary next to an English paper, body-only quote verified in PMC open-access full text, valid BibTeX arXiv entry |
| `not_checked` | 1 | Book citation with publisher and ISBN |
| `warning` | 8 | Wrong stated year, swapped author on real DOI, missing abstract quote on arXiv, invented unlinked reference, dead 404 web link, quote inside `<script>` tag, fabricated quote missing from both abstract and open-access PMC full text, BibTeX entry with swapped author |
| `error` | 9 | Fake DOI, fake PMID, fake arXiv ID, swapped/mismatched title, retracted paper via PubMed, retracted paper via Crossref, retracted BibTeX entry, dangling body citation marker (`[2]`), uncited footnote entry (`[^1]`) |

Contributions adding additional recorded real-world fixtures and labelled edge cases are welcome!

## Full-text performance

Run `uv run python benchmarks/performance.py` for seven timed trials per case. The script builds Markdown inputs from 50 distinct passages in the recorded PMC11098530 article. It replays the PubMed and PMC XML locally. Cases include a single quote, many different quotes, ten deliberate mismatches among 50 quotes, 50 documents sharing one source, and 1,000 repetitions of the same quote.

To compare the working tree with v0.10.0, use the same script, fixtures and Python interpreter for both. Run from the repository root with the project's local environment available.

```bash
base=$(mktemp -d)
git archive v0.10.0 src | tar -x -C "$base"
PYTHONPATH="$base/src" .venv/bin/python -B benchmarks/performance.py > "$base/baseline.json"
PYTHONPATH=src .venv/bin/python -B benchmarks/performance.py --baseline "$base/baseline.json"
```

Each trial includes document checking and JSON formatting. Interpreter startup, input generation and network latency are excluded. The script checks request counts, quote coverage, lines, matches, sources and excerpts. It rejects changes to the full report across trials or against the supplied baseline. Compare medians on the same machine. Timings vary by workload and do not predict end-to-end network speed.
