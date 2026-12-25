#!/usr/bin/env bash
# Run all automated acceptance groups against disposable databases.
# No production DB writes, credentials, migrations, commits or pushes.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${IPMCS_TEST_PYTHON:-$ROOT/backend/.venv/bin/python}"
if [[ ! -x "$PYTHON_BIN" && -z "${IPMCS_TEST_PYTHON:-}" && -n "${VIRTUAL_ENV:-}" ]]; then
    PYTHON_BIN="$VIRTUAL_ENV/bin/python"
fi
if [[ ! -x "$PYTHON_BIN" ]] && ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    echo "Backend Python not found: $PYTHON_BIN" >&2
    echo "Activate the backend venv or set IPMCS_TEST_PYTHON to its Python executable." >&2
    exit 1
fi

cd "$ROOT"
echo "=== IPMCS release verification ==="
echo "Test Python: $PYTHON_BIN"
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git -c core.whitespace=cr-at-eol diff --check
    git -c core.whitespace=cr-at-eol diff --cached --check
fi

for suite in test_api_regression.py test_authentication.py test_project_access.py test_release_workflow.py; do
    echo "=== $suite ==="
    IPMCS_SECURE_COOKIE=0 IPMCS_ALLOWED_ORIGINS="" "$PYTHON_BIN" "$ROOT/backend/tests/$suite"
done

echo "=== Frontend unit tests ==="
npm --prefix "$ROOT/frontend" test
echo "=== Frontend lint ==="
npm --prefix "$ROOT/frontend" run lint
echo "=== Production build ==="
npm --prefix "$ROOT/frontend" run build

echo "ALL AUTOMATED RELEASE CHECKS PASSED"
echo "Test DBs were disposable. Actual installation check: python backend/database_admin.py status"
