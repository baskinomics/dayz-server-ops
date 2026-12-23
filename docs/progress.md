# Implementation Progress Tracker

This document tracks milestone and manual-step progress for Jupiter (`dayz-server-ops`). It pairs with:

- **`python3 -m dayzctl status`** — live read-only host probe for automated checks (paths, `cpuset` delegation, `secrets.env` permissions/placeholders, SteamCMD, `systemd --user` units, `tailscale0` MTU, staged mods, backups).
- **[docs/implementation-plan.md](implementation-plan.md)** — architecture, hardware tuning, networking design, and full phase procedures.
- **[docs/decisions/README.md](decisions/README.md)** — MADR 4.0 architectural decision records.

## Summary

| Stage | Status | Next Action |
| :--- | :--- | :--- |
| **Repo Scaffold & Tooling** | Done | Maintain via Conventional Commits + `dayzctl validate`. |
| **Phase 1: CachyOS Host & Tailscale Prep** | Done | Ready for Phase 2 vanilla smoke test. |
| **Phase 2: Vanilla Smoke Test** | Local join passed | Optional remote Tailscale friend test (`100.122.119.29:2302`), or proceed to Phase 3 (TerjeMods). |
| **Phase 3: TerjeMods Hardcore PvE** | Not started | Confirm `NoPvP` role, build Workshop Collection, wipe `storage_1/*`, fetch mods & `capture-defaults`. |
| **Phase 4: Lifecycle & Backups** | Code ready | Enable `dayz-backup.timer`, verify CCD1 thread pinning & restore test after Phase 3. |

---

## Phase 1: CachyOS Host & Tailscale Prep

- [x] `[auto]` Core packages installed (`glibc`, `lib32-glibc`, `lib32-gcc-libs`, `curl`, `tar`, `git`, `python`)
- [x] `[auto]` 7950X3D topology verified via `lscpu -e=CPU,CORE,CACHE` (CCD0: CPUs `0-7,16-23`; CCD1: CPUs `8-15,24-31`)
- [x] `[auto]` `cpuset` cgroup v2 controller delegated to user slice (`cpuset cpu io memory pids`)
- [x] `[auto]` Runtime directories created under `~/.local/share/dayz-server/` (Btrfs confirmed; `chattr +C` applied to `profiles/` and `storage_1/`)
- [x] `[auto]` Official SteamCMD tarball installed and `~/.steam/sdk64/steamclient.so` symlinked
- [x] `[auto]` `systemd --user` units installed and reloaded (`dayz-server.service`, `dayz-backup.service`, `dayz-backup.timer`)
- [x] `[auto]` `config/server.toml` `tailscale_ipv4` updated (`100.122.119.29`, `tailscale0` MTU `1280`) & `docs/friend-setup-windows.md` re-rendered
- [x] `[human]` Edit `~/.local/share/dayz-server/secrets.env` (replace `STEAM_USER`, `ADMIN_PASSWORD`, `RCON_PASSWORD`; keep `chmod 600`)
- [x] `[human]` Ensure `ufw` rules allow UDP `2302:2305` and `27016` on `tailscale0` and verify `sudo ufw status` reports `Status: active`
- [x] `[human]` In Tailscale Admin Console: restrict `autogroup:shared` to `100.122.119.29` UDP `2302-2305, 27016` (narrowing default grant to `autogroup:member`) — share Jupiter via **Machines → `...` → Share...** when inviting friends

## Phase 2: Vanilla Smoke Test

- [x] `[auto]` Set `vanilla_mode = true` in `config/server.toml`
- [x] `[human]` Close desktop Steam client so SteamCMD does not kick your session
- [x] `[auto]` Run `python3 -m dayzctl update-server --no-restart` (installs AppID `223350` and caches Steam Guard token)
- [x] `[auto]` Run `python3 -m dayzctl sync`, start server, confirm `Loaded local 'steamclient.so' OK` and lowercase `beserver_x64.cfg`
- [x] `[auto]` Diff stock `cfggameplay.json` and `cfgeconomycore.xml` against `mission/overlays/`
- [x] `[human]` Connect locally via Proton (`127.0.0.1:2302`)
- [ ] `[human]` Have one remote friend connect via Tailscale IPv4 (`100.x.y.z:2302`); confirm `tailscale status` shows `direct` peer and BattlEye stays connected 5+ minutes

## Phase 3: TerjeMods Hardcore PvE & Tuning

