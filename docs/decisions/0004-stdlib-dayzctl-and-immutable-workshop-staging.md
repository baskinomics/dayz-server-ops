---
status: "accepted"
date: 2026-12-22
decision-makers: repository maintainer
consulted: ""
informed: ""
---

# Use stdlib dayzctl and immutable Workshop staging

## Context and Problem Statement

Running modded `DayZServer` on Linux introduces recurring operational hazards: mixed-case Workshop mod filenames break Linux lookups, mutating SteamCMD's Workshop cache causes validation churn, SteamCMD logins kick an active desktop Steam session, stale `.bikey` files linger (or `dayz.bikey` gets deleted), and tarring a live SQLite `players.db` risks torn backups. What tooling and staging architecture should manage this repository?

## Decision Drivers

* Zero third-party Python dependencies (Python 3.11+ stdlib only, using built-in `tomllib` and `sqlite3`)
* Strict source non-mutation — never lowercase or modify raw SteamCMD Workshop downloads
* Single source of truth (`config/mods.toml` + `config/server.toml`) with explicit update control
* Safe automated backups and repeatable validation before server startup

## Considered Options

* Stdlib `dayzctl` package + Bash + official SteamCMD tarball + reflink/hardlink staging
* Third-party server managers (LinuxGSM, Pterodactyl, or Docker wrappers)
* Direct symlinks from `server/mods/@slug` into SteamCMD Workshop folders
* Desktop Steam client Workshop cache (`source = "steam_client"`) as primary source

## Decision Outcome

Chosen option: "Stdlib `dayzctl` package + Bash + official SteamCMD tarball + reflink/hardlink staging", because it gives full deterministic control with minimal dependencies: `dayzctl` guards against desktop Steam session kicks (`pgrep -x steam`), stages mods via `--reflink=auto` (or hardlink/copy) before bottom-up lowercasing, tracks managed `.bikey` files in `.managed_keys.json` while protecting `dayz.bikey`, validates XML/JSON/ADRs/signatures before boot, and snapshots live SQLite `.db` files via `sqlite3.Connection.backup()`.

### Consequences

* Good, because zero `pip`/container runtime overhead and full unit-test coverage via stdlib `unittest`.
* Good, because raw Workshop downloads stay untouched, removed mods cleanly prune their `.bikey`, and live hourly backups remain SQLite-consistent (skipping idle runs via `--if-running`).
* Bad, because we own and maintain a small amount of custom Python/Bash code instead of delegating to an external panel.
* Bad, because `source = "steamcmd"` uses an authenticated Steam account and can kick an active desktop Steam session if overridden with `--force` (and requires one cached login token before `+runscript` Workshop fetches).

### Confirmation

Confirmed via `python3 -m unittest discover -s tests -v`, `python3 -m dayzctl validate --runtime`, and checking that timestamps/casing under `runtime/workshop/steamapps/workshop/content/221100/` remain unchanged after `dayzctl sync`.

## Pros and Cons of the Options

### Stdlib `dayzctl` package + Bash + official SteamCMD tarball + reflink/hardlink staging

* Good, because minimal, inspectable, version-controlled, and tailored directly to Btrfs reflinks, CCD1 pinning, and TerjeMods workflows.
* Bad, because bespoke tooling rather than an off-the-shelf community panel.

### Third-party server managers (LinuxGSM, Pterodactyl, or Docker wrappers)

* Good, because prebuilt community scripts or web UIs.
* Bad, because heavier operational footprint, less transparent interaction with `systemd --user` CCD1 pinning, and awkward customization for `TerjeSettings/` + `capture-defaults`.

### Direct symlinks from `server/mods/@slug` into SteamCMD Workshop folders

* Good, because zero extra metadata or staging step.
* Bad, because Linux case-sensitivity still forces lowercasing the target directory directly, mutating SteamCMD's cache and causing SteamCMD `validate` to re-download or revert casing.

### Desktop Steam client Workshop cache (`source = "steam_client"`) as primary source

* Good, because avoids closing the desktop Steam client to update mods.
* Bad, because couples server state to whatever the desktop client auto-updates. Retained as an optional `config/server.toml` toggle only.

## More Information

* `dayzctl/mods.py`
* `dayzctl/steam.py`
* `dayzctl/backup.py`
* `dayzctl/adr.py`
* `tests/test_dayzctl.py`
