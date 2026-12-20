#!/usr/bin/env bash

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1

FAILED=0

run_check() {
    local title="$1"
    shift

    printf '\n\n===== %s =====\n' "$title"

    if "$@"; then
        printf '\n[PASS] %s\n' "$title"
    else
        printf '\n[FAIL] %s\n' "$title"
        FAILED=1
    fi
}

printf '%s\n' "IPMCS Project Diagnostic"
printf '%s\n' "Project: $ROOT"

printf '\n===== GIT STATUS =====\n'
git status --short --branch

printf '\n===== CHANGE SUMMARY =====\n'
git diff --stat

run_check "Git diff whitespace check" git diff --check

if [ -d frontend/node_modules ]; then
    run_check "Frontend lint" npm --prefix frontend run lint
    run_check "Frontend production build" npm --prefix frontend run build
else
    printf '\n[SKIP] Frontend checks: frontend/node_modules not found.\n'
fi

if command -v python3 >/dev/null 2>&1; then
    run_check "Backend Python syntax" \
        python3 -m compileall -q backend \
        -x '/(backups|__pycache__|\.venv|venv)/'
else
    printf '\n[SKIP] Python 3 is not available.\n'
fi

printf '\n\n===== FINAL SUMMARY =====\n'

if [ "$FAILED" -eq 0 ]; then
    printf '%s\n' "No failures were reported by the checks that ran."
else
    printf '%s\n' "One or more checks failed. Review the output above."
fi

printf '\n%s\n' "No files were staged, committed, or pushed."
printf '%s\n' "Backup files were not intentionally added to Git."

exit "$FAILED"
