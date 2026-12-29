"""Offline tests for examples/moli_spa_verify.py (runnable without Moli installed).

Covers:
- URL scheme & SSRF validation (blocks file://, localhost, private/metadata IPs,
  embedded credentials, flag-like URLs, control chars; demo loopback is strictly scoped).
- Subprocess argv construction (array-only, `--`, `--block-private-networks`,
  `--block-host-file-access`, `--http-max-response-size`, wait mode & timeout bounds).
- Actionable missing-binary error when `moli` is absent from PATH.
- Mocked Moli SPA render -> claimcite web quote verification -> claimcite.bundle/v1
  offline seal & 1-byte tamper detection for both bundle JSON and citing document.
- HTTP 404 mapping (`moli fetch --fail` exit code 22 -> `claimcite` dead/404 warning).
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

from claimcite.bundle import BUNDLE_SCHEMA, dumps_bundle, verify_bundle_file
from claimcite.check import check_documents
from claimcite.net import NotFound

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_PATH = REPO_ROOT / "examples" / "moli_spa_verify.py"


def _load_example():
    spec = importlib.util.spec_from_file_location("moli_spa_verify", EXAMPLE_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "ftp://example.org/report",
        "http://127.0.0.1/admin",
        "http://localhost:8080/internal",
        "http://sub.localhost/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/status",
        "http://192.168.1.1/",
        "http://[::1]/",
        "https://user:pass@example.org/private",
        "-https://example.org/flag",
        "https://example.org/bad\nurl",
        "https://example.org/has space",
    ],
)
def test_validate_target_url_rejects_unsafe_and_private_targets(bad_url):
    mod = _load_example()
    with pytest.raises(mod.UnsafeTargetUrlError):
        mod.validate_target_url(bad_url, resolve_dns=False)


def test_validate_target_url_allows_public_and_exact_demo_origin_only():
    mod = _load_example()
    assert mod.validate_target_url("https://example.org/spa", resolve_dns=False) == "https://example.org/spa"

    demo_origin = "http://127.0.0.1:45678"
    assert (
        mod.validate_target_url(
            "http://127.0.0.1:45678/report",
            resolve_dns=False,
            allowed_loopback_origin=demo_origin,
        )
        == "http://127.0.0.1:45678/report"
    )
    # Different port or localhost alias must still be rejected even when demo origin is set.
    with pytest.raises(mod.UnsafeTargetUrlError):
        mod.validate_target_url(
            "http://127.0.0.1:45679/report",
            resolve_dns=False,
            allowed_loopback_origin=demo_origin,
        )
    with pytest.raises(mod.UnsafeTargetUrlError):
        mod.validate_target_url(
            "http://localhost:45678/report",
            resolve_dns=False,
            allowed_loopback_origin=demo_origin,
        )


def test_build_moli_command_enforces_security_flags_and_bounds():
    mod = _load_example()
    cmd = mod.build_moli_command(
        "https://example.org/report",
        moli_bin="/usr/local/bin/moli",
        wait_mode="domstable",
        timeout_ms=12000,
        wait_selector="article",
        block_private_networks=True,
    )
    assert cmd[:4] == ["/usr/local/bin/moli", "fetch", "--dump", "html"]
    assert "--block-private-networks" in cmd
    assert "--block-host-file-access" in cmd
    assert "--fail" in cmd
    assert "--wait-selector" in cmd and "article" in cmd
    assert cmd[-2:] == ["--", "https://example.org/report"]

    with pytest.raises(ValueError):
        mod.build_moli_command("https://example.org", wait_mode="bogus")
    with pytest.raises(ValueError):
        mod.build_moli_command("https://example.org", timeout_ms=10)
    with pytest.raises(ValueError):
        mod.build_moli_command("https://example.org", wait_selector="div\nscript")


def test_missing_moli_binary_gives_clear_error(monkeypatch, capsys):
    mod = _load_example()
    monkeypatch.setattr(mod.shutil, "which", lambda _name: None)
    with pytest.raises(mod.MoliNotFoundError) as exc_info:
        mod.resolve_moli_binary("moli")
    assert "not found on PATH" in str(exc_info.value)
    assert "claimcite check" in str(exc_info.value)

    rc = mod.main(["--demo", "--moli-bin", "definitely-missing-moli-bin"])
    assert rc == 2
    assert "not found on PATH" in capsys.readouterr().err


def test_render_with_moli_maps_404_and_enforces_size_cap(monkeypatch):
    mod = _load_example()
    monkeypatch.setattr(mod.shutil, "which", lambda _name: "/fake/moli")

    seen_cmds: list[list[str]] = []

    def fake_404(cmd, **_kwargs):
        seen_cmds.append(cmd)
        return subprocess.CompletedProcess(
            cmd,
            22,
            stdout="",
            stderr="Error: failed to fetch\nReason: final main document returned HTTP status 404 at url\n",
        )

    with pytest.raises(NotFound):
        mod.render_with_moli("https://example.org/missing", resolve_dns=False, runner=fake_404)
    assert "--block-private-networks" in seen_cmds[0]

    def fake_oversize(cmd, **_kwargs):
        return subprocess.CompletedProcess(cmd, 0, stdout="x" * (mod.MAX_RENDERED_BYTES + 1), stderr="")

    with pytest.raises(mod.MoliRenderError, match="exceeds"):
        mod.render_with_moli("https://example.org/huge", resolve_dns=False, runner=fake_oversize)


def test_mocked_moli_spa_end_to_end_bundle_seal_and_tamper_detection(tmp_path, monkeypatch):
    mod = _load_example()
    url = "https://example.org/spa-bulletin"
    quote = mod.DEMO_QUOTE
    draft = tmp_path / "draft.md"
    draft_text = mod.build_url_citation_markdown(url, [quote])
    draft.write_text(draft_text, encoding="utf-8")

    shell_html = mod.DEMO_SHELL_HTML
    rendered_html = (
        f"<!doctype html><html><body><div id='app'>"
        f"<article><h1>{mod.DEMO_TITLE}</h1><p>{quote}</p></article>"
        f"</div></body></html>"
    )

    # 1. Plain static HTTP fails to see the JS-hydrated quote -> warning.
    def plain_http(req_url: str) -> str:
        if req_url.endswith("/robots.txt"):
            return "User-agent: *\nAllow: /\n"
        return shell_html

    static_res = check_documents(
        {str(draft): draft_text},
        lookup=mod.Lookup(http=plain_http, workers=1),
        web=True,
        search=False,
    )
    assert static_res[str(draft)][0].status == "warning"
    assert static_res[str(draft)][0].quote_checks[0].found is False

    # 2. Mocked Moli fetch supplies rendered DOM -> claimcite verifies verbatim quote.
    monkeypatch.setattr(mod.shutil, "which", lambda _name: "/fake/moli")
    called_urls: list[str] = []

    def fake_runner(cmd, **_kwargs):
        called_urls.append(cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, stdout=rendered_html, stderr="")

    moli_lookup = mod.MoliLookup(
        lambda target: mod.render_with_moli(target, resolve_dns=False, runner=fake_runner),
        robots_http=plain_http,
        http=plain_http,
        workers=1,
    )
    moli_res = check_documents({str(draft): draft_text}, lookup=moli_lookup, web=True, search=False)
    finding = moli_res[str(draft)][0]
    assert called_urls == [url]
    assert finding.status == "ok"
    assert finding.quote_checks[0].found is True
    assert quote in (finding.quote_checks[0].excerpt or "")

    # 3. Export claimcite.bundle/v1 and verify offline with --check-docs.
    bundle_path = tmp_path / "spa.bundle.json"
    bundle_text = dumps_bundle({str(draft): draft_text}, moli_res) + "\n"
    bundle_path.write_text(bundle_text, encoding="utf-8")

    ok_check = verify_bundle_file(bundle_path, check_docs=True)
    assert ok_check.valid is True
    assert ok_check.schema == BUNDLE_SCHEMA
    assert ok_check.documents_checked == 1
    payload = json.loads(bundle_text)
    assert payload["summary"] == {"ok": 1, "warning": 0, "error": 0, "unchecked": 0}

    # 4. Flipping 1 byte in bundle JSON is caught offline.
    tampered_bundle = tmp_path / "tampered.bundle.json"
    tampered_bundle.write_text(bundle_text.replace('"ok": 1', '"ok": 2', 1), encoding="utf-8")
    bad_bundle = verify_bundle_file(tampered_bundle)
    assert bad_bundle.valid is False
    assert any("bundle integrity mismatch" in err for err in bad_bundle.errors)

    # 5. Flipping 1 byte in draft.md is caught offline by check_docs=True.
    draft.write_text(draft_text + " ", encoding="utf-8")
    bad_doc = verify_bundle_file(bundle_path, check_docs=True)
    assert bad_doc.valid is False
    assert any("document modified" in err for err in bad_doc.errors)
