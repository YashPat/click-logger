#!/usr/bin/env bash
# Create a GitHub repo from this folder and push (after: gh auth login).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if ! command -v gh >/dev/null 2>&1; then
  echo "install: brew install gh" >&2
  exit 1
fi

if ! gh auth status >/dev/null 2>&1; then
  echo "Not logged into GitHub. Run this once in your terminal:" >&2
  echo "" >&2
  echo "  gh auth login" >&2
  echo "" >&2
  echo "Then run this script again." >&2
  exit 1
fi

if git remote get-url origin >/dev/null 2>&1; then
  echo "Remote origin already exists: $(git remote get-url origin)" >&2
  exit 1
fi

NAME="${1:-click-logger}"
VIS="${2:-public}"

if [[ "$VIS" != "public" && "$VIS" != "private" ]]; then
  echo "Usage: $0 [repo-name] [public|private]" >&2
  exit 1
fi

if [[ "$VIS" == "private" ]]; then
  gh repo create "$NAME" --private --source=. --remote=origin --push
else
  gh repo create "$NAME" --public --source=. --remote=origin --push
fi

echo "Done. Remote: $(git remote get-url origin)"
