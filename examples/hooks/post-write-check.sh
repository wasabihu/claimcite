#!/usr/bin/env bash
# Zero-dependency PostToolUse hook for Claude Code / Cursor / Codex.
# Reads the tool-use JSON payload from stdin (never passed as argv, avoiding ARG_MAX);
# if the written file is a supported document (.md, .markdown, .txt, .bib, .tex),
# runs claimcite in fast agent mode (--no-web, 30-day WAL cache) and returns exit code 2
# to feed structured fixes back to the agent whenever citation errors are detected.
set -euo pipefail

file_path="$(python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)
inp = data.get("tool_input") or data.get("input") or {}
path = inp.get("file_path") or inp.get("path") or ""
if isinstance(path, str):
    print(path)
' 2>/dev/null || true)"

if [ -z "$file_path" ] || [ ! -f "$file_path" ]; then
  exit 0
fi

case "$file_path" in
  *.md|*.markdown|*.txt|*.bib|*.tex) ;;
  *) exit 0 ;;
esac

if command -v claimcite >/dev/null 2>&1; then
  cmd=(claimcite)
elif command -v uvx >/dev/null 2>&1; then
  cmd=(uvx claimcite)
else
  exit 0
fi

set +e
report="$("${cmd[@]}" check "$file_path" --no-web --format agent --fail-on error)"
rc=$?
set -e

if [ "$rc" -eq 1 ]; then
  printf '%s\n' "$report" >&2
  exit 2
fi
exit 0
