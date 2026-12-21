#!/usr/bin/env bash
set -euo pipefail

RUNTIME_ROOT="${DAYZ_RUNTIME_ROOT:-$HOME/.local/share/dayz-server}"
STEAMCMD="$RUNTIME_ROOT/steamcmd/steamcmd.sh"
DAYZ_SERVER_APP_ID="223350"

if [ ! -x "$STEAMCMD" ]; then
    echo "Error: SteamCMD not found at $STEAMCMD. Run scripts/bootstrap-cachyos.sh first." >&2
    exit 1
fi

MODE="${1:-}"
case "$MODE" in
    server)
        if [ "$#" -ne 3 ]; then
            echo "Usage: $0 server <install_dir> <steam_user>" >&2
            exit 2
        fi
        INSTALL_DIR="$2"
        STEAM_USER="$3"
        exec "$STEAMCMD" \
            +force_install_dir "$INSTALL_DIR" \
            +login "$STEAM_USER" \
            +app_update "$DAYZ_SERVER_APP_ID" validate \
            +quit
        ;;
    runscript)
        if [ "$#" -ne 2 ]; then
            echo "Usage: $0 runscript <script_path>" >&2
            exit 2
        fi
        SCRIPT_PATH="$2"
        if [ ! -f "$SCRIPT_PATH" ]; then
            echo "Error: Runscript not found: $SCRIPT_PATH" >&2
            exit 1
        fi
        exec "$STEAMCMD" +runscript "$SCRIPT_PATH"
        ;;
    *)
        echo "Usage: $0 {server <install_dir> <steam_user>|runscript <script_path>}" >&2
        exit 2
        ;;
esac
