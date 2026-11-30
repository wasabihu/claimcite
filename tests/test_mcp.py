"""Tests for the zero-dependency stdio MCP server and `claimcite mcp` CLI."""

import io
import json
import os

import pytest
from conftest import FakeHttp

from claimcite import __version__, cli
from claimcite.mcp import TOOLS, MCPServer
from claimcite.sources import Lookup


def _make_server() -> MCPServer:
    http = FakeHttp(
        {
            "api/handles/10.1007/s10654-019-00524-3": "handle_found.json",
            "api/handles/10.9999/does-not-exist-claimcite": "handle_missing.json",
            "term=%2210.1007%2Fs10654-019-00524-3%22%5Bdoi%5D": "esearch_doi_found.json",
            "efetch.fcgi?db=pubmed&id=31055709": "pubmed_efetch.xml",
            "id_list=1706.03762&max_results=1": "arxiv_1706_03762.xml",
        }
    )
    return MCPServer(lookup_factory=lambda no_cache=False: Lookup(http, workers=1))


def test_mcp_initialize_notification_ping_and_tools_list():
    srv = _make_server()
    init = srv.handle_message(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
    )
    assert init["result"]["protocolVersion"] == "2025-03-26"
    assert init["result"]["serverInfo"] == {"name": "claimcite", "version": __version__}

    assert srv.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert srv.handle_message({"jsonrpc": "2.0", "id": 2, "method": "ping"}) == {
        "jsonrpc": "2.0",
        "id": 2,
        "result": {},
    }
    listed = srv.handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    assert [t["name"] for t in listed["result"]["tools"]] == [t["name"] for t in TOOLS]
    for tool in listed["result"]["tools"]:
        assert tool["annotations"]["readOnlyHint"] is True
        assert tool["annotations"]["destructiveHint"] is False


def test_mcp_check_citations_and_check_files(tmp_path):
    srv = _make_server()
    resp = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "check_citations",
                "arguments": {
                    "text": "See Attention Is All You Need (2017, arXiv:1706.03762) and doi:10.9999/does-not-exist-claimcite.",
                    "format": "json",
                    "web": False,
                    "search": False,
                },
            },
        }
    )
    result = resp["result"]
    assert result["isError"] is False
    data = json.loads(result["content"][0]["text"])
    assert data["summary"] == {"ok": 1, "warning": 0, "error": 1, "unchecked": 0}

    md_file = tmp_path / "draft.md"
    md_file.write_text(
        "Coffee consumption and all-cause and cause-specific mortality: a meta-analysis by potential modifiers "
        "(2019, doi:10.1007/s10654-019-00524-3).",
        encoding="utf-8",
    )
    f_resp = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "check_files",
                "arguments": {"paths": [str(md_file)], "lang": "zh", "web": False, "search": False},
            },
        }
    )
    assert f_resp["result"]["isError"] is False
    assert "引用核查" in f_resp["result"]["content"][0]["text"]


def test_mcp_errors_and_validation(tmp_path):
    srv = _make_server()
    assert (
        srv.handle_message({"jsonrpc": "2.0", "id": 1, "method": "unknown/method"})["error"]["code"] == -32601
    )
    assert (
        srv.handle_message(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "nope", "arguments": {}}}
        )["error"]["code"]
        == -32602
    )
    bad_stdin = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "check_files", "arguments": {"paths": ["-"]}},
        }
    )
    assert bad_stdin["result"]["isError"] is True
    missing = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "check_files", "arguments": {"paths": [str(tmp_path / "missing.md")]}},
        }
    )
    assert missing["result"]["isError"] is True


def test_mcp_serve_jsonl_and_content_length_framing():
    srv = _make_server()
    req1 = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode("utf-8")
    req2 = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).encode("utf-8")
    stream_in = io.BytesIO(req1 + b"\n" + f"Content-Length: {len(req2)}\r\n\r\n".encode("ascii") + req2)
    stream_out = io.BytesIO()
    assert srv.serve(stream_in, stream_out) == 0

    raw = stream_out.getvalue()
    first_line, rest = raw.split(b"\n", 1)
    assert json.loads(first_line.decode("utf-8")) == {"jsonrpc": "2.0", "id": 1, "result": {}}
    header, body = rest.split(b"\r\n\r\n", 1)
    assert header.startswith(b"Content-Length:")
    assert json.loads(body.decode("utf-8"))["id"] == 2


