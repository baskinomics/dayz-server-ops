#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME_ROOT="${DAYZ_RUNTIME_ROOT:-$HOME/.local/share/dayz-server}"
SYSTEMD_USER_DIR="$HOME/.config/systemd/user"
MISSION="dayzOffline.chernarusplus"

echo "==> [1/6] Installing minimal CachyOS/Arch dependencies"
if command -v pacman >/dev/null 2>&1; then
    sudo pacman -S --needed glibc lib32-glibc lib32-gcc-libs curl tar git python
else
    echo "    Skipping pacman (not on Arch/CachyOS)."
fi

echo "==> [2/6] Hardware topology & filesystem checks"
if command -v lscpu >/dev/null 2>&1; then
    echo "    Verify CCD1 physical core IDs for AllowedCPUs=8-11 in systemd/dayz-server.service:"
    lscpu -e=CPU,CORE,L3 || true
fi

mkdir -p "$RUNTIME_ROOT"/{steamcmd,workshop,server,profiles,backups}
mkdir -p "$RUNTIME_ROOT/server/mpmissions/$MISSION/storage_1"

if command -v findmnt >/dev/null 2>&1; then
    FS_TYPE="$(findmnt -n -o FSTYPE -T "$RUNTIME_ROOT" || echo unknown)"
    echo "    Filesystem for $RUNTIME_ROOT: $FS_TYPE"
    if [ "$FS_TYPE" = "btrfs" ] && command -v chattr >/dev/null 2>&1; then
        echo "    Applying chattr +C (nodatacow) to profiles/ and storage_1/"
        echo "    NOTE: When wiping persistence later, run 'rm -rf storage_1/*' (not 'rm -rf storage_1') to preserve +C."
        chattr +C "$RUNTIME_ROOT/profiles" "$RUNTIME_ROOT/server/mpmissions/$MISSION/storage_1" || true
    fi
fi

USER_CGROUP_CONTROLLERS="/sys/fs/cgroup/user.slice/user-$(id -u).slice/cgroup.controllers"
if [ -f "$USER_CGROUP_CONTROLLERS" ]; then
    if grep -qw cpuset "$USER_CGROUP_CONTROLLERS"; then
        echo "    cgroup v2 cpuset controller is delegated to user slice (AllowedCPUs=8-11 supported)."
    else
        echo "    cgroup v2 cpuset controller is NOT delegated to user slice."
        if command -v sudo >/dev/null 2>&1 && [ -d /etc/systemd/system ]; then
            echo "    Installing /etc/systemd/system/user@.service.d/delegate.conf for AllowedCPUs support..."
            sudo mkdir -p /etc/systemd/system/user@.service.d
            printf '[Service]\nDelegate=cpu cpuset io memory pids\n' | sudo tee /etc/systemd/system/user@.service.d/delegate.conf >/dev/null
            sudo systemctl daemon-reload
            echo "    Enabled user@.service delegation (takes effect on next login/reboot; start-server.sh also enforces taskset -c 8-11 immediately)."
        else
            echo "    Skipping user@.service delegation; start-server.sh enforces taskset -c 8-11 directly."
        fi
    fi
fi

echo "==> [3/6] Installing official Valve SteamCMD tarball"
if [ ! -x "$RUNTIME_ROOT/steamcmd/steamcmd.sh" ]; then
    curl -sqL "https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz" \
        | tar -xzf - -C "$RUNTIME_ROOT/steamcmd"
    "$RUNTIME_ROOT/steamcmd/steamcmd.sh" +quit
else
    echo "    SteamCMD already installed at $RUNTIME_ROOT/steamcmd"
fi

if [ -f "$RUNTIME_ROOT/steamcmd/linux64/steamclient.so" ]; then
    mkdir -p "$HOME/.steam/sdk64"
    ln -sf "$RUNTIME_ROOT/steamcmd/linux64/steamclient.so" "$HOME/.steam/sdk64/steamclient.so"
    echo "    Linked steamclient.so -> $HOME/.steam/sdk64/steamclient.so"
fi

echo "==> [4/6] Configuring ufw rules scoped to tailscale0"
if command -v ufw >/dev/null 2>&1; then
    sudo ufw allow in on tailscale0 to any port 2302:2305 proto udp
    sudo ufw allow in on tailscale0 to any port 27016 proto udp
    if ! sudo ufw status | grep -q "Status: active"; then
        echo "    WARNING: ufw is currently INACTIVE. DayZServer binds to 0.0.0.0 — enable ufw (e.g., verify SSH rules first, then 'sudo ufw enable') to keep DayZ ports off LAN/Wi-Fi."
    fi
else
    echo "    ufw not installed; open UDP 2302:2305 and 27016 on tailscale0 manually."
fi

if command -v tailscale >/dev/null 2>&1; then
    echo "    Jupiter Tailscale IPv4: $(tailscale ip -4 || echo unavailable)"
fi

echo "==> [5/6] Initializing secrets.env"
if [ ! -f "$RUNTIME_ROOT/secrets.env" ]; then
    cp "$REPO_ROOT/config/secrets.env.example" "$RUNTIME_ROOT/secrets.env"
    chmod 600 "$RUNTIME_ROOT/secrets.env"
    echo "    Created $RUNTIME_ROOT/secrets.env (chmod 600) — edit before running update-server."
else
    chmod 600 "$RUNTIME_ROOT/secrets.env"
    echo "    Existing $RUNTIME_ROOT/secrets.env preserved (ensured chmod 600)."
fi

echo "==> [6/6] Installing systemd --user units"
mkdir -p "$SYSTEMD_USER_DIR"
for unit in dayz-server.service dayz-backup.service dayz-backup.timer; do
    sed "s|@@REPO_ROOT@@|$REPO_ROOT|g" "$REPO_ROOT/systemd/$unit" > "$SYSTEMD_USER_DIR/$unit"
done

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload
    echo "    Reloaded systemd --user daemon."
    echo "    Start server on demand with: systemctl --user start dayz-server"
    echo "    Enable hourly backups with:  systemctl --user enable --now dayz-backup.timer"
fi

if command -v git >/dev/null 2>&1 && [ -d "$REPO_ROOT/.githooks" ]; then
    git -C "$REPO_ROOT" config core.hooksPath .githooks
    echo "    Configured git core.hooksPath -> .githooks (Conventional Commits hook active)."
fi

echo "Bootstrap complete."
