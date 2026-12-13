"""Tests for offline corpus:// MANIFEST.tsv verification, opt-in verifier plugins,
and tamper-evident claimcite.bundle/v1 audit bundles.

Guards against:
- Silent tampering of local corpus files (SHA-256 mismatch), UTF-8 mid-codepoint splits,
  or misquoted excerpts passing verification.
- Path traversal or symlink escapes inside corpus:// URIs or poisoned MANIFEST.tsv entries,
  or local corpus contents leaking into the 30-day SQLite cache.
- Implicit third-party plugin execution, built-in scheme hijacking (doi/xerj/corpus), or
  MCP tool arguments attempting to inject corpus roots or plugins.
- Undetected post-audit tampering of exported proof bundles or source documents.
- Cold-start regression from eagerly importing corpus/verifiers/bundle on Markdown runs.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from claimcite import cli
from claimcite.bundle import BUNDLE_SCHEMA, verify_bundle_file
from claimcite.cache import CachedHttp
from claimcite.check import check_text
from claimcite.corpus import CorpusConfig, CorpusConfigError, CorpusVerifier, corpus_config_from_env
from claimcite.mcp import TOOLS, MCPServer
from claimcite.models import Finding, Reference
from claimcite.sources import Lookup
from claimcite.verifiers import (
    RESERVED_SCHEMES,
    VerifierContext,
    VerifierPluginError,
    VerifierRegistry,
    VerifierSpec,
    load_verifier_registry,
    parse_plugin_allowlist,
)


def _make_corpus_pack(root: Path, pack_name: str, files: dict[str, tuple[str, str | None]]) -> Path:
    """Create a VeriCorpus-style ``<root>/<pack_name>/MANIFEST.tsv`` pack."""
    pack_dir = root / pack_name
    pack_dir.mkdir(parents=True, exist_ok=True)
    rows = ["path\tid\tbytes\tsha256"]
    for rel_path, (content, row_id) in files.items():
        fp = pack_dir / rel_path
        fp.parent.mkdir(parents=True, exist_ok=True)
        raw = content.encode("utf-8")
        fp.write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        rows.append(f"{rel_path}\t{row_id or ''}\t{len(raw)}\t{digest}")
    (pack_dir / "MANIFEST.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return pack_dir


@pytest.mark.parametrize("suffix", ["", "#L1", "#c=0-5", "#b=0-5"])
def test_corpus_rejects_partial_percentage(tmp_path, suffix):
    _make_corpus_pack(tmp_path, "tables", {"entry.md": ("62.9% versus", "entry")})
    (f,) = check_text(
        f'Value "2.9%" (corpus://tables/entry{suffix}).', corpus_config=CorpusConfig(roots=(tmp_path,))
    )
    assert f.status == "error"
    assert f.corpus.state == "quote_mismatch"
    assert f.quote_checks[0].excerpt is None


@pytest.mark.parametrize("suffix", ["", "#L1", "#c=0-1200"])
def test_corpus_keeps_each_quoted_excerpt_beyond_the_preview(tmp_path, suffix):
    text = "A first quote " + "x" * 1050 + " 62.9% versus control " + "y" * 200
    _make_corpus_pack(tmp_path, "tables", {"entry.md": (text, "entry")})
    (f,) = check_text(
        f'"A first quote" and "62.9% versus control" (corpus://tables/entry{suffix}).',
        corpus_config=CorpusConfig(roots=(tmp_path,)),
    )
    assert f.status == "ok"
    assert [q.excerpt for q in f.quote_checks] == ["A first quote", "62.9% versus control"]
    assert len(f.corpus.matched_excerpt) <= 500


def test_corpus_manifest_sha256_byte_char_line_spans_and_tamper_detection(tmp_path):
    statute_text = "第一条 为了规范会计行为，保证会计资料真实、完整，制定本法。\n第二条 国家机关、社会团体、公司、企业必须依照本法办理会计事务。\n"
    trial_text = "Trial NCT00425672\nPrimary outcome: overall survival improved by 14.2% ($42.8M budget).\n"
    _make_corpus_pack(
        tmp_path,
        "corpus-cn-statutes",
        {"accounting-law/art-0001.md": (statute_text, "art-0001")},
    )
    _make_corpus_pack(
        tmp_path,
        "corpus-clinical-trials",
        {"clinicaltrials-cc0/NCT00425672.md": (trial_text, "NCT00425672")},
    )

    cfg = CorpusConfig(roots=(tmp_path,))
    statute_bytes = statute_text.encode("utf-8")
    statute_sha = hashlib.sha256(statute_bytes).hexdigest()
    first_line_end = statute_bytes.index(b"\n")

    # 1. Exact UTF-8 byte span + sha256 pin + verbatim Chinese quote -> ok
    ok_doc = (
        f'法律规定「为了规范会计行为，保证会计资料真实、完整」 '
        f'(corpus://corpus-cn-statutes/accounting-law/art-0001.md#b=0-{first_line_end}&sha256={statute_sha[:12]}).\n'
        f'Looked up by ID: "overall survival improved by 14.2%" '
        f'(corpus://corpus-clinical-trials/NCT00425672#L2).\n'
    )
    findings = check_text(ok_doc, Lookup(http=lambda u: ""), corpus_config=cfg)
    assert len(findings) == 2
    assert all(f.status == "ok" and f.corpus is not None and f.corpus.state == "verified" for f in findings)

    # 2. Tampered quote ($42.8M -> $48.2M) -> error (quote_mismatch)
    bad_quote = 'Budget stated as "$48.2M budget" (corpus://corpus-clinical-trials/NCT00425672#L2).'
    (f_quote,) = check_text(bad_quote, Lookup(http=lambda u: ""), corpus_config=cfg)
    assert f_quote.status == "error" and f_quote.corpus is not None and f_quote.corpus.state == "quote_mismatch"

    # 3. Mid-UTF-8-codepoint byte split -> error (offset_out_of_range)
    bad_utf8 = "See corpus://corpus-cn-statutes/accounting-law/art-0001.md#b=1-5"
    (f_utf8,) = check_text(bad_utf8, Lookup(http=lambda u: ""), corpus_config=cfg)
    assert f_utf8.status == "error" and f_utf8.corpus is not None and f_utf8.corpus.state == "offset_out_of_range"

    # 4. URI sha256 pin mismatch -> error (sha256_mismatch)
    bad_pin = "See corpus://corpus-cn-statutes/accounting-law/art-0001.md#sha256=deadbeef0000"
    (f_pin,) = check_text(bad_pin, Lookup(http=lambda u: ""), corpus_config=cfg)
    assert f_pin.status == "error" and f_pin.corpus is not None and f_pin.corpus.state == "sha256_mismatch"

    # 5. Tamper 1 byte on disk after MANIFEST.tsv was written -> error (sha256_mismatch)
    disk_file = tmp_path / "corpus-cn-statutes" / "accounting-law" / "art-0001.md"
    disk_file.write_text(statute_text.replace("完整", "篡改"), encoding="utf-8")
    (f_tamper,) = check_text(
        "See corpus://corpus-cn-statutes/accounting-law/art-0001.md", Lookup(http=lambda u: ""), corpus_config=cfg
    )
    assert f_tamper.status == "error" and f_tamper.corpus is not None and f_tamper.corpus.state == "sha256_mismatch"

    # 6. Unconfigured corpus root stays unchecked (never a false error)
    (f_unconf,) = check_text(
        "See corpus://corpus-cn-statutes/accounting-law/art-0001.md", Lookup(http=lambda u: "")
    )
    assert f_unconf.status == "unchecked" and f_unconf.corpus is not None and f_unconf.corpus.state == "corpus_unconfigured"


def test_corpus_blocks_traversal_symlink_escape_and_never_caches_to_sqlite(tmp_path, monkeypatch):
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_text("TOP SECRET KEY\n", encoding="utf-8")
    secret_sha = hashlib.sha256(secret.read_bytes()).hexdigest()

    roots_dir = tmp_path / "corpora"
    roots_dir.mkdir()

    # Poisoned MANIFEST.tsv trying ../ path traversal
    evil_pack = roots_dir / "evil-pack"
    evil_pack.mkdir()
    (evil_pack / "MANIFEST.tsv").write_text(
        f"path\tsha256\n../../outside/secret.txt\t{secret_sha}\n", encoding="utf-8"
    )

    # Pack containing a symlink escaping pack_dir
    link_pack = roots_dir / "link-pack"
    link_pack.mkdir()
    (link_pack / "escape.md").symlink_to(secret)
    (link_pack / "MANIFEST.tsv").write_text(f"path\tsha256\nescape.md\t{secret_sha}\n", encoding="utf-8")

    verifier = CorpusVerifier(CorpusConfig(roots=(roots_dir,)))

    # URI traversal & hidden files rejected before touching disk
    assert verifier.verify_uri("corpus://link-pack/../outside/secret.txt").state == "invalid_uri"
    assert verifier.verify_uri("corpus://link-pack/.git/config").state == "invalid_uri"

    # Poisoned manifest & escaping symlink both rejected fail-closed
    res_evil = verifier.verify_uri("corpus://evil-pack/anything.md")
    assert res_evil.state == "unsafe_path"
    assert "TOP SECRET" not in (res_evil.detail or "")

    res_link = verifier.verify_uri("corpus://link-pack/escape.md")
    assert res_link.state == "unsafe_path"
    assert "TOP SECRET" not in (res_link.detail or "")

    # Intra-pack symlink must also fail closed as unsafe_path (error), never io_error (unchecked)
    intra_pack = roots_dir / "intra-pack"
    intra_pack.mkdir()
    real_in_pack = intra_pack / "real.md"
    real_in_pack.write_text("Real pack text\n", encoding="utf-8")
    real_sha = hashlib.sha256(real_in_pack.read_bytes()).hexdigest()
    (intra_pack / "alias.md").symlink_to(real_in_pack)
    (intra_pack / "MANIFEST.tsv").write_text(f"path\tsha256\nalias.md\t{real_sha}\n", encoding="utf-8")
    (f_intra,) = check_text("See corpus://intra-pack/alias.md", Lookup(http=lambda u: ""), corpus_config=CorpusConfig(roots=(roots_dir,)))
    assert f_intra.status == "error" and f_intra.corpus is not None and f_intra.corpus.state == "unsafe_path"

    # Never writes local corpus content to SQLite registry cache
    good_root = tmp_path / "good_corpora"
    _make_corpus_pack(good_root, "priv", {"note.md": ("Private local text", "n1")})
    cache_dir = tmp_path / "cache"
    cached_http = CachedHttp(lambda u: (_ for _ in ()).throw(AssertionError(f"unexpected http: {u}")), cache_dir=cache_dir)
    (f_ok,) = check_text(
        'Quote "Private local text" (corpus://priv/note.md).',
        Lookup(http=cached_http, workers=1),
        corpus_config=CorpusConfig(roots=(good_root,)),
    )
    assert f_ok.status == "ok"
    import sqlite3

    conn = sqlite3.connect(cached_http.db_path)
    try:
        rows = conn.execute("SELECT COUNT(*) FROM responses").fetchone()[0]
    finally:
        conn.close()
    assert rows == 0

    # Invalid CLAIMCITE_CORPUS_ROOT fails closed
    with pytest.raises(CorpusConfigError):
        corpus_config_from_env(environ={"CLAIMCITE_CORPUS_ROOT": ""})
    with pytest.raises(CorpusConfigError):
        corpus_config_from_env(environ={"CLAIMCITE_CORPUS_ROOT": str(tmp_path / "does-not-exist")})


def test_verifier_plugin_protocol_opt_in_fail_closed_and_scheme_protection(monkeypatch):
    # 1. Reserved core schemes cannot be hijacked by external plugins
    for core_scheme in ("doi", "pmid", "arxiv", "url", "xerj", "corpus"):
        assert core_scheme in RESERVED_SCHEMES
        reg = VerifierRegistry()
        with pytest.raises(VerifierPluginError, match="reserved built-in scheme"):
            reg.register(
                VerifierSpec(
                    name="hijacker",
                    schemes=(core_scheme,),
                    verify=lambda ref, ctx: Finding(ref, status="ok"),
                )
            )

    # 2. Invalid / missing allowlisted plugins fail closed
    for bad in ("", "  ", "../evil", "a;b", "UPPER!"):
        with pytest.raises(VerifierPluginError):
            parse_plugin_allowlist(bad)
    with pytest.raises(VerifierPluginError, match="not installed"):
        load_verifier_registry(["nonexistent_plugin_xyz"])

    # 3. Custom scheme (e.g. emem:fact:...) is ignored when no plugin is enabled,
    #    and verified cleanly when explicitly registered/enabled
    doc = 'Physical receipt says "Sensor 7 read 21.4C" (emem:fact:9f8e7d6c).'
    assert check_text(doc, Lookup(http=lambda u: "")) == []

    prefetched: list[str] = []

    def fake_prefetch(refs: list[Reference], ctx: VerifierContext) -> None:
        prefetched.extend(r.id for r in refs)

    def fake_verify(ref: Reference, ctx: VerifierContext) -> Finding:
        ok = ref.id == "emem:fact:9f8e7d6c" and "Sensor 7 read 21.4C" in ref.quotes
        return Finding(ref, status="ok" if ok else "error", exists=ok, plugin="emem")

    registry = VerifierRegistry(
        [VerifierSpec(name="emem", schemes=("emem",), verify=fake_verify, prefetch=fake_prefetch)]
    )
    (f,) = check_text(doc, Lookup(http=lambda u: ""), verifiers=registry)
    assert prefetched == ["emem:fact:9f8e7d6c"]
    assert f.status == "ok" and f.plugin == "emem" and f.ref.kind == "emem"

    # YAML header is skipped and short straight quotes do not pair across words into phantom "and"
    yaml_doc = '---\ntitle: "Note"\nmeta: emem:fact:in_header\n---\nFlag "ok" and "76%" (emem:fact:9f8e7d6c).\n'
    seen_plugin_refs: list[Reference] = []
    reg2 = VerifierRegistry(
        [
            VerifierSpec(
                name="emem",
                schemes=("emem",),
                verify=lambda ref, ctx: (seen_plugin_refs.append(ref) or Finding(ref, status="ok", exists=True)),
            )
        ]
    )
    (f_yaml,) = check_text(yaml_doc, Lookup(http=lambda u: ""), verifiers=reg2)
    assert len(seen_plugin_refs) == 1
    assert seen_plugin_refs[0].line == 5
    assert seen_plugin_refs[0].quotes == ["76%"]
    assert [q.line for q in f_yaml.quote_checks] == [5]

    # 4. MCP never exposes corpus_root or plugin arguments; invalid env fails closed
    for tool in TOOLS:
        props = tool["inputSchema"]["properties"]
        assert not any("corpus" in k.lower() or "plugin" in k.lower() for k in props)

    monkeypatch.setenv("CLAIMCITE_PLUGINS", "uninstalled_plugin_abc")
    srv = MCPServer(lookup_factory=lambda no_cache=False: Lookup(http=lambda u: "", workers=1))
    resp = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "check_citations", "arguments": {"text": "Hello", "web": False}},
        }
    )
    assert resp is not None and resp["result"]["isError"] is True
    assert "not installed" in resp["result"]["content"][0]["text"]


def test_audit_bundle_export_vericompile_alignment_and_tamper_verification(tmp_path, monkeypatch, capsys):
    corpora = tmp_path / "corpora"
    _make_corpus_pack(corpora, "law", {"art1.md": ("Article 1: Revenue shall be recognized faithfully.\n", "a1")})
    doc = tmp_path / "memo.md"
    doc.write_text(
        'Policy quotes "Revenue shall be recognized faithfully." (corpus://law/art1.md#c=0-50).\n',
        encoding="utf-8",
    )
    bundle_file = tmp_path / "audit.bundle.json"

    monkeypatch.setattr(cli, "make_lookup", lambda no_cache=False: Lookup(http=lambda u: "", workers=1))
    rc = cli.main(
        [
            "check",
            str(doc),
            "--corpus-root",
            str(corpora),
            "--format",
            "json",
            "--bundle",
            str(bundle_file),
        ]
    )
    assert rc == 0
    _ = capsys.readouterr()

    bundle_data = json.loads(bundle_file.read_text(encoding="utf-8"))
    assert bundle_data["schema"] == BUNDLE_SCHEMA
    assert bundle_data["summary"] == {"ok": 1, "warning": 0, "error": 0, "unchecked": 0}
    # Private raw document text must never be stored in the bundle, only its SHA-256 & byte size.
    assert "Policy quotes" not in json.dumps(bundle_data["documents"])
    ev = bundle_data["files"][0]["findings"][0]["evidence_spans"][0]
    assert ev["scheme"] == "corpus" and ev["start"] == 0 and ev["end"] == 50 and len(ev["sha256"]) == 64

    # 1. Offline verify-bundle --check-docs succeeds on untouched bundle + doc,
    #    including when both doc and bundle use relative paths in different subdirectories.
    assert cli.main(["verify-bundle", str(bundle_file), "--check-docs"]) == 0
    assert "OK:" in capsys.readouterr().out

    (tmp_path / "docs").mkdir()
    (tmp_path / "artifacts").mkdir()
    rel_doc = tmp_path / "docs" / "sub.md"
    rel_doc.write_text("Plain draft without external lookups.\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["check", "docs/sub.md", "--bundle", "artifacts/sub.bundle.json"]) == 0
    _ = capsys.readouterr()
    assert cli.main(["verify-bundle", "artifacts/sub.bundle.json", "--check-docs"]) == 0
    assert "1 doc(s) verified" in capsys.readouterr().out

    # 2. Tampering 1 character in the source document is caught by --check-docs
    doc.write_text(doc.read_text(encoding="utf-8") + " ", encoding="utf-8")
    v_doc = verify_bundle_file(bundle_file, check_docs=True)
    assert v_doc.valid is False
    assert any("document modified" in e for e in v_doc.errors)

    # 3. Tampering a verdict inside the bundle JSON is caught even without --check-docs
    bundle_data["summary"]["ok"] = 99
    bundle_file.write_text(json.dumps(bundle_data), encoding="utf-8")
    assert cli.main(["verify-bundle", str(bundle_file)]) == 1
    assert "bundle integrity mismatch" in capsys.readouterr().err


def test_lazy_imports_keep_corpus_verifiers_and_bundle_unloaded_on_markdown():
    code = (
        "import sys; "
        "from claimcite.check import check_text; "
        "from claimcite.sources import Lookup; "
        "check_text('Plain paragraph without special URIs.', Lookup(http=lambda u: '')); "
        "mods = ('claimcite.bibtex', 'claimcite.sarif', 'claimcite.gitdiff', "
        "'claimcite.corpus', 'claimcite.verifiers', 'claimcite.bundle'); "
        "print(','.join(m for m in mods if m in sys.modules))"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == ""