- [ ] `[human]` Confirm `NoPvP` (`3716852438`) role on Steam Workshop (`server_only` vs `client_server`); update `config/mods.toml` if needed
- [ ] `[human]` Create Steam Workshop Collection for all `client_server` mods, set `workshop_collection_url` in `config/server.toml`, re-run `python3 -m dayzctl render-friend-guide`
- [ ] `[auto]` Stop server, wipe `storage_1/*` (keep `storage_1/` dir for Btrfs `+C`), set `vanilla_mode = false`
- [ ] `[human]` Close desktop Steam, run `python3 -m dayzctl update-mods`
- [ ] `[auto]` Boot once so mods generate defaults, confirm `-mod=mods/@slug` loads cleanly on Linux, stop, run `python3 -m dayzctl capture-defaults`
- [ ] `[human]` Tune `mission/profiles/TerjeSettings/` (`StartScreen.SoulsEnabled = false;`, `StartScreen.OnActiveGodMode = false;`, radiation zones), `NoPvPConfig.json`, and `PermissionsFramework/` (COT Steam64 ID)
- [ ] `[auto]` Run `python3 -m dayzctl sync` and `python3 -m dayzctl validate --runtime`
- [ ] `[human]` Verify in-game: 1PP/no crosshair/dark nights, `TerjeSkills` persistence, `TerjeMedicine` loot, and PvE friendly-fire blocking

## Phase 4: `systemd --user`, CCD1 Pinning & Backups

- [x] `[auto]` Confirm `DayZServer` threads stay pinned to CCD1 (`ps -Lo pid,psr,ni,comm -p <pid>` shows `8-11`; note process renames `comm` to `enfMain`)
- [ ] `[auto]` Enable hourly backups (`systemctl --user enable --now dayz-backup.timer`) and verify `--if-running` skips when stopped
- [ ] `[auto]` Verify graceful `SIGINT` shutdown flush in `.RPT` log and restore-test a `dayz-backup-*.tar.gz` archive (SQLite `PRAGMA integrity_check`)

---

## Rollout Log

| Date | Phase | Milestone / Host Observation |
| :--- | :--- | :--- |
| 2026-12-22 | Scaffold | Completed `dayzctl`, scripts, `systemd` units, TerjeMods CE overlays, MADR 4.0 ADRs (`0000`–`0004`), Conventional Commits hook, and 21 unit tests. |
| 2026-12-22 | Phase 1 | Verified Jupiter packages (`glibc`, `lib32-glibc`, `lib32-gcc-libs`, `curl`, `tar`, `git`, `python 3.14.10`), 7950X3D topology via `lscpu -e=CPU,CORE,CACHE` (CCD0 `0-7,16-23`, CCD1 `8-15,24-31`), and `cpuset` delegation already active. |
| 2026-12-22 | Phase 1 | Ran `NONINTERACTIVE=1 bash scripts/bootstrap-cachyos.sh`: Btrfs detected (`chattr +C` applied to `profiles/` and `storage_1/`), SteamCMD bootstrapped + `steamclient.so` symlinked, `secrets.env` created (`chmod 600`), `systemd --user` units installed/reloaded, `tailscale0` confirmed (`100.122.119.29`, `mtu 1280`), `docs/friend-setup-windows.md` re-rendered. `dayzctl status`: Phase 1 at 7/8 `[PASS]` (only `secrets.env` placeholders remain, plus manual `sudo ufw` and Tailscale Admin Console steps). |
| 2026-12-22 | Phase 1 | Configured `secrets.env` (`dayzctl status` Phase 1 now `8/8 [PASS]`) and enabled `ufw` rules (`2302:2305/udp` and `27016/udp` allowed on `tailscale0`, `Status: active`). Note: `22` and `8001/tcp` are allowed from `Anywhere` in `ufw`, so the Tailscale `autogroup:shared` grant is essential to block friends from those ports. |
| 2026-12-22 | Phase 1 | Updated Tailscale Admin Console ACL grants (`autogroup:member` for tailnet access, `autogroup:shared` restricted to `100.122.119.29` UDP `2302-2305, 27016`). **Phase 1 complete.** |
| 2026-12-22 | Phase 2 | Enabled `vanilla_mode = true` in `config/server.toml` and verified `dayzctl validate --runtime`. Awaiting interactive `update-server --no-restart`. |
| 2026-12-22 | Phase 2 | Installed AppID `223350` (DayZ `1.30.164484.93`, Steam Guard token cached), reconciled stock v123 `cfggameplay.json` (plus `WeaponObstructionData`, `VehicleData`, `BaseBuildingData` fields) and `cfgeconomycore.xml` (`MotorbikeScript`, `HouseDestructible`). Started `dayz-server.service` (`dayzctl status`: Phase 2 `3/3 [PASS]`). Confirmed `Loaded local 'steamclient.so' OK`, `BattlEye Server: Initialized (v1.220)`, lowercase `beserver_x64.cfg` renamed to `beserver_x64_active_*.cfg`, UDP sockets `2302/2304/27016` (`0.0.0.0`) + `2306` (`127.0.0.1`), and all 30 threads pinned strictly to CCD1 (`8-11`). Fixed `is_server_running()` in `dayzctl/renderer.py` to use `pgrep -f` because DayZServer renames `comm` to `enfMain`. |
| 2026-12-22 | Phase 2 | Local Proton join succeeded via `-connect=127.0.0.1 -port=2302` (Launcher `Servers → Direct Connect` relies on Steam `ServerBrowser.Service` and fails on private IPs). COSMIC Wayland mouse-look fixed with `gamescope --force-grab-cursor`; client can also be pinned to CCD0 via `taskset -c 0-7,16-23`. |
