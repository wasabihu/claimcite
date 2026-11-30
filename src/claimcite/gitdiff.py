"""Git diff line-level scoping for CLI incremental citation checks.

Never exposed via MCP: subprocess invocation is strictly CLI-only, uses ``shell=False``,
disables ``core.quotepath`` for Unicode paths, and rejects option-like refs (starting with ``-``).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .workspace import DOCUMENT_SUFFIXES

_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_MAX_REF_LEN = 256


class GitDiffError(ValueError):
    """Raised when git diff scoping cannot be computed safely."""


def validate_git_ref(ref: str) -> str:
    """Reject empty, control-char, whitespace, or flag-like git refs."""
    cleaned = ref.strip()
    if not cleaned or len(cleaned) > _MAX_REF_LEN:
        raise GitDiffError(f"invalid git ref: {ref!r}")
    if cleaned.startswith("-"):
        raise GitDiffError(f"git ref must not start with '-': {ref!r}")
    if any(ord(ch) < 32 or ch == "\x7f" or ch.isspace() for ch in cleaned):
        raise GitDiffError(f"git ref contains illegal characters: {ref!r}")
    return cleaned


def _run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", "-c", "core.quotepath=false", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            shell=False,
        )
    except OSError as exc:
        raise GitDiffError(f"failed to run git: {exc}") from exc


def parse_unified_diff(diff_text: str, repo_root: Path) -> dict[Path, set[int]]:
    """Parse ``git diff -U0`` output into ``{absolute_path: {1-based changed line numbers}}``."""
    changed: dict[Path, set[int]] = {}
    current_path: Path | None = None

    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            target = line[4:].strip()
            if target == "/dev/null":
                current_path = None
                continue
            target = target.removeprefix("b/")
            current_path = (repo_root / target).resolve(strict=False)
            changed.setdefault(current_path, set())
            continue
        if current_path is None:
            continue
        if m := _HUNK_RE.match(line):
            start = int(m.group(1))
            count = 1 if m.group(2) is None else int(m.group(2))
            if count > 0:
                changed[current_path].update(range(start, start + count))
    return changed


def collect_git_changed_lines(
    base_ref: str | None = None,
    *,
    cwd: Path | None = None,
    include_untracked: bool = True,
) -> tuple[Path, dict[Path, set[int]]]:
    """Return ``(repo_root, {resolved_path: {changed_line_numbers}})``."""
    work_dir = (cwd or Path.cwd()).resolve()
    top = _run_git(["rev-parse", "--show-toplevel"], work_dir)
    if top.returncode != 0 or not top.stdout.strip():
        raise GitDiffError("not inside a git repository")
    repo_root = Path(top.stdout.strip()).resolve()

    diff_target: list[str]
    if base_ref is not None:
        ref = validate_git_ref(base_ref)
        if ".." in ref:
            diff_target = [ref]
        else:
            # Prefer merge-base against HEAD so PR checks ignore unrelated upstream changes.
            mb = _run_git(["merge-base", ref, "HEAD"], repo_root)
            if mb.returncode == 0 and mb.stdout.strip():
                diff_target = [mb.stdout.strip()]
            else:
                diff_target = [ref]
        diff_res = _run_git(
            ["diff", "--unified=0", "--no-color", "--diff-filter=AM", *diff_target, "--"],
            repo_root,
        )
        if diff_res.returncode != 0:
            msg = (diff_res.stderr or diff_res.stdout).strip() or f"unknown git ref: {ref}"
            raise GitDiffError(msg)
        changed = parse_unified_diff(diff_res.stdout, repo_root)
    else:
        head_ok = _run_git(["rev-parse", "--verify", "HEAD"], repo_root).returncode == 0
        if head_ok:
            diff_res = _run_git(
                ["diff", "HEAD", "--unified=0", "--no-color", "--diff-filter=AM", "--"],
                repo_root,
            )
            if diff_res.returncode != 0:
                raise GitDiffError((diff_res.stderr or "git diff HEAD failed").strip())
            changed = parse_unified_diff(diff_res.stdout, repo_root)
        else:
            diff_res = _run_git(
                ["diff", "--cached", "--unified=0", "--no-color", "--diff-filter=AM", "--"],
                repo_root,
            )
            changed = parse_unified_diff(diff_res.stdout, repo_root) if diff_res.returncode == 0 else {}

    if include_untracked:
        ut = _run_git(["ls-files", "--others", "--exclude-standard"], repo_root)
        if ut.returncode == 0:
            for rel in ut.stdout.splitlines():
                rel = rel.strip()
                if not rel:
                    continue
                p = (repo_root / rel).resolve(strict=False)
                if p.suffix.lower() not in DOCUMENT_SUFFIXES or not p.is_file():
                    continue
                try:
                    line_count = len(p.read_text(encoding="utf-8").splitlines())
                except (OSError, UnicodeDecodeError):
                    continue
                changed[p] = set(range(1, max(line_count, 1) + 1))

    # Drop entries with zero added/modified lines (e.g. pure deletion hunks).
    non_empty = {p: lines for p, lines in changed.items() if lines}
    return repo_root, non_empty
