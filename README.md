# dayz-server-ops

Version-controlled, minimal-dependency configuration management for a **hardcore PvE** DayZ Standalone dedicated server (**Chernarus**, `dayzOffline.chernarusplus`) inspired by IntenZ without PvP, powered by **TerjeMods**.

Designed for co-hosting on **Jupiter** (CachyOS, AMD Ryzen 9 7950X3D, 64 GB DDR5, Tailscale Node Sharing), using only Python 3.11+ stdlib (`dayzctl`), Bash, `git`, `systemd --user`, and Valve's SteamCMD tarball.

See [docs/implementation-plan.md](docs/implementation-plan.md) for the full architecture, hardware tuning, Tailscale networking design, and phased rollout checklist, [docs/progress.md](docs/progress.md) for live rollout tracking, and [docs/decisions/README.md](docs/decisions/README.md) for **MADR 4.0** architectural decision records.

## Architecture Highlights

- **7950X3D CCD Isolation:** `systemd/dayz-server.service` sets `AllowedCPUs=8-11` (with `user@.service` `cpuset` delegation configured by `bootstrap-cachyos.sh`) and `scripts/start-server.sh` wraps `./DayZServer` with `taskset -c 8-11` (`-cpuCount=4`, `-limitFPS=100`, `Nice=0`), leaving CCD0 (3D V-Cache) free for the local Proton DayZ client.
- **No Router Port-Forwarding Required:** Friends connect over encrypted **Tailscale Node Sharing** (`tailscale0`, UDP `2302:2305` and `27016`), while you connect locally via `127.0.0.1:2302`. See [docs/friend-setup-windows.md](docs/friend-setup-windows.md), the interactive visual guide [docs/friend-setup-windows.html](docs/friend-setup-windows.html), and the quick-share infographic [docs/friend-setup-windows.png](docs/friend-setup-windows.png).
- **Zero-Dependency `dayzctl`:** Validates mod load order & dependency graph, stages mods with reflink/hardlink + bottom-up lowercasing, syncs & prunes `.bikey` signatures (protecting `dayz.bikey`), validates XML/JSON overlays, guards against accidental desktop Steam session kicks, and takes SQLite-safe persistence backups (`sqlite3.Connection.backup()`).
- **Upstream TerjeMods CE Overlays:** The 7 official Terje Central Economy XML files are included verbatim in `mission/overlays/custom/` and registered via `mission/overlays/cfgeconomycore.xml`.
- **MADR 4.0 Decision Log:** Durable architectural decisions are tracked under [docs/decisions/](docs/decisions/README.md) and checked by `dayzctl validate`.

## Mod Stack & Load Order

Load order is strictly enforced by `python3 -m dayzctl validate` (matching upstream `TerjeMods/WIKI/en/Install/README.md`):

1. `@cf` (`1559212036`) — Community Framework
2. `@community-online-tools` (`1564026768`) — Admin tooling (COT)
3. `@terje-core` (`3649957186`) — Mandatory Terje base
4. `@terje-compatibility-cot` (`3649959707`) — COT ↔ Terje bridge
5. `@terje-medicine` (`3649957536`) — Advanced medical, diseases, surgery, sleep/fatigue
6. `@terje-skills` (`3649958397`) — Skills & perks progression
7. `@terje-radiation` (`3649958757`) — Radiation zones & hazards
8. `@terje-startscreen` (`3649959402`) — Character creation & respawn UI
9. `@nopvp` (`3716852438`) — Map-wide PvE player-damage blocker (`server_only` — verify `-serverMod` vs `-mod` on Workshop page before first modded boot)

## `dayzctl` Command Reference

```bash
python3 -m dayzctl validate [--runtime] [--vanilla]         # Validate TOML, mod order/requires, XML, JSON, ADRs
python3 -m dayzctl adr list                                 # List MADR 4.0 records under docs/decisions/
python3 -m dayzctl adr new "Short decision title"           # Scaffold next numbered ADR and refresh index
python3 -m dayzctl adr index                                # Rebuild docs/decisions/README.md index table
python3 -m dayzctl check-commit <file | -m "msg">           # Validate Conventional Commits v1.0.0 message
python3 -m dayzctl status                                   # Show live host readiness and Phase 1-4 status
python3 -m dayzctl update-mods [--force]                    # Guard desktop Steam -> batch SteamCMD 221100 -> sync
python3 -m dayzctl update-server [--force] [--no-restart]   # Backup -> stop -> SteamCMD 223350 -> sync & keys -> validate -> start
python3 -m dayzctl sync [--vanilla] [--skip-mods] [--no-backup] [--force]
                                                            # Backup -> stage mods, sync keys, render configs, deploy overlays
python3 -m dayzctl render [--force]                         # Render serverDZ.cfg and beserver_x64.cfg only
python3 -m dayzctl capture-defaults                         # Pull runtime TerjeSettings/NoPvP/PermissionsFramework into Git
python3 -m dayzctl backup [--if-running]                    # Safe SQLite snapshot of storage_1/ + profiles/ with pruning
python3 -m dayzctl server-args [--nul] [--vanilla]          # Print DayZServer launch flags
python3 -m dayzctl client-args [--host <ip> | --remote] [--mode proton|slug] [--vanilla]
                                                            # Print matching client launch flags (default Proton Z:/ + 127.0.0.1)
python3 -m dayzctl render-friend-guide                      # Render docs/friend-setup-windows.{md,html} from config
```