def test_cli_mcp_subcommand(monkeypatch):
    stdin = io.BytesIO((json.dumps({"jsonrpc": "2.0", "id": 7, "method": "ping"}) + "\n").encode("utf-8"))
    stdout = io.BytesIO()

    class _Buf:
        def __init__(self, b):
            self.buffer = b

    monkeypatch.setattr("sys.stdin", _Buf(stdin))
    monkeypatch.setattr("sys.stdout", _Buf(stdout))
    assert cli.main(["mcp", "--no-cache"]) == 0
    assert json.loads(stdout.getvalue().decode("utf-8")) == {"jsonrpc": "2.0", "id": 7, "result": {}}


def _call_check_files(
    srv: MCPServer,
    paths: list[str],
    *,
    lang: str = "en",
    extra_args: dict | None = None,
) -> dict:
    args: dict = {"paths": paths, "lang": lang, "web": False, "search": False}
    if extra_args:
        args.update(extra_args)
    resp = srv.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {"name": "check_files", "arguments": args},
        }
    )
    assert resp is not None
    return resp["result"]


def test_mcp_check_files_blocks_symlink_suffix_bypass_and_non_regular_files(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAIMCITE_ALLOWED_ROOT", raising=False)
    srv = _make_server()

    secret = tmp_path / "id_rsa"
    secret.write_text('PRIVATE KEY "top-secret-token" doi:10.9999/does-not-exist-claimcite\n', encoding="utf-8")
    env_secret = tmp_path / "app.env"
    env_secret.write_text("SECRET=1\n", encoding="utf-8")

    fake_md = tmp_path / "fake.md"
    fake_md.symlink_to(secret)
    fake_env_md = tmp_path / "fake_env.md"
    fake_env_md.symlink_to(env_secret)

    # Direct symlink to extensionless secret file must be rejected without leaking target or content.
    res_en = _call_check_files(srv, [str(fake_md)], lang="en")
    assert res_en["isError"] is True
    err_en = res_en["content"][0]["text"]
    assert "unsupported file type" in err_en
    assert "id_rsa" not in err_en
    assert "top-secret-token" not in err_en

    res_zh = _call_check_files(srv, [str(fake_env_md)], lang="zh")
    assert res_zh["isError"] is True
    err_zh = res_zh["content"][0]["text"]
    assert "不支持的文件类型" in err_zh
    assert "app.env" not in err_zh

    # Directory walk containing a symlink-to-secret bypass must also fail closed.
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "good.md").write_text("Attention Is All You Need (2017, arXiv:1706.03762).\n", encoding="utf-8")
    (docs / "evil.md").symlink_to(secret)
    walk_res = _call_check_files(srv, [str(docs)], lang="en")
    assert walk_res["isError"] is True
    assert "unsupported file type" in walk_res["content"][0]["text"]
    assert "id_rsa" not in walk_res["content"][0]["text"]

    # Non-regular file (FIFO) with .md suffix must be rejected immediately without hanging.
    if hasattr(os, "mkfifo"):
        fifo = tmp_path / "pipe.md"
        os.mkfifo(fifo)
        fifo_res = _call_check_files(srv, [str(fifo)], lang="en")
        assert fifo_res["isError"] is True
        assert "unsupported file type" in fifo_res["content"][0]["text"]

    # Symlink to a legitimate regular .md file still works when unconfined.
    real_md = tmp_path / "real.md"
    real_md.write_text("Attention Is All You Need (2017, arXiv:1706.03762).\n", encoding="utf-8")
    alias_md = tmp_path / "alias.md"
    alias_md.symlink_to(real_md)
    ok_res = _call_check_files(srv, [str(alias_md)], lang="en")
    assert ok_res["isError"] is False
    assert "1 ok" in ok_res["content"][0]["text"]

    # Non-document symlink pointing to a .md file is also rejected by the given suffix check.
    bad_alias = tmp_path / "alias.secret"
    bad_alias.symlink_to(real_md)
    bad_alias_res = _call_check_files(srv, [str(bad_alias)], lang="en")
    assert bad_alias_res["isError"] is True
    assert "unsupported file type" in bad_alias_res["content"][0]["text"]


