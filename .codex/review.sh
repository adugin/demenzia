#!/bin/sh
# Advisory only. Never echo the Stop payload, diffs or private paths.
set -eu
check() {
    git diff --check || return 1
    git diff --cached --check || return 1
    ignored=$(git ls-files --cached --ignored --exclude-from=.gitignore) || return 1
    test -z "$ignored" || return 1
    for ruff in .venv/bin/ruff .venv/Scripts/ruff.exe; do
        if [ -x "$ruff" ]; then
            "$ruff" check --no-cache . || return 1
            "$ruff" format --check --no-cache . || return 1
            break
        fi
    done
}
if ! check </dev/null >/dev/null 2>&1; then
    printf '%s\n' '{"systemMessage":"DemenziaVPN. Check whitespace, ignored files in the Git index and Ruff diagnostics. See docs/QUALITY.md."}'
fi