## Bootstrap Workflow on Jupiter (CachyOS)

1. **Run the host bootstrap script:**
   ```bash
   ./scripts/bootstrap-cachyos.sh
   ```
   Installs core packages, checks 7950X3D topology (`lscpu -e=CPU,CORE,CACHE`) and filesystem type, installs SteamCMD tarball into `~/.local/share/dayz-server/steamcmd`, sets up `ufw` rules scoped to `tailscale0`, creates `secrets.env` (`chmod 600`), and installs `systemd --user` units.
2. **Edit secrets & config:**
   - Fill in `~/.local/share/dayz-server/secrets.env` (Steam username, admin/RCon passwords; `COT_ADMIN_STEAM64_IDS` is reference-only — COT roles are edited in `mission/profiles/PermissionsFramework/` after `capture-defaults`).
   - Update `tailscale_ipv4` and `workshop_collection_url` in `config/server.toml`, then run `python3 -m dayzctl render-friend-guide`.
   - Confirm CCD1 physical core IDs match `AllowedCPUs=8-11` in `systemd/dayz-server.service` and `DAYZ_CPU_AFFINITY` in `scripts/start-server.sh`.
3. **Install DayZ Dedicated Server (AppID `223350`):**
   Set `vanilla_mode = true` in `config/server.toml`, close the desktop Steam client first (so SteamCMD does not disconnect it), then run:
   ```bash
   python3 -m dayzctl update-server --no-restart
   ```
   *(This also caches your Steam Guard token for Phase 3's batched `+runscript` Workshop fetch.)*
4. **Vanilla Smoke Test (Local + Remote Friend):**
   Run `python3 -m dayzctl sync`, start the server, and test vanilla startup/connectivity over `127.0.0.1:2302` and Jupiter's Tailscale IPv4 (`100.x.y.z:2302`), confirming `Loaded local 'steamclient.so' OK`, direct P2P via `tailscale status`, stable BattlEye, and diffing stock `cfggameplay.json`/`cfgeconomycore.xml` against `mission/overlays/`.
5. **Switch Off Vanilla Mode & Wipe `storage_1/*` Before First `TerjeCore` Boot:**
   > **Important:** Adding or removing `TerjeCore` on an existing character database corrupts `players.db`. Always wipe the **contents** of `storage_1/` (not the directory itself, so Btrfs `chattr +C` persists) before switching from vanilla to TerjeMods:
   ```bash
   systemctl --user stop dayz-server
   rm -rf ~/.local/share/dayz-server/server/mpmissions/dayzOffline.chernarusplus/storage_1/*
   ```
   Then set `vanilla_mode = false` in `config/server.toml`.
6. **Fetch Mods, Capture Upstream Defaults & Tune:**
   ```bash
   # Close desktop Steam first
   python3 -m dayzctl update-mods
   systemctl --user start dayz-server
   # Wait for initial boot so TerjeMods, COT, and NoPvP write default configs
   systemctl --user stop dayz-server
   python3 -m dayzctl capture-defaults
   ```
   Review and commit the captured defaults after configuring:
   - `mission/profiles/TerjeSettings/StartScreen.cfg`: keep `StartScreen.OnActiveGodMode = false;` (for COT compatibility) and set `StartScreen.SoulsEnabled = false;` (for strict PvE).
   - `mission/profiles/NoPvP/NoPvPConfig.json`: verify exact upstream keys generated by the mod.
   - `mission/profiles/PermissionsFramework/`: add your Steam64 ID for COT admin permissions.
   Then re-run `python3 -m dayzctl sync` and start the server.

## Commit Conventions

This repository follows **[Conventional Commits v1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)**:

```text
<type>[(<scope>)][!]: <description>

[optional body]

[optional footer(s)]
```

- **Allowed types:** `feat`, `fix`, `build`, `chore`, `ci`, `docs`, `perf`, `refactor`, `revert`, `style`, `test`
- **Common scopes:** `dayzctl`, `mods`, `mission`, `systemd`, `scripts`, `config`, `docs`, `adr`
- **Local hook activation:** `scripts/bootstrap-cachyos.sh` enables it automatically; on another machine run:
  ```bash
  git config core.hooksPath .githooks
  ```

## Attribution & License Notes

This repository integrates Central Economy XML definitions and configuration references from **[TerjeMods](https://github.com/TerjeBruoygard/TerjeMods)** by **Terje Bruøygard**, licensed under **Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)** — personal and non-commercial use only.