def test_mcp_allowed_root_enforces_containment_and_blocks_escapes(tmp_path, monkeypatch):
    root_a = tmp_path / "root"
    root_b = tmp_path / "extra"
    prefix_sibling = tmp_path / "root2"
    outside = tmp_path / "outside"
    for d in (root_a, root_b, prefix_sibling, outside):
        d.mkdir()

    in_a = root_a / "paper.md"
    in_a.write_text("Attention Is All You Need (2017, arXiv:1706.03762).\n", encoding="utf-8")
    in_b = root_b / "note.txt"
    in_b.write_text("Attention Is All You Need (2017, arXiv:1706.03762).\n", encoding="utf-8")
    in_sibling = prefix_sibling / "sibling.md"
    in_sibling.write_text("Attention Is All You Need (2017, arXiv:1706.03762).\n", encoding="utf-8")
    out_md = outside / "secret.md"
    out_md.write_text("Secret doi:10.9999/does-not-exist-claimcite\n", encoding="utf-8")
    out_raw = outside / "id_rsa"
    out_raw.write_text("PRIVATE KEY\n", encoding="utf-8")

    # Intra-root valid symlink and intra-root non-document symlink.
    intra_ok = root_a / "intra_ok.md"
    intra_ok.symlink_to(in_a)
    inside_secret = root_a / "inside_secret"
    inside_secret.write_text("PRIVATE\n", encoding="utf-8")
    intra_bad_suffix = root_a / "intra_bad.md"
    intra_bad_suffix.symlink_to(inside_secret)

    # Escaping symlinks (file, dangling file, directory).
    escape_file = root_a / "escape.md"
    escape_file.symlink_to(out_md)
    escape_dangling = root_a / "escape_missing.md"
    escape_dangling.symlink_to(outside / "does_not_exist.md")
    escape_dir = root_a / "escape_dir"
    escape_dir.symlink_to(outside)

    monkeypatch.setenv("CLAIMCITE_ALLOWED_ROOT", os.pathsep.join([str(root_a), str(root_b)]))
    srv = _make_server()

    # Inside roots (both direct files and intra-root valid symlink) succeed.
    assert _call_check_files(srv, [str(in_a)])["isError"] is False
    assert _call_check_files(srv, [str(in_b)])["isError"] is False
    assert _call_check_files(srv, [str(intra_ok)])["isError"] is False

    # Directory walk succeeds when directory contains only valid in-root docs.
    clean_dir = root_b
    assert _call_check_files(srv, [str(clean_dir)])["isError"] is False

    # Intra-root symlink to non-document target is still blocked by suffix check.
    res_intra_bad = _call_check_files(srv, [str(intra_bad_suffix)])
    assert res_intra_bad["isError"] is True
    assert "unsupported file type" in res_intra_bad["content"][0]["text"]

    # Directory walk containing an escaping symlink fails closed without leaking target path.
    walk_escape = _call_check_files(srv, [str(root_a)], lang="en")
    assert walk_escape["isError"] is True
    walk_msg = walk_escape["content"][0]["text"]
    assert "CLAIMCITE_ALLOWED_ROOT" in walk_msg
    assert str(out_md) not in walk_msg

    # ../ traversal, sibling prefix collision, direct outside file, escaping file/dangling/dir symlinks.
    traversal = str(root_a / ".." / "outside" / "secret.md")
    outside_nonexistent = str(outside / "no_such_file.md")
    cases = [
        traversal,
        str(in_sibling),
        str(out_md),
        str(out_raw),
        outside_nonexistent,
        str(escape_file),
        str(escape_dangling),
        str(escape_dir),
        str(escape_dir / "secret.md"),
        f"{in_a}\x00.md",
    ]
    for bad_path in cases:
        res_en = _call_check_files(srv, [bad_path], lang="en")
        assert res_en["isError"] is True, f"expected error for {bad_path}"
        msg_en = res_en["content"][0]["text"]
        assert msg_en == f"claimcite: path is outside CLAIMCITE_ALLOWED_ROOT: {bad_path}"

        res_zh = _call_check_files(srv, [bad_path], lang="zh")
        assert res_zh["isError"] is True, f"expected zh error for {bad_path}"
        msg_zh = res_zh["content"][0]["text"]
        assert msg_zh == f"claimcite：路径超出 CLAIMCITE_ALLOWED_ROOT 允许范围：{bad_path}"

    # Existing vs nonexistent outside paths produce the exact same error shape (no existence oracle).
    assert (
        _call_check_files(srv, [str(escape_file)])["content"][0]["text"].replace(str(escape_file), "X")
        == _call_check_files(srv, [str(escape_dangling)])["content"][0]["text"].replace(
            str(escape_dangling), "X"
        )
    )


