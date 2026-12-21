#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME_ROOT="${DAYZ_RUNTIME_ROOT:-$HOME/.local/share/dayz-server}"
SERVER_DIR="$RUNTIME_ROOT/server"

if [ ! -x "$SERVER_DIR/DayZServer" ]; then
    echo "Error: DayZServer binary not found or not executable at $SERVER_DIR/DayZServer" >&2
    exit 1
fi

ARGS=()
while IFS= read -r -d '' arg; do
    ARGS+=("$arg")
done < <(PYTHONPATH="$REPO_ROOT" python3 -m dayzctl server-args --nul)

cd "$SERVER_DIR"
exec ./DayZServer "${ARGS[@]}"
