"""Tests for BibTeX (.bib) and LaTeX (.tex) parsing, cross-checking, security, and performance.

Guards against:
- Broken BibTeX field extraction (DOI, arXiv eprint, PMID, URL, unlinked title, @book, @string,
  LaTeX accents, and line numbers).
- Missed dangling \\cite keys or uncited .bib entries, or false uncited errors on standalone
  .bib files, \\nocite{*}, or multi-.tex shared bibliographies.
- LaTeX LFI / path traversal via \\bibliography{../../secret}, absolute paths, \\input/\\include,
  or symlinks escaping the .tex directory or CLAIMCITE_ALLOWED_ROOT.
- Catastrophic regex backtracking / recursion errors on deeply nested or large .bib inputs.
- Regressing cold-start import latency by eagerly importing claimcite.bibtex on plain Markdown.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time

from conftest import FakeHttp

from claimcite import cli
from claimcite.bibtex import extract_bib_references, parse_bibtex, parse_tex_citations
from claimcite.check import check_documents, check_text
from claimcite.mcp import MCPServer
from claimcite.sources import Lookup


def _bib_http() -> FakeHttp:
    return FakeHttp(
        {
            "api/handles/10.1007/s10654-019-00524-3": "handle_found.json",
            "api/handles/10.9999/does-not-exist-claimcite": "handle_missing.json",
            "api/handles/10.1016/s0140-6736(97)11096-0": "handle_retracted.json",
            "api/handles/10.1016/s0140-6736%2897%2911096-0": "handle_retracted.json",
            "term=%2210.1007%2Fs10654-019-00524-3%22%5Bdoi%5D": "esearch_doi_found.json",
            "term=%2210.1016%2Fs0140-6736%2897%2911096-0%22%5Bdoi%5D": "esearch_empty.json",
            "efetch.fcgi?db=pubmed&id=31055709": "pubmed_efetch.xml",
            "efetch.fcgi?db=pubmed&id=30221596": "pubmed_efetch.xml",
            "api.crossref.org/works?filter=doi:10.1016/s0140-6736(97)11096-0&rows=1": "crossref_retracted_filter.json",
            "api.openalex.org/works?filter=doi:10.1016/s0140-6736(97)11096-0": "openalex_retracted_filter.json",
            "id_list=1706.03762&max_results=1": "arxiv_1706_03762.xml",
            "query.bibliographic=": "crossref_search_kahneman.json",
            "esearch.fcgi?db=pubmed&term=thinking": "esearch_title_kahneman.json",
            "efetch.fcgi?db=pubmed&id=42679605,42336843": "pubmed_title_kahneman.xml",
        }
    )


def test_parse_bibtex_fields_macros_accents_and_standalone_check():
    bib = """\
% Top-level comment with @fake{ignored, title={nope}}
@string{neurips = "Advances in Neural Information Processing Systems"}

@article{vaswani2017,
  author = {Vaswani, Ashish and Shazeer, Noam and others},
  title = {{Attention Is All You Need}},
  journal = neurips,
  year = 2017,
  eprint = {1706.03762},
  archivePrefix = {arXiv}
}

