#!/usr/bin/env bash
# Create a local virtualenv and install Python dependencies (macOS / Linux).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if ! command -v python3 >/dev/null 2>&1; then
  echo "install-deps: python3 not found. Install Python 3 and try again." >&2
  exit 1
fi

echo "install-deps: creating venv at $ROOT/.venv (if needed)…"
python3 -m venv "$ROOT/.venv"

echo "install-deps: upgrading pip and installing requirements…"
"$ROOT/.venv/bin/python" -m pip install --upgrade pip
"$ROOT/.venv/bin/pip" install -r "$ROOT/requirements.txt"

echo
echo "Done. Activate and run:"
echo "  source .venv/bin/activate"
echo "  python click_logger.py"
