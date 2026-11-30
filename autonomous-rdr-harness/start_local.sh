#!/usr/bin/env bash

set -euo pipefail

HARNESS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HARNESS_ROOT/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-$REPO_ROOT/.venv/bin/python}"
STREAMLIT_BIN="${STREAMLIT_BIN:-$REPO_ROOT/.venv/bin/streamlit}"
RDR_PORT="${RDR_PORT:-8765}"
UI_PORT="${UI_PORT:-8501}"

if [[ ! -x "$PYTHON_BIN" ]]; then
  echo "Python environment not found: $PYTHON_BIN" >&2
  echo "Create it with: python3 -m venv $REPO_ROOT/.venv" >&2
  exit 1
fi

if [[ ! -x "$STREAMLIT_BIN" ]]; then
  echo "Streamlit not found: $STREAMLIT_BIN" >&2
  echo "Install dependencies with: $PYTHON_BIN -m pip install -r $HARNESS_ROOT/requirements.txt" >&2
  exit 1
fi

# Load local configuration without printing secrets.
if [[ -f "$REPO_ROOT/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$REPO_ROOT/.env"
  set +a
fi

TEST_ROOT="$(mktemp -d /private/tmp/rdr-local-flow.XXXXXX)"
RDR_SERVER_PID=""

cleanup() {
  if [[ -n "$RDR_SERVER_PID" ]] && kill -0 "$RDR_SERVER_PID" 2>/dev/null; then
    kill "$RDR_SERVER_PID" 2>/dev/null || true
    wait "$RDR_SERVER_PID" 2>/dev/null || true
  fi
  rm -rf "$TEST_ROOT"
}

trap cleanup EXIT INT TERM

mkdir -p \
  "$TEST_ROOT/web" \
  "$TEST_ROOT/autonomous-rdr-harness/data/grid_data"

cp "$REPO_ROOT/web/index.html" "$REPO_ROOT/web/app.js" "$REPO_ROOT/web/styles.css" "$TEST_ROOT/web/"
cp "$HARNESS_ROOT/data/grid_data/rdr_grid_static_data.json" \
  "$TEST_ROOT/autonomous-rdr-harness/data/grid_data/"

echo "Starting RDR dashboard on http://localhost:$RDR_PORT/web/"
(
  cd "$TEST_ROOT"
  exec "$PYTHON_BIN" -m http.server "$RDR_PORT" --bind 127.0.0.1
) &
RDR_SERVER_PID=$!

for _ in {1..30}; do
  if "$PYTHON_BIN" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:$RDR_PORT/web/', timeout=1)" >/dev/null 2>&1; then
    break
  fi
  sleep 0.2
done

export RDR_APP_URL="${RDR_APP_URL:-http://localhost:$RDR_PORT/web/}"
export RDR_BROWSER_EMAIL="${RDR_BROWSER_EMAIL:-support@rdr.company.com}"
export RDR_BROWSER_PASSWORD="${RDR_BROWSER_PASSWORD:-RDR-Support-2026!}"
export PYTHONPATH="$HARNESS_ROOT${PYTHONPATH:+:$PYTHONPATH}"

echo "Starting Streamlit Layer 2 UI on http://localhost:$UI_PORT"
echo "Use the Run Investigation page to select INC-001 through INC-012."
echo "Press Ctrl+C to stop both services."

cd "$HARNESS_ROOT"
exec "$STREAMLIT_BIN" run streamlit_app.py \
  --server.address 127.0.0.1 \
  --server.port "$UI_PORT"
