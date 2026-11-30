from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .check import check_documents
from .net import http_get
from .sources import Lookup
from .workspace import (
    CANNOT_READ,
    DOCUMENT_SUFFIXES,
    NO_DOCUMENTS,
    documents,
    format_documents_report,
    load_companion_bibs,
    make_default_lookup,
)
from .xerj import XerjConfig, xerj_config_from_env

__all__ = ["CANNOT_READ", "DOCUMENT_SUFFIXES", "NO_DOCUMENTS", "documents", "main", "make_lookup"]

FAIL_ON = {"error": {"error"}, "warning": {"error", "warning"}, "never": set()}
MISSING_PATHS = {
    "en": "claimcite: provide at least one path or use --diff",
    "zh": "claimcite：请至少提供一个文件路径，或使用 --diff",
}


def make_lookup(no_cache: bool = False, xerj_config: XerjConfig | None = None) -> Lookup:
    return make_default_lookup(no_cache=no_cache, http_fn=http_get, xerj_config=xerj_config)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="claimcite", description="Check the citations in a document.")
    p.add_argument("--version", action="version", version=f"claimcite {__version__}")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="check Markdown, text, BibTeX (.bib), or LaTeX (.tex) files ('-' reads stdin)")
    c.add_argument("paths", nargs="*", metavar="path")
    c.add_argument("--format", choices=["md", "json", "sarif", "agent", "github"], default="md")
    c.add_argument("--lang", choices=["en", "zh"], default="en")
    c.add_argument(
        "--sarif-out",
        default=None,
        metavar="FILE",
        help="also write a SARIF 2.1.0 report to FILE from the same check run",
    )
    c.add_argument(
        "--github-annotations",
        action="store_true",
        help="also emit GitHub Actions inline annotations to stderr from the same check run",
    )
    c.add_argument(
        "--diff",
        nargs="?",
        const="",
        default=None,
        metavar="BASE_REF",
        help="only check citations on lines added or modified in git (default: against HEAD; optional base ref e.g. origin/main)",
    )
    c.add_argument(
        "--fail-on",
        choices=list(FAIL_ON),
        default="error",
        help="exit with 1 when any finding has this status (default: error)",
    )
    c.add_argument("--no-cache", action="store_true", help="bypass the on-disk lookup cache for this run")
    c.add_argument(
        "--no-web",
        action="store_true",
        help="do not fetch web pages; check DOIs, PMIDs and arXiv IDs only",
    )
    c.add_argument(
        "--no-search",
        action="store_true",
        help="do not look up references that have no DOI or PMID by title (they stay not checked)",
    )
    c.add_argument(
        "--xerj-url",
        default=None,
        help="local XERJ node base URL for xerj:// citations (overrides XERJ_URL; loopback-only by default)",
    )
    c.add_argument(
        "--xerj-api-key",
        default=None,
        help="XERJ API key or Authorization value (overrides XERJ_AUTH, XERJ_API_KEY, and admin.key)",
    )
    c.add_argument(
        "--xerj-data-dir",
        default=None,
        help="XERJ data directory containing admin.key (overrides XERJ_DATA_DIR)",
    )
    c.add_argument(
        "--xerj-allow-remote",
        action="store_true",
        help="allow connecting to a non-loopback XERJ host (requires https:// unless --xerj-allow-insecure-http)",
    )
    c.add_argument(
        "--xerj-allow-insecure-http",
        action="store_true",
        help="allow plain http:// for a remote XERJ host (requires --xerj-allow-remote)",
    )
    c.add_argument(
        "--xerj-strict-whitespace",
        action="store_true",
        help="require exact whitespace matches for quotes against XERJ spans",
    )
    c.add_argument(
        "--corpus-root",
        action="append",
        default=None,
        metavar="DIR",
        help="local corpus root directory containing <pack>/MANIFEST.tsv for corpus:// citations (overrides CLAIMCITE_CORPUS_ROOT)",
    )
    c.add_argument(
        "--corpus-strict-whitespace",
        action="store_true",
        help="require exact whitespace matches for quotes against corpus:// spans",
    )
    c.add_argument(
        "--enable-plugin",
        action="append",
        default=None,
        metavar="NAME",
        help="explicitly enable an installed claimcite.verifiers plugin by name (opt-in; overrides CLAIMCITE_PLUGINS)",
    )
    c.add_argument(
        "--bundle",
        default=None,
        metavar="FILE",
        help="write a tamper-evident claimcite.bundle/v1 JSON proof bundle to FILE",
    )
    m = sub.add_parser("mcp", help="run as a Model Context Protocol (MCP) server over stdio")
    m.add_argument("--no-cache", action="store_true", help="bypass the on-disk lookup cache")
    vb = sub.add_parser("verify-bundle", help="verify a claimcite.bundle/v1 audit bundle offline")
    vb.add_argument("bundle", metavar="FILE", help="path to a claimcite.bundle/v1 JSON file")
    vb.add_argument(
        "--check-docs",
        action="store_true",
        help="also re-hash referenced local documents and verify they have not changed since audit",
    )
    vb.add_argument("--format", choices=["md", "json"], default="md")
    args = p.parse_args(argv)
    if args.command == "mcp":
        from .mcp import run_mcp_server

        return run_mcp_server(no_cache=args.no_cache)
    if args.command == "verify-bundle":
        from .bundle import verify_bundle_file

        res = verify_bundle_file(Path(args.bundle), check_docs=args.check_docs)
        if args.format == "json":
            print(
                json.dumps(
                    {
                        "valid": res.valid,
                        "schema": res.schema,
                        "bundle_sha256": res.bundle_sha256,
                        "expected_sha256": res.expected_sha256,
                        "documents_checked": res.documents_checked,
                        "errors": res.errors,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        elif res.valid:
            doc_note = f", {res.documents_checked} doc(s) verified" if args.check_docs else ""
            print(f"OK: {args.bundle} ({res.schema}, sha256:{(res.bundle_sha256 or '')[:16]}{doc_note})")
        else:
            for err in res.errors:
                print(f"ERROR: {err}", file=sys.stderr)
        return 0 if res.valid else 1

    changed_lines: dict[str, set[int]] | None = None
    base_dir: Path | None = None
    target_paths: list[str] = list(args.paths)

    if args.diff is not None:
        from .gitdiff import GitDiffError, collect_git_changed_lines

        base_ref = args.diff or None
        try:
            repo_root, raw_changed = collect_git_changed_lines(base_ref)
        except GitDiffError as exc:
            print(f"claimcite: {exc}", file=sys.stderr)
            return 2
        base_dir = repo_root
        changed_lines = {str(k): v for k, v in raw_changed.items()}
        if not target_paths:
            cwd = Path.cwd().resolve()
            for abs_p in sorted(raw_changed):
                if abs_p.suffix.lower() not in DOCUMENT_SUFFIXES or not abs_p.is_file():
                    continue
                try:
                    target_paths.append(str(abs_p.relative_to(cwd)))
                except ValueError:
                    target_paths.append(str(abs_p))
            if not target_paths:
                out = format_documents_report({}, fmt=args.format, lang=args.lang, several=False, base_dir=base_dir)
                if out:
                    print(out)
                if args.sarif_out:
                    sarif_text = format_documents_report({}, fmt="sarif", lang=args.lang, base_dir=base_dir)
                    Path(args.sarif_out).write_text(sarif_text + "\n", encoding="utf-8")
                return 0
    elif not target_paths:
        print(MISSING_PATHS[args.lang], file=sys.stderr)
        return 2

    texts: dict[str, str] = {}
    for given in target_paths:
        paths = documents(given)
        if not paths:
            print(NO_DOCUMENTS[args.lang].format(path=given), file=sys.stderr)
            return 2
        for path in paths:
            if changed_lines is not None and path != "-":
                resolved_p = str(Path(path).resolve(strict=False))
                if path not in changed_lines and resolved_p not in changed_lines:
                    continue
            try:
                texts[path] = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as e:
                reason = e.strerror if isinstance(e, OSError) and e.strerror else type(e).__name__
                print(CANNOT_READ[args.lang].format(path=path, reason=reason), file=sys.stderr)
                return 2

    if changed_lines is not None and not texts:
        out = format_documents_report({}, fmt=args.format, lang=args.lang, several=False, base_dir=base_dir)
        if out:
            print(out)
        if args.sarif_out:
            sarif_text = format_documents_report({}, fmt="sarif", lang=args.lang, base_dir=base_dir)
            Path(args.sarif_out).write_text(sarif_text + "\n", encoding="utf-8")
        return 0

    texts, bib_err = load_companion_bibs(texts, lang=args.lang)
    if bib_err is not None:
        print(bib_err, file=sys.stderr)
        return 2

    has_xerj_flags = any(
        (
            args.xerj_url is not None,
            args.xerj_api_key is not None,
            args.xerj_data_dir is not None,
            args.xerj_allow_remote,
            args.xerj_allow_insecure_http,
            args.xerj_strict_whitespace,
        )
    )
    if has_xerj_flags:
        xerj_cfg = xerj_config_from_env(
            url=args.xerj_url,
            api_key=args.xerj_api_key,
            data_dir=args.xerj_data_dir,
            allow_remote=True if args.xerj_allow_remote else None,
            allow_insecure_http=True if args.xerj_allow_insecure_http else None,
            strict_whitespace=True if args.xerj_strict_whitespace else None,
        )
        lookup = make_lookup(no_cache=args.no_cache, xerj_config=xerj_cfg)
    else:
        lookup = make_lookup(no_cache=args.no_cache)
    corpus_cfg = None
    if args.corpus_root is not None or args.corpus_strict_whitespace or "CLAIMCITE_CORPUS_ROOT" in os.environ:
        from .corpus import CorpusConfigError, corpus_config_from_env

        try:
            corpus_cfg = corpus_config_from_env(
                roots=args.corpus_root,
                strict_whitespace=True if args.corpus_strict_whitespace else None,
            )
        except CorpusConfigError as exc:
            print(f"claimcite: {exc}", file=sys.stderr)
            return 2

    verifiers = None
    if args.enable_plugin is not None or "CLAIMCITE_PLUGINS" in os.environ:
        from .verifiers import (
            VerifierPluginError,
            load_verifier_registry,
            parse_plugin_allowlist,
            plugins_from_env,
        )

        try:
            if args.enable_plugin is not None:
                allowlist: list[str] = []
                for item in args.enable_plugin:
                    allowlist.extend(parse_plugin_allowlist(item))
            else:
                allowlist = list(plugins_from_env())
            verifiers = load_verifier_registry(allowlist)
        except VerifierPluginError as exc:
            print(f"claimcite: {exc}", file=sys.stderr)
            return 2

    several = len(texts) > 1 or any(Path(g).is_dir() for g in target_paths if g != "-")
    results = check_documents(
        texts,
        lookup,
        web=not args.no_web,
        search=not args.no_search,
        changed_lines=changed_lines,
        corpus_config=corpus_cfg,
        verifiers=verifiers,
    )
    failed = any(f.status in FAIL_ON[args.fail_on] for findings in results.values() for f in findings)
    if args.format in ("json", "sarif", "agent", "github"):
        out = format_documents_report(
            results, fmt=args.format, lang=args.lang, several=several, base_dir=base_dir
        )
        if out:
            print(out)
    else:
        for path, findings in results.items():
            single = {path: findings}
            print(format_documents_report(single, fmt="md", lang=args.lang, several=several))
    if args.github_annotations:
        ann = format_documents_report(results, fmt="github", lang=args.lang, several=several, base_dir=base_dir)
        if ann:
            print(ann, file=sys.stderr)
    if args.sarif_out:
        sarif_text = format_documents_report(
            results, fmt="sarif", lang=args.lang, several=several, base_dir=base_dir
        )
        try:
            Path(args.sarif_out).write_text(sarif_text + "\n", encoding="utf-8")
        except OSError as exc:
            reason = exc.strerror if exc.strerror else type(exc).__name__
            print(f"claimcite: cannot write SARIF file {args.sarif_out}: {reason}", file=sys.stderr)
            return 2
    if args.bundle:
        from .bundle import dumps_bundle

        bundle_text = dumps_bundle(texts, results)
        try:
            Path(args.bundle).write_text(bundle_text + "\n", encoding="utf-8")
        except OSError as exc:
            reason = exc.strerror if exc.strerror else type(exc).__name__
            print(f"claimcite: cannot write bundle file {args.bundle}: {reason}", file=sys.stderr)
            return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