@article{kim2019,
  author = {H{\\"o}lzel, Britta and Kim, Youngyo},
  title = {Coffee consumption and all-cause and cause-specific mortality: a meta-analysis by potential modifiers},
  year = {2019},
  doi = {https://doi.org/10.1007/s10654-019-00524-3}
}

@article{wrong_author,
  author = {Smith, John},
  title = {Coffee consumption and all-cause and cause-specific mortality: a meta-analysis by potential modifiers},
  year = {2019},
  doi = {10.1007/s10654-019-00524-3}
}

@article{wakefield1998,
  author = {Wakefield, AJ},
  title = {Ileal-lymphoid-nodular hyperplasia, non-specific colitis, and pervasive developmental disorder in children},
  year = {1998},
  doi = {10.1016/s0140-6736(97)11096-0}
}

@book{kahneman2011,
  author = {Kahneman, Daniel},
  title = {Thinking, Fast and Slow},
  publisher = {Farrar, Straus and Giroux},
  year = {2011}
}
"""
    refs = extract_bib_references(bib)
    assert [(r.label, r.kind, r.line) for r in refs] == [
        ("vaswani2017", "arxiv", 4),
        ("kim2019", "doi", 13),
        ("wrong_author", "doi", 20),
        ("wakefield1998", "doi", 27),
        ("kahneman2011", "text", 34),
    ]
    assert refs[0].authors == ["Vaswani, Ashish", "Shazeer, Noam"]
    assert refs[1].authors[0] == "Hölzel, Britta"
    assert refs[4].book is True

    # Standalone BibTeX check (via check_text auto-detection) never flags entries as uncited.
    findings = check_text(bib, Lookup(http=_bib_http(), workers=1))
    by_label = {f.ref.label: f for f in findings}
    assert by_label["vaswani2017"].status == "ok" and by_label["vaswani2017"].author_match == "match"
    assert by_label["kim2019"].status == "ok" and by_label["kim2019"].author_match == "match"
    assert by_label["wrong_author"].status == "warning" and by_label["wrong_author"].author_match == "mismatch"
    assert by_label["wakefield1998"].status == "error" and by_label["wakefield1998"].retracted is True
    assert by_label["kahneman2011"].status == "unchecked" and by_label["kahneman2011"].note == "book"
    assert all(not f.uncited for f in findings)


def test_tex_companion_bib_links_dangling_and_uncited_and_honors_nocite(tmp_path, monkeypatch, capsys):
    bib_file = tmp_path / "refs.bib"
    bib_file.write_text(
        """\
@article{vaswani2017,
  author = {Vaswani, Ashish},
  title = {Attention Is All You Need},
  year = {2017},
  eprint = {1706.03762}
}
@article{unused_kim,
  author = {Kim, Youngyo},
  title = {Coffee consumption and all-cause and cause-specific mortality: a meta-analysis by potential modifiers},
  year = {2019},
  doi = {10.1007/s10654-019-00524-3}
}
""",
        encoding="utf-8",
    )
    tex_file = tmp_path / "paper.tex"
    tex_file.write_text(
        """\
\\documentclass{article}
\\begin{document}
Transformers changed NLP \\citep{vaswani2017, missing_key}.
% Commented out citation should be ignored: \\cite{commented_ghost}
\\begin{verbatim}
\\cite{verbatim_ghost}
\\end{verbatim}
\\bibliography{refs}
\\end{document}
""",
        encoding="utf-8",
    )

    monkeypatch.setattr(cli, "make_lookup", lambda no_cache=False: Lookup(http=_bib_http(), workers=1))
    rc = cli.main(["check", str(tex_file), "--format", "json"])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)
    files = {entry["path"]: entry["findings"] for entry in data["files"]}

    # paper.tex gets only the dangling citation (comment & verbatim citations ignored)
    tex_findings = files[str(tex_file)]
    assert len(tex_findings) == 1
    assert tex_findings[0]["kind"] == "marker" and tex_findings[0]["id"] == "missing_key"
    assert tex_findings[0]["status"] == "error" and tex_findings[0]["line"] == 3

    # refs.bib was loaded once automatically; vaswani2017 is ok & cited on line 3, unused_kim is uncited error
    bib_findings = {f["label"]: f for f in files[str(bib_file)]}
    assert bib_findings["vaswani2017"]["status"] == "ok"
    assert bib_findings["vaswani2017"]["used_lines"] == [3]
    assert bib_findings["unused_kim"]["status"] == "error"
    assert bib_findings["unused_kim"]["uncited"] is True

    # With \nocite{*}, unused_kim is no longer flagged as uncited
    tex_nocite = tmp_path / "paper_nocite.tex"
    tex_nocite.write_text(
        "\\cite{vaswani2017}\n\\nocite{*}\n\\bibliography{refs}\n", encoding="utf-8"
    )
    res_nocite = check_documents(
        {str(tex_nocite): tex_nocite.read_text(encoding="utf-8"), str(bib_file): bib_file.read_text(encoding="utf-8")},
        Lookup(http=_bib_http(), workers=1),
    )
    assert all(f.status == "ok" and not f.uncited for f in res_nocite[str(bib_file)])


def test_tex_inline_thebibliography_and_shared_bib_across_two_tex_files():
    bib_text = """\
@article{a1, author={Vaswani, Ashish}, title={Attention Is All You Need}, year={2017}, eprint={1706.03762}}
@article{a2, author={Kim, Youngyo}, title={Coffee consumption and all-cause and cause-specific mortality: a meta-analysis by potential modifiers}, year={2019}, doi={10.1007/s10654-019-00524-3}}
"""
    results = check_documents(
        {
            "dir/ch1.tex": "Part 1 \\cite{a1}.\n\\bibliography{shared}\n",
            "dir/ch2.tex": "Part 2 \\cite{a2}.\n\\bibliography{shared}\n",
            "dir/shared.bib": bib_text,
        },
        Lookup(http=_bib_http(), workers=1),
    )
    assert all(f.status == "ok" and not f.uncited for f in results["dir/shared.bib"])
    assert results["dir/ch1.tex"] == [] and results["dir/ch2.tex"] == []

    # Inline \begin{thebibliography} (ignoring % commented-out \bibitem and trailing % comments)
    inline_tex = """\
See \\cite{k1} and \\cite{ghost}.
\\begin{thebibliography}{9}
% \\bibitem{commented_out} Old Author (2018). Ignored Entry. doi:10.9999/does-not-exist-claimcite
\\bibitem{k1} Vaswani A et al. (2017). Attention Is All You Need. arXiv:1706.03762 % key paper
\\bibitem{k2} Kim Y, Je Y, Giovannucci E (2019). Coffee consumption and all-cause and cause-specific mortality: a meta-analysis by potential modifiers. doi:10.1007/s10654-019-00524-3
\\end{thebibliography}
"""
    inline_res = check_documents({"inline.tex": inline_tex}, Lookup(http=_bib_http(), workers=1))["inline.tex"]
    by_id = {(f.ref.kind, f.ref.label): f for f in inline_res}
    assert ("doi", "commented_out") not in by_id
    assert by_id[("arxiv", "k1")].status == "ok"
    assert by_id[("doi", "k2")].uncited is True and by_id[("doi", "k2")].status == "error"
    assert by_id[("marker", "ghost")].status == "error"


def test_unlinked_bibtex_queries_title_metadata_and_does_not_collide_on_same_cite_key():
    seen_urls: list[str] = []
    holzel_search = (
        __import__("conftest").FIXTURES / "crossref_search_holzel.json"
    ).read_text(encoding="utf-8")
    invented_search = (
        __import__("conftest").FIXTURES / "crossref_search_invented.json"
    ).read_text(encoding="utf-8")
    esearch_empty = (
        __import__("conftest").FIXTURES / "esearch_empty.json"
    ).read_text(encoding="utf-8")
    handle_holzel = (
        __import__("conftest").FIXTURES / "handle_holzel.json"
    ).read_text(encoding="utf-8")
    esearch_doi_holzel = (
        __import__("conftest").FIXTURES / "esearch_doi_holzel.json"
    ).read_text(encoding="utf-8")
    pubmed_holzel = (
        __import__("conftest").FIXTURES / "pubmed_holzel.xml"
    ).read_text(encoding="utf-8")

    def http(url: str) -> str:
        seen_urls.append(url)
        if "query.bibliographic=" in url:
            assert "%40article%7Bshared_key%7D" not in url
            if "Mindfulness" in url or "mindfulness" in url:
                return holzel_search
            return invented_search
        if "api/handles/10.1016/j.pscychresns.2010.08.006" in url:
            return handle_holzel
        if "esearch.fcgi" in url and "10.1016" in url:
            return esearch_doi_holzel
        if "efetch.fcgi?db=pubmed&id=21071182" in url:
            return pubmed_holzel
        if "esearch.fcgi" in url:
            return esearch_empty
        raise AssertionError(f"unexpected url: {url}")

    bib_a = """\
@article{shared_key,
  author = {H{\\"o}lzel, Britta K. and Carmody, James},
  title = {Mindfulness practice leads to increases in regional brain gray matter density},
  journal = {Psychiatry Research: Neuroimaging},
  year = {2011}
}
"""
    bib_b = """\
@article{shared_key,
  author = {Nobody, Fake},
  title = {A completely fabricated paper title that exists nowhere},
  journal = {Journal of Nothing},
  year = {2023}
}
"""
    res = check_documents({"a.bib": bib_a, "b.bib": bib_b}, Lookup(http=http, workers=1), web=False, search=True)
    assert res["a.bib"][0].status == "ok" and res["a.bib"][0].found_via == "crossref"
    assert res["b.bib"][0].status == "warning" and res["b.bib"][0].note == "not_found"


def test_tex_blocks_lfi_traversal_absolute_paths_and_escaping_bib_symlinks(tmp_path, monkeypatch, capsys):
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "id_rsa"
    secret.write_text("@article{leaked, doi={10.9999/does-not-exist-claimcite}}\n", encoding="utf-8")
    outside_bib = outside / "outside.bib"
    outside_bib.write_text("@article{out, doi={10.9999/does-not-exist-claimcite}}\n", encoding="utf-8")

    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "escape_secret.bib").symlink_to(secret)
    (proj / "escape_dir.bib").symlink_to(outside_bib)

    evil_specs = [
        "../outside/outside",
        "/etc/passwd",
        "escape_secret",
        "escape_dir",
    ]
    monkeypatch.setattr(cli, "make_lookup", lambda no_cache=False: Lookup(http=_bib_http(), workers=1))
    monkeypatch.setenv("CLAIMCITE_ALLOWED_ROOT", str(proj))
    srv = MCPServer(lookup_factory=lambda no_cache=False: Lookup(http=_bib_http(), workers=1))

    for idx, spec in enumerate(evil_specs):
        tex = proj / f"evil_{idx}.tex"
        tex.write_text(f"\\input{{../outside/id_rsa}}\n\\cite{{x}}\n\\bibliography{{{spec}}}\n", encoding="utf-8")
        # CLI must fail closed with exit code 2 without reading or leaking secret content.
        assert cli.main(["check", str(tex)]) == 2
        err = capsys.readouterr().err
        assert "leaked" not in err and "10.9999" not in err

        # MCP must also fail closed with isError=True.
        resp = srv.handle_message(
            {
                "jsonrpc": "2.0",
                "id": idx + 1,
                "method": "tools/call",
                "params": {"name": "check_files", "arguments": {"paths": [str(tex)], "web": False}},
            }
        )
        assert resp is not None and resp["result"]["isError"] is True
        msg = resp["result"]["content"][0]["text"]
        assert "leaked" not in msg and str(outside) not in msg

    # \input / \include alone must be completely ignored (never read files).
    tex_input = proj / "only_input.tex"
    tex_input.write_text("\\input{../outside/id_rsa}\n\\include{/etc/passwd}\n", encoding="utf-8")
    parsed = parse_tex_citations(tex_input.read_text(encoding="utf-8"))
    assert parsed.bib_specs == [] and parsed.cited_lines == {}


def test_bibtex_parser_linear_time_on_deep_braces_and_large_corpus():
    # Hostile deeply nested braces must not trigger ReDoS or RecursionError.
    hostile = "@article{evil, title = " + "{" * 5000 + "boom" + "}" * 5000 + ", year = {2024}}"
    t0 = time.perf_counter()
    entries = parse_bibtex(hostile)
    elapsed_hostile = time.perf_counter() - t0
    assert elapsed_hostile < 0.2
    assert len(entries) == 1

    # 1,000 BibTeX entries (~180 KB) must parse in well under 0.3s.
    chunk = (
        "@article{k%d,\n"
        "  author = {Vaswani, Ashish and Shazeer, Noam},\n"
        "  title = {{Attention Is All You Need %d}},\n"
        "  year = {2017},\n"
        "  eprint = {1706.03762}\n"
        "}\n"
    )
    large_bib = "".join(chunk % (i, i) for i in range(1000))
    t1 = time.perf_counter()
    refs = extract_bib_references(large_bib)
    elapsed_large = time.perf_counter() - t1
    assert len(refs) == 1000
    assert elapsed_large < 0.3


def test_lazy_imports_keep_markdown_cold_path_clean():
    code = (
        "import sys; "
        "from claimcite.check import check_text; "
        "from claimcite.sources import Lookup; "
        "check_text('No citations here.', Lookup(http=lambda u: '')); "
        "loaded = [m for m in ('claimcite.bibtex', 'claimcite.sarif', 'claimcite.gitdiff') if m in sys.modules]; "
        "print(','.join(loaded))"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == ""