@pytest.mark.parametrize(
    "bad_env_factory",
    [
        lambda p: "",
        lambda p: "   ",
        lambda p: str(p / "nonexistent_dir"),
        lambda p: str(p / "regular.md"),
        lambda p: f"{p}{os.pathsep}",
        lambda p: f"{p}{os.pathsep}{p / 'missing_second'}",
    ],
)
def test_mcp_invalid_allowed_root_fails_closed(tmp_path, monkeypatch, bad_env_factory):
    doc = tmp_path / "regular.md"
    doc.write_text("Attention Is All You Need (2017, arXiv:1706.03762).\n", encoding="utf-8")
    monkeypatch.setenv("CLAIMCITE_ALLOWED_ROOT", bad_env_factory(tmp_path))
    srv = _make_server()

    res_en = _call_check_files(srv, [str(doc)], lang="en")
    assert res_en["isError"] is True
    assert "CLAIMCITE_ALLOWED_ROOT" in res_en["content"][0]["text"]

    res_zh = _call_check_files(srv, [str(doc)], lang="zh")
    assert res_zh["isError"] is True
    assert "CLAIMCITE_ALLOWED_ROOT" in res_zh["content"][0]["text"]
    assert "无效" in res_zh["content"][0]["text"]


def test_mcp_allowed_root_is_never_exposed_as_tool_argument(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAIMCITE_ALLOWED_ROOT", raising=False)
    check_files_schema = next(t for t in TOOLS if t["name"] == "check_files")["inputSchema"]
    assert check_files_schema["additionalProperties"] is False
    for prop in check_files_schema["properties"]:
        assert "root" not in prop.lower()

    doc = tmp_path / "doc.md"
    doc.write_text("Attention Is All You Need (2017, arXiv:1706.03762).\n", encoding="utf-8")
    srv = _make_server()
    for bad_arg in ("allowed_root", "allowed_roots", "CLAIMCITE_ALLOWED_ROOT"):
        res = _call_check_files(srv, [str(doc)], extra_args={bad_arg: str(tmp_path)})
        assert res["isError"] is True
        assert "Unexpected argument" in res["content"][0]["text"]


def test_mcp_directory_walk_blocks_dangling_and_dir_escaping_symlinks_without_oracle(tmp_path, monkeypatch):
    outside = tmp_path / "outside"
    outside.mkdir()
    out_md = outside / "secret.md"
    out_md.write_text("Secret doi:10.9999/does-not-exist-claimcite\n", encoding="utf-8")

    root = tmp_path / "allowed"
    root.mkdir()

    # Three isolated subdirectories under the same allowed root differing ONLY in what probe.md targets:
    # existing outside file, nonexistent outside file (dangling), and outside directory.
    targets = {
        "existing": out_md,
        "dangling": outside / "does_not_exist.md",
        "dir": outside,
    }
    dirs = {}
    for label, target in targets.items():
        sub = root / label
        sub.mkdir()
        (sub / "good.md").write_text("Attention Is All You Need (2017, arXiv:1706.03762).\n", encoding="utf-8")
        (sub / "probe.md").symlink_to(target)
        dirs[label] = sub

    monkeypatch.setenv("CLAIMCITE_ALLOWED_ROOT", str(root))
    srv = _make_server()

    normalized_en = []
    normalized_zh = []
    for label, sub in dirs.items():
        probe = str(sub / "probe.md")
        res_en = _call_check_files(srv, [str(sub)], lang="en")
        assert res_en["isError"] is True, f"expected fail-closed walk for {label}"
        msg_en = res_en["content"][0]["text"]
        assert msg_en == f"claimcite: path is outside CLAIMCITE_ALLOWED_ROOT: {probe}"
        assert str(outside) not in msg_en
        normalized_en.append(msg_en.replace(probe, "<PROBE>"))

        res_zh = _call_check_files(srv, [str(sub)], lang="zh")
        assert res_zh["isError"] is True, f"expected zh fail-closed walk for {label}"
        msg_zh = res_zh["content"][0]["text"]
        assert msg_zh == f"claimcite：路径超出 CLAIMCITE_ALLOWED_ROOT 允许范围：{probe}"
        assert str(outside) not in msg_zh
        normalized_zh.append(msg_zh.replace(probe, "<PROBE>"))

    # All three walk errors must be byte-for-byte identical after replacing the caller-visible probe path.
    assert len(set(normalized_en)) == 1
    assert len(set(normalized_zh)) == 1

    # Also verify an in-root symlink named probe.md pointing to a directory is rejected as unsupported.
    in_root_dir = root / "nested_dir"
    in_root_dir.mkdir()
    walk_dirlink = root / "walk_dirlink"
    walk_dirlink.mkdir()
    (walk_dirlink / "good.md").write_text("Attention Is All You Need (2017, arXiv:1706.03762).\n", encoding="utf-8")
    (walk_dirlink / "probe.md").symlink_to(in_root_dir)
    res_dirlink = _call_check_files(srv, [str(walk_dirlink)], lang="en")
    assert res_dirlink["isError"] is True
    assert "unsupported file type" in res_dirlink["content"][0]["text"]
