# DayZ Standalone Dedicated Server Implementation Plan (Jupiter / CachyOS)

> [!IMPORTANT]
> **Handoff Status (MacBook Pro → Jupiter):** Repository scaffolding (`dayzctl/`, `scripts/`, `templates/`, `systemd/`, `config/`, the 7 upstream TerjeMods CE XML overlays under `mission/overlays/custom/`, `docs/friend-setup-windows.md`, and `tests/test_dayzctl.py`) is **complete and reviewed**.
>
> When resuming on **Jupiter**, do **not** recreate the scaffold — start at **Phase 1**:
> 1. Run `./scripts/bootstrap-cachyos.sh` (verifies `ufw` status, Btrfs `chattr +C`, and `user@.service` `cpuset` delegation)
> 2. Fill in `~/.local/share/dayz-server/secrets.env` and `config/server.toml` (`tailscale_ipv4`, `workshop_collection_url`), then run `python3 -m dayzctl render-friend-guide`
> 3. Run the **Phase 2** vanilla smoke test with `vanilla_mode = true` in `config/server.toml` (local `127.0.0.1:2302` + one remote Tailscale friend)
> 4. Set `vanilla_mode = false`, wipe `storage_1/*` (preserving the directory so Btrfs `chattr +C` stays intact), verify `NoPvP` (`3716852438`) role on Workshop, run `python3 -m dayzctl update-mods`, boot once, then run `python3 -m dayzctl capture-defaults`

This plan outlines a version-controlled, minimal-dependency **hardcore PvE survival** DayZ Standalone dedicated server (inspired by **IntenZ** without PvP) built around the **[TerjeMods](https://github.com/TerjeBruoygard/TerjeMods)** suite and tailored to **Jupiter** (preferring **CachyOS**, with a Windows fallback only if a hard Windows-only mod requirement arises). It preserves your **Python modules + shell scripts + SteamCMD** workflow using only the Python standard library (`python >= 3.11`), Bash, `git`, `systemd`, SteamCMD, and your existing **Tailscale** setup for remote friend access without needing FiOS router access.

---

## 1. Platform, Hardware Tuning & Networking Strategy

### Jupiter Hardware Allocation (Why Co-Hosting Works Exceptionally Well Here)

| Component | Jupiter Spec | Co-Hosting Tuning |
| :--- | :--- | :--- |
| **CPU** | AMD Ryzen 9 7950X3D (16C / 32T, dual-CCD) | **Pin `DayZServer` exclusively to CCD1 (Frequency CCD, up to 5.7 GHz boost)** via `AllowedCPUs=8-11` (4 dedicated physical cores, avoiding SMT sibling contention) with `-cpuCount=4` and `-limitFPS=100`. Keep **CCD0 (3D V-Cache, 96 MB L3)** completely free for the DayZ Proton client, and leave remaining CCD1 cores (`12-15`, `28-31`) for CachyOS/background apps. *(Verify exact L3 topology on CachyOS with `lscpu -e=CPU,CORE,CACHE`.)* |
| **Memory** | 64 GB DDR5-5800 CL30 | Massive headroom: even a heavily modded TerjeMods server + client + desktop stays well under 32 GB, leaving ~30 GB for Linux page cache (fast `.pbo` reads). Set leak-guardrail cgroup limits: `MemoryHigh=12G`, `MemoryMax=16G`. |
| **Storage** | 2× 2 TB Samsung 990 Pro PCIe 4.0 NVMe | Zero I/O bottleneck for `storage_1/` persistence, backups, or Workshop syncs. Separate SteamCMD Workshop storage (~20–60 GB for large modpacks) is negligible on a 2 TB drive. |
| **GPU** | RTX 4090 (24 GB) | Zero contention (`DayZServer` is headless). |

> [!NOTE]
> **Linux Compatibility & Windows Fallback:** TerjeMods (`TerjeCore`, `TerjeSkills`, `TerjeMedicine`, etc.) are pure Enforce Script/data mods without Windows `.dll` server extensions and run on native Linux `DayZServer` once file casing and `.bikey` signatures are properly normalized. Consider the Windows NVMe only if an auxiliary mod you add later requires a Windows-only `.dll` or has unfixable hardcoded casing.

### Remote Friend Access Without FiOS Router Access (Tailscale-First)

Because you do not have access to the Verizon FiOS router to configure port forwarding—and you already run **Tailscale** on Jupiter—Tailscale gives you encrypted, NAT-traversing remote access with **zero new third-party software**:

1. **Least-Privilege Access via Tailscale Node Sharing + ACLs:**
   - Use **Tailscale Node Sharing** to share *only Jupiter* with each friend's free Tailscale account (do not invite them as full members of your personal tailnet).
   - Restrict friends in your Tailscale ACL policy (and in Jupiter's local `ufw` rules) so incoming traffic on `tailscale0` from friends is limited strictly to DayZ UDP ports (`2302:2305`, `27016`)—keeping SSH (`22`) and your other home devices unreachable. Use `autogroup:shared` as the source (and make sure no broader `"src": ["*"]` rule overrides it):
     ```json
     {
       "grants": [
         {
           "src": ["autogroup:shared"],
           "dst": ["<jupiter-tailscale-ipv4-or-tag>"],
           "ip": ["udp:2302-2305", "udp:27016"]
         }
       ]
     }
     ```
2. **Server Binding, Direct Connect & Windows Friend Onboarding:**
   - Leave `DayZServer` bound to all interfaces (omit `-ip=`) so **you** connect locally via `127.0.0.1:2302` while **friends** connect via Jupiter's Tailscale IPv4 address (`100.x.y.z:2302`, from `tailscale ip -4`).
   - Because servers behind Tailscale are not listed on the public Steam server browser, maintain a version-controlled Windows onboarding guide (`docs/friend-setup-windows.md`, rendered via `python3 -m dayzctl render-friend-guide`) plus a single **Steam Workshop Collection** link covering all `client_server` mods. Friends install Tailscale for Windows, accept your Node Share invite, click **Subscribe to all**, and join via DayZ Launcher → **Servers** → **Direct Connect** (Option A, recommended). Bare `-mod=` launch options on Windows require `!Workshop/@<Exact Workshop Title>` names rather than server slugs.
3. **Direct P2P & BattlEye Reliability:**
   - Verify via `tailscale status` that friends establish **direct** WireGuard UDP connections (not `relay` DERP hops, which add latency/jitter); FiOS residential NAT normally punches through cleanly to direct tunnels.
   - Keep `tailscale0` MTU at `1280` (Tailscale's Linux default) and connect strictly over IPv4 (`100.x.y.z`) to prevent UDP fragmentation or BattlEye *"Client Not Responding"* kicks.
4. **Optional Fallback (If a Friend Cannot Install Tailscale):**
   - If you ever need port-forwarded public access without FiOS router control, a minimal \$4–\$5/mo Linux VPS joined to your tailnet can forward UDP `2302:2305` and `27016` over Tailscale (`nftables` DNAT) to Jupiter—zero client VPN needed for friends.

### Co-Hosting Gotchas Handled by Design

| Co-Hosting Challenge | Mitigation Built Into This Architecture |
| :--- | :--- |
| **Steam Account Session Kick** — SteamCMD requires a Steam account that owns DayZ for AppID `223350` and Workshop AppID `221100`, which disconnects an active desktop Steam client session. | Default to **`source = "steamcmd"`** so `mods.toml` is the strict single source of truth with explicit update control. Add a **pre-flight Steam process guard** in `dayzctl/steam.py` that checks `pgrep -x steam` and aborts cleanly unless `--force` is passed—preventing accidental mid-session kicks. Retain **`source = "steam_client"`** as a config toggle (~15 lines) if you ever want to stage from your client's Workshop cache without closing Steam. |
| **CPU / Cache Contention on 7950X3D** — Client wants 3D V-Cache (CCD0); server wants peak single-thread GHz (CCD1). | Hard-pin `dayz-server.service` to CCD1 (`AllowedCPUs=8-11` after enabling `user@.service` `cpuset` delegation, plus `taskset -c 8-11` directly in `scripts/start-server.sh`) so CachyOS (`scx` / `amd_x3d_mode=cache`) never migrates server threads onto CCD0. |
| **Modded Client Joins (Local & Friends)** — Steam's DayZ launcher can be finicky on Proton and doesn't auto-discover mods over Direct Connect reliably. | `dayzctl client-args [--host <ip> \| --remote] [--mode proton\|slug]` emits `Z:/.../221100/<id>` Workshop paths by default for local Proton (no manual symlinks needed), or `@slug` lists with `--mode slug`. On COSMIC Wayland, wrap Steam launch options with `taskset -c 0-7,16-23 gamescope -W <w> -H <h> -r <hz> -f --force-grab-cursor -- %command% ...` to fix mouse-look pointer lock and keep the client on CCD0. Windows friends should use DayZ Launcher **Parameters → Client** (`Server Address` / `Server Port`). |

---

## 2. Gameplay Design: IntenZ-Style Hardcore PvE & TerjeMods Stack

IntenZ is defined by punishing medical mechanics, character skill progression, scarce loot, harsh weather/dark nights, and lethal infected—but with unrestricted PvP. To recreate that hardcore survival loop strictly as **PvE co-op**, combine **TerjeMods**, hardcore server/economy tuning, and deliberate PvP mitigation.

### 2.1 TerjeMods + COT + PvE Mod Stack & Strict Load Order

Target map: **Chernarus (`dayzOffline.chernarusplus`)**.

Because DayZ compiles scripts sequentially (`1_Core` → `5_Mission`), **`@cf` + `@community-online-tools`** load first, followed by **`@terje-core`**, **`@terje-compatibility-cot`**, and the remaining Terje modules (matching upstream `WIKI/en/Install/README.md`). `dayzctl validate` will enforce this dependency invariant automatically before startup.

| Order | Module | Workshop ID *(verified upstream)* | Role | Purpose in Hardcore PvE |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `@cf` | `1559212036` | `client_server` | Community Framework (required by COT). |
| 2 | `@community-online-tools` | `1564026768` | `client_server` | Admin tooling (COT) for tuning, spawning, weather testing, and troubleshooting. |
| 3 | `@terje-core` | `3649957186` | `client_server` | **Mandatory Terje Base** — core hooks and `TerjeSettings/Core.cfg`. |
| 4 | `@terje-compatibility-cot` | `3649959707` | `client_server` | Bridge allowing COT admin actions to interact cleanly with Terje medical/skill attributes. |
| 5 | `@terje-medicine` | `3649957536` | `client_server` | Complex injuries, surgery, ampoules/syringes, multi-stage diseases/viruses, and sleep/fatigue (integrates with `TerjeSkills`). |
| 6 | `@terje-skills` | `3649958397` | `client_server` | 9 MMO skills (Immunity, Medicine, Metabolism, Athletics, Strength, Stealth, Survival, Hunting, Fishing) & 100+ perks. |
| 7 | `@terje-radiation` | `3649958757` | `client_server` | Radiation contamination zones, Geiger counters, lead containers, decontamination, and radiation sickness (`TerjeSettings/ScriptableAreas/`). |
| 8 | `@terje-startscreen` | `3649959402` | `client_server` | Custom character creation & respawn UI (see note below). |
| 9 | `@nopvp` | `3716852438` | `server_only` *(verify `-serverMod` vs `-mod`)* | Lightweight map-wide player-damage blocker (`NoPvPConfig.json`). |

> [!NOTE]
> **`TerjeCamping` note:** `TerjeCamping` does not exist in `TerjeBruoygard/TerjeMods`, so it has been omitted. The 7 upstream Terje Central Economy XML files (`Types*.xml`) from `TerjeBruoygard/TerjeMods` are imported directly into `mission/overlays/custom/`.

> [!TIP]
> **What `TerjeStartScreen` Does (and One PvE Setting to Disable):**
> `TerjeStartScreen` replaces DayZ's vanilla fresh-spawn screen with up to 7 individually toggleable menus (4 character-creation screens + 3 respawn screens). For an IntenZ-style server, its biggest value is **choosing starting `TerjeSkills` specializations/classes on character creation**, permanent character identity (name/face), custom starting loadouts/respawn zones, and a Markdown `ServerRules.md` screen.
> - **Important for PvE & COT:** Disable its optional **"Souls"** mechanic (`StartScreen.SoulsEnabled = false;`) in `TerjeSettings/StartScreen.cfg`, because Souls are earned by killing other players (PvP) and spent on respawn. Also keep `StartScreen.OnActiveGodMode = false;` for COT compatibility. Keep the character creation, skill-picker, and rules screens; leave vanilla-style harsh coastal spawns if you don't want custom spawn picking.

> [!WARNING]
> **Persistence Lifecycle Rule for `TerjeCore`:** Adding `TerjeCore` to an existing live character database—or removing it later—causes `players.db` schema corruption. Treat TerjeMods as a **Day-0 database commitment**: wipe `storage_1/*` cleanly (keeping the `storage_1/` directory itself so Btrfs `chattr +C` persists) when transitioning from the Phase 2 vanilla smoke test to Phase 3 TerjeMods, and never remove `@terje-core` without a planned server wipe.

### 2.2 IntenZ-Inspired Hardcore Tuning (All Version Controlled)

| Layer | File in Git | Hardcore PvE Tuning |
| :--- | :--- | :--- |
| **Server Rules** | `config/server.toml` → `serverDZ.cfg` | `disable3rdPerson = 1` (1PP only), `disableCrosshair = 1`, `disablePersonalLight = 1`, `lightingConfig = 1` (dark nights), `enableCfgGameplayFile = 1`, conservative time acceleration. |
| **Gameplay Mechanics** | `mission/overlays/cfggameplay.json` | Stricter stamina/movement inertia, darker night/environment defaults, and tuned basebuilding/dismantling rules. *(When `enableCfgGameplayFile = 1`, `cfggameplay.json` takes precedence for `disablePersonalLight` and `lightingConfig` — keep `config/server.toml` in sync, and diff against stock `cfggameplay.json` / `cfgeconomycore.xml` after Phase 2 download so newer DayZ build fields aren't dropped.)* |
| **TerjeSettings** | `mission/profiles/TerjeSettings/*.cfg` & `*.xml` | Version-controlled `Core.cfg`, `Skills.cfg` (XP curves & death penalty), `Medicine.cfg` (disease severity, knockout, sleep/fatigue rates), `Radiation.cfg`, and `ScriptableAreasSpawner.xml`. |
| **Central Economy (CE)** | `mission/overlays/cfgeconomycore.xml` + `custom/*.xml` | Custom `<ce folder="custom">` overlays importing the 7 upstream **TerjeMedicine** / **TerjeSkills** / **TerjeRadiation** / **TerjeStartScreen** `types_terje_*.xml` files into hospital, clinic, hunting, and military loot tiers, while dialing down abundant canned food/military gear to make hunting, fishing, and farming essential. |
| **Weather & Environment** | `mission/overlays/cfgweather.xml` & `zombie_territories.xml` *(optional Phase 3 additions)* | Colder/wetter weather profiles (or seasonal rotation via Git branches/overlays) so hypothermia, wet gear, and fire-building matter alongside tougher infected encounters. |

### 2.3 Enforcing "No PvP" (Recommended Server-Side Blocker)

Vanilla DayZ has no native `disablePvP` flag in `serverDZ.cfg`. For a strict map-wide PvE server with minimal moving parts:

- **Recommended Mod: `NoPvP - PvE Player Damage Blocker` (Workshop ID `3716852438`)**
  - **Why this one:** Purpose-built for map-wide PvE without the bloat of zone editors or lawbreaker HUDs (`PVEZ`), and actively maintained unlike `MuchPVE` (whose creator support ended around DayZ 1.26). Configures cleanly via a single version-controlled JSON file (`profiles/NoPvP/NoPvPConfig.json`) while keeping infected, wildlife, diseases, radiation, and cold 100% lethal.
  - **Server-side vs. Client-side check:** Workshop item `3716852438` is commonly distributed as `client_server` (`-mod=`) rather than purely `server_only` (`-serverMod=`). Verify on the Workshop page before first modded boot; if `client_server`, change `role = "client_server"` in `config/mods.toml`, add it to the Steam Workshop Collection, and re-run `python3 -m dayzctl render-friend-guide`. Leave `mission/profiles/NoPvP/` free of a starter `NoPvPConfig.json` until first boot generates the real upstream defaults for `capture-defaults`, and test friendly-fire shots/melee alongside `TerjeMedicine` during Phase 3 to confirm clean compatibility with Terje's bleeding and shock hooks.
- **Zero-Third-Party Fallback:** If `NoPvP` ever conflicts with `TerjeMedicine`'s custom damage pipeline, you can replace it with a minimal ~40-line local `-serverMod` Enforce Script overriding `PlayerBase.EEOnDamageCalculated` / `EEHitBy` to cancel player-sourced damage—giving you 100% control directly inside Git.

---

## 3. System Architecture

```mermaid
flowchart TD
    subgraph Repo["Git Repository (Version Controlled)"]
        CFG["config/server.toml & mods.toml"]
        TMPL["templates/ (serverDZ.cfg, beserver_x64.cfg)"]
        OVL["mission/overlays/ (CE XML, Terje types, weather, cfggameplay)"]
        PROF_GIT["mission/profiles/ (TerjeSettings/, PvE & admin configs)"]
        PY["dayzctl/ (Python stdlib modules)"]
        SH["scripts/ (bootstrap, steamcmd, start-server)"]
        UNIT["systemd/ (user service with CCD1 pinning & backup timer)"]
    end

    subgraph Untracked["Local Runtime & Secrets (Not in Git)"]
        SEC["secrets.env (chmod 600)"]
        WS["runtime/workshop/ (SteamCMD 221100 default, or optional client cache)"]
        SRV["runtime/server/ (DayZServer 223350, @mods, keys/)"]
        PROF["runtime/profiles/ (TerjeSettings/, logs, mod configs)"]
        BKP["runtime/backups/ (storage_1 tarballs)"]
    end

    subgraph Access["Clients (Zero Router Port-Forwarding)"]
        LOC["Local Proton Client on CCD0 (127.0.0.1:2302)"]
        REM["Remote Friends via Tailscale Node Share (100.x.y.z:2302)"]
    end

    CFG --> PY
    TMPL --> PY
    OVL --> PY
    PROF_GIT --> PY
    SEC --> PY
    SH -->|"SteamCMD fetch (223350 & 221100)"| WS
    WS -->|"reflink/hardlink + lowercase"| PY
    PY -->|"validate load order, stage @mods, sync .bikeys, apply CE overlays"| SRV
    PY -->|"sync TerjeSettings & mod configs"| PROF
    PY -->|"snapshot persistence"| BKP
    SH -->|"invokes dayzctl & execs DayZServer"| SRV
    UNIT -->|"CCD1 cgroups & lifecycle"| SH
    LOC --> SRV
    REM -->|"tailscale0 (UDP 2302-2305, 27016)"| SRV
```

---

## 4. Repository & Directory Layout

Separate **declarative config + tooling** (in Git) from **binaries, Workshop payloads, persistence, and secrets** (outside Git).

### Git Repository Structure (e.g., `~/src/dayz-server-ops`)
```text
dayz-server-ops/
├── config/
│   ├── server.toml                      # Ports, hostname, hardcore flags, FPS cap, CPU count, paths
│   ├── mods.toml                        # Ordered mod manifest (TerjeCore -> Skills -> Medicine -> ...)
│   └── secrets.env.example              # Template for passwords & Steam username
├── templates/
│   ├── serverDZ.cfg.tmpl                # Rendered into runtime/server/serverDZ.cfg
│   ├── beserver_x64.cfg.tmpl            # Rendered into runtime/server/battleye/beserver_x64.cfg
│   └── friend-setup-windows.md.tmpl     # Rendered into docs/friend-setup-windows.md
├── mission/
│   ├── overlays/                        # Modular mission overrides (never commit stock mpmissions/)
│   │   ├── cfgeconomycore.xml           # Registers custom/ CE XML overlays
│   │   ├── cfggameplay.json             # Hardcore stamina/inertia/gameplay overrides
│   │   ├── cfgweather.xml               # (Optional Phase 3) Harsher survival weather profile
│   │   └── custom/
│   │       ├── types_terje_medicine_required.xml  # Upstream TerjeMedicine required items
│   │       ├── types_terje_medicine_optional.xml  # Upstream TerjeMedicine optional items
│   │       ├── types_terje_medicine_skills.xml    # Upstream TerjeMedicine + TerjeSkills items
│   │       ├── types_terje_medicine_radiation.xml # Upstream TerjeMedicine + TerjeRadiation items
│   │       ├── types_terje_skills.xml             # Upstream TerjeSkills books/items
│   │       ├── types_terje_radiation.xml          # Upstream TerjeRadiation items
│   │       └── types_terje_startscreen.xml        # Upstream TerjeStartScreen passport item
│   ├── init.c                           # (Optional Phase 3) Custom mission init.c (starting gear/weather)
│   └── profiles/                        # Version-controlled mod runtime configs (populated via capture-defaults)
│       ├── TerjeSettings/               # Core.cfg, Skills.cfg, Medicine.cfg, Radiation.cfg, StartScreen/, etc.
│       ├── PermissionsFramework/        # COT admin roles & Steam64 IDs (manual edit after capture-defaults)
│       └── NoPvP/                       # README only until first boot generates NoPvPConfig.json
├── dayzctl/                             # Zero-dependency Python 3.11+ package
│   ├── __init__.py
│   ├── __main__.py                      # Entrypoint: python3 -m dayzctl <subcommand>
│   ├── config.py                        # Load & validate TOML + secrets.env
│   ├── renderer.py                      # Deterministic config, CLI flags & friend guide rendering
│   ├── mods.py                          # Load-order rules, staging, lowercasing, .bikey sync
│   ├── mission.py                       # XML/JSON validation & idempotent mission/TerjeSettings sync
│   ├── backup.py                        # Tarball snapshots + retention pruning of storage_1/
│   ├── adr.py                           # MADR 4.0 listing, scaffolding, indexing & validation
│   ├── commits.py                       # Conventional Commits v1.0.0 message validator
│   └── steam.py                         # SteamCMD orchestration + desktop Steam session guard
├── scripts/
│   ├── bootstrap-cachyos.sh             # Packages, SteamCMD tarball, ufw tailscale0 rules, systemd
│   ├── steamcmd-fetch.sh                # AppID 223350 and batch Workshop 221100 wrapper
│   └── start-server.sh                  # Pre-flight validation + exec ./DayZServer
├── systemd/
│   ├── dayz-server.service              # systemd --user unit (AllowedCPUs=8-11, Nice=0, 12G/16G RAM, SIGINT)
│   ├── dayz-backup.service              # Oneshot backup unit (--if-running)
│   └── dayz-backup.timer                # Periodic persistence backup timer
├── docs/
│   ├── decisions/                       # MADR 4.0 architectural decision records (0000–0004, template, index)
│   │   ├── README.md
│   │   ├── adr-template.md
│   │   ├── 0000-use-madr.md
│   │   ├── 0001-co-host-on-cachyos-with-ccd1-pinning.md
│   │   ├── 0002-tailscale-node-sharing-for-remote-access.md
│   │   ├── 0003-terjemods-day-zero-persistence-commitment.md
│   │   └── 0004-stdlib-dayzctl-and-immutable-workshop-staging.md
│   └── friend-setup-windows.md          # Shareable Windows Tailscale + DayZ Direct Connect guide
├── .githooks/
│   └── commit-msg                       # Validates commit messages via dayzctl check-commit
├── .gitignore
└── README.md
```

### Runtime Directory Structure (`~/.local/share/dayz-server`)
> [!TIP]
> **Service Ownership (`systemd --user`):** Running as a `systemd --user` service under your own account gives frictionless on-demand hosting on Jupiter (`systemctl --user start/stop dayz-server` with no `sudo`), clean access to both SteamCMD downloads and the optional client Workshop fallback, and natural teardown when rebooting to Windows. If you later migrate to a dedicated or public-facing Linux server, the same unit template adapts directly to a dedicated `dayz` system user under `/srv/dayz`.

```text
~/.local/share/dayz-server/
├── secrets.env                    # chmod 600; holds RCon/admin/server passwords & Steam user
├── steamcmd/                      # Official Valve SteamCMD tarball install
├── workshop/                      # Raw SteamCMD Workshop downloads (221100), untouched
├── server/                        # AppID 223350 install root
│   ├── DayZServer
│   ├── serverDZ.cfg               # Generated by dayzctl
│   ├── battleye/
│   ├── keys/                      # Stock dayz.bikey + managed mod .bikeys
│   ├── mods/                      # Lowercased staged @mod directories (never mutate source)
│   └── mpmissions/
├── profiles/                      # Server logs (.RPT, .ADM) + synced TerjeSettings/ & mod configs
└── backups/                       # Timestamped storage_1/ + profiles/ archives
```

---

## 5. Configuration Management Design

### 5.1 Declarative Manifests (TOML via Built-in `tomllib`)

`config/server.toml` captures all non-secret server, hardcore rule, and host settings:
```toml
[server]
hostname = "Jupiter Hardcore PvE (TerjeMods)"
mission = "dayzOffline.chernarusplus"
vanilla_mode = false              # Set true during Phase 2 vanilla smoke test; false for Phase 3 TerjeMods
port = 2302
steam_query_port = 27016
max_players = 20
verify_signatures = 2
force_same_build = 1
cpu_count = 4
limit_fps = 100

[hardcore]
# When enable_cfg_gameplay_file = 1, mission/overlays/cfggameplay.json takes precedence
# for disablePersonalLight and lightingConfig — keep both in sync.
disable_3rd_person = 1
disable_crosshair = 1
disable_personal_light = 1
lighting_config = 1               # Dark nights
enable_cfg_gameplay_file = 1

[paths]
runtime_root = "/home/<user>/.local/share/dayz-server"
client_workshop_dir = "/home/<user>/.local/share/Steam/steamapps/workshop/content/221100"

[mods]
source = "steamcmd"               # "steamcmd" (declarative default) or "steam_client" (optional cache reuse)
stage_mode = "reflink"            # "reflink" (Btrfs zero-copy), "hardlink" (ext4), or "copy"
workshop_collection_url = "https://steamcommunity.com/sharedfiles/filedetails/?id=<collection_id>"

[access]
tailscale_ipv4 = "100.x.y.z"      # Jupiter's Tailscale IPv4 for friend guide & client-args
```

`config/mods.toml` defines explicit load order and dependency declarations (`requires` is checked by `dayzctl validate`):
```toml
[[mod]]
id = "1559212036"
slug = "@cf"
role = "client_server"
enabled = true

[[mod]]
id = "1564026768"
slug = "@community-online-tools"
role = "client_server"
requires = ["@cf"]
enabled = true

[[mod]]
id = "3649957186"
slug = "@terje-core"
role = "client_server"
enabled = true

[[mod]]
id = "3649959707"
slug = "@terje-compatibility-cot"
role = "client_server"
requires = ["@community-online-tools", "@terje-core"]
enabled = true

[[mod]]
id = "3649957536"
slug = "@terje-medicine"
role = "client_server"
requires = ["@terje-core"]
enabled = true

[[mod]]
id = "3649958397"
slug = "@terje-skills"
role = "client_server"
requires = ["@terje-core"]
enabled = true

[[mod]]
id = "3649958757"
slug = "@terje-radiation"
role = "client_server"
requires = ["@terje-core"]
enabled = true

[[mod]]
id = "3649959402"                  # Disable Souls PvP mechanic & keep OnActiveGodMode=false in StartScreen.cfg
slug = "@terje-startscreen"
role = "client_server"
requires = ["@terje-core", "@terje-skills"]
enabled = true

[[mod]]
id = "3716852438"                  # NoPvP - PvE Player Damage Blocker (verify server_only vs client_server)
slug = "@nopvp"
role = "server_only"
enabled = true
```

### 5.2 Python Module Responsibilities (`dayzctl`)

1. **`dayzctl/steam.py` (SteamCMD Orchestration & Session Safety):**
   - Checks whether the desktop Steam client is currently running (`pgrep -x steam`) before invoking SteamCMD with your primary account; refuses to run (with a clear prompt to close Steam first, or override with `--force`) so you never accidentally kick your own active Steam session.
   - Generates a temporary SteamCMD script file (`+runscript`) to batch all enabled Workshop IDs from `mods.toml` into a **single** SteamCMD login session (avoiding repeated Steam Guard prompts and rate limits).
   - Handles both AppID `223350` server updates and AppID `221100` Workshop mod updates via `scripts/steamcmd-fetch.sh`.

2. **`dayzctl/mods.py` (Dependency Enforcement, Staging & Case Normalization):**
   - Validates the `requires` graph in `mods.toml` to guarantee every dependency (especially `@terje-core` before `@terje-skills`, `@terje-medicine`, etc.) is enabled and ordered **earlier** in the manifest.
   - Resolves each enabled mod from `runtime/workshop/steamapps/workshop/content/221100/<id>` (default `source = "steamcmd"`) or `client_workshop_dir/<id>` (optional `source = "steam_client"`).
   - Stages each mod into `server/mods/@slug` using `cp -a --reflink=auto` (or hardlink/copy fallback) so the raw Workshop download directory is **never modified**.
   - Walks the staged directory **bottom-up** (`os.walk(..., topdown=False)`) to rename every file and subdirectory to lowercase (fixing the #1 Linux `DayZServer` mod failure mode).
   - Syncs all `.bikey` files from staged `keys/` / `key/` subdirectories into `server/keys/`, while tracking managed keys in `.managed_keys.json` so removed mods have their `.bikey` pruned **without ever deleting Bohemia's stock `dayz.bikey`**.
   - Verifies every enabled mod contains at least one `.pbo` under `addons/` and matching `.bisign` files when `verify_signatures = 2`.

3. **`dayzctl/mission.py` (CE Overlays, `TerjeSettings/` Sync & Validation):**
   - Validates every `.xml` file (`xml.etree.ElementTree.parse()`) and `.json` file (`json.loads()`) across `mission/overlays/` and `mission/profiles/` (including `cfgeconomycore.xml`, `types_terje_*.xml`, `cfggameplay.json`, `TerjeSettings/ScriptableAreas/*.xml`)—aborting sync on any syntax error before restarting the server.
   - Deploys `mission/overlays/` idempotently into `server/mpmissions/<mission>/` without touching Bohemia's stock `db/types.xml` or `storage_1/`.
   - Deploys `mission/profiles/TerjeSettings/` and auxiliary mod configs into `runtime/profiles/` without overwriting runtime logs.
   - Provides `dayzctl capture-defaults` to copy newly generated `runtime/profiles/TerjeSettings/` files (after a first boot or TerjeMods update) into `mission/profiles/TerjeSettings/` so you can inspect new upstream config keys with `git diff` before committing.

4. **`dayzctl/renderer.py` (Templates, Launch Arguments & Friend Guide):**
   - Renders `serverDZ.cfg` (including `[hardcore]` flags) and `battleye/beserver_x64.cfg` from templates + `server.toml` + `secrets.env`.
   - Accounts for BattlEye renaming `beserver_x64.cfg` to `beserver_x64_active_<hex>.cfg` while running: refuses to overwrite live BattlEye config if `DayZServer` is active, and cleans up stale `_active_` files during pre-start sync. *(On first Linux boot, confirm your `DayZServer` build reads lowercase `beserver_x64.cfg` rather than `BEServer_x64.cfg`, and cleanly resolves `-mod=mods/@slug` subpaths.)*
   - Emits properly quoted server flags for `start-server.sh` (respecting `vanilla_mode` / `--vanilla`), provides `dayzctl client-args [--host <ip> | --remote] [--mode proton|slug] [--vanilla]`, and renders `docs/friend-setup-windows.md` via `dayzctl render-friend-guide` using the current Tailscale IPv4, port, Workshop collection URL, and enabled `client_server` mods.

5. **`dayzctl/backup.py` (Persistence Safety):**
   - Creates timestamped `.tar.gz` archives of `mpmissions/<mission>/storage_1/` and `profiles/` (excluding `.log`/`.RPT`/`.ADM`/`.mdmp` noise) with configurable retention (e.g., last 24 backups).
   - Uses Python stdlib `sqlite3.Connection.backup()` to snapshot live `.db` files cleanly into a temporary directory (skipping `-wal`/`-shm`/`-journal` sidecars when the base `.db` exists) so hourly backups while `DayZServer` is running never capture a torn SQLite database.
   - Always runs a pre-update backup before `update-server` or `sync` (unless `--no-backup` or vanilla mode) mutates mission files. Scheduled `dayz-backup.service` passes `--if-running` so an idle desktop doesn't overwrite all 24 retention slots with duplicate stopped-server snapshots.

### 5.3 CLI Workflow
```bash
python3 -m dayzctl validate [--runtime] [--vanilla] # TOML schema, mod load-order/requires, XML/JSON syntax, ADRs, keys
python3 -m dayzctl adr {list|new|index}             # Manage MADR 4.0 records under docs/decisions/
python3 -m dayzctl check-commit <file | -m "msg">   # Validate commit message (Conventional Commits v1.0.0)
python3 -m dayzctl update-mods [--force]            # Guard Steam session -> batch SteamCMD 221100 fetch -> sync
python3 -m dayzctl sync [--vanilla] [--no-backup]   # Backup -> stage mods (lowercase), sync keys, render cfgs, apply overlays & TerjeSettings
python3 -m dayzctl capture-defaults                 # Pull newly generated runtime TerjeSettings/NoPvP/PermissionsFramework into Git for diffing
python3 -m dayzctl update-server [--no-restart]     # Backup -> stop service -> SteamCMD 223350 -> sync & re-sync keys -> validate -> start
python3 -m dayzctl backup [--if-running]            # Safe SQLite snapshot of storage_1/ + profiles/ with retention pruning
python3 -m dayzctl client-args                      # Local Proton client args (Z:/.../221100/<id>, -connect=127.0.0.1)
python3 -m dayzctl client-args --remote             # Proton client args targeting access.tailscale_ipv4
python3 -m dayzctl client-args --host 100.x.y.z --mode slug
python3 -m dayzctl render-friend-guide              # Render docs/friend-setup-windows.md from server.toml & mods.toml
```

---

## 6. Phased Implementation Roadmap

### Phase 1: CachyOS Host & Tailscale Preparation
1. **Verify Multilib & Install Minimal Packages:**
   - Ensure `[multilib]` is enabled in `/etc/pacman.conf` (enabled by default on CachyOS).
   - Install only core dependencies: `sudo pacman -S --needed glibc lib32-glibc lib32-gcc-libs curl tar git python`.
2. **Verify 7950X3D Topology & Filesystem:**
   - Run `lscpu -e=CPU,CORE,CACHE` to confirm CCD1 CPU IDs (typically `8-15` physical, `24-31` SMT) before locking in `AllowedCPUs=8-11`.
   - Run `findmnt -T ~/.local/share/dayz-server` to verify Btrfs vs. ext4. If Btrfs, set `chattr +C` (nodatacow) on `profiles/` and `storage_1/` while keeping CoW on the parent volume for `--reflink=auto` mod staging. *(When wiping persistence later, remove `storage_1/*` — not the `storage_1/` directory itself — so `+C` stays set.)*
   - Check `/sys/fs/cgroup/user.slice/user-$(id -u).slice/cgroup.controllers` for `cpuset`; `bootstrap-cachyos.sh` installs `/etc/systemd/system/user@.service.d/delegate.conf` if missing (takes effect next login/reboot), and `scripts/start-server.sh` also enforces `taskset -c 8-11` immediately.
3. **Install Official SteamCMD Tarball:**
   - Extract `https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz` into `~/.local/share/dayz-server/steamcmd` and run `./steamcmd.sh +quit` once to self-bootstrap.
   - Verify `steamclient.so` availability: symlink `~/.local/share/dayz-server/steamcmd/linux64/steamclient.so` to `~/.steam/sdk64/steamclient.so` if `DayZServer` reports missing Steam API libraries on startup.
4. **Configure Firewall (`ufw`) & Tailscale Node Sharing:**
   - Scope `ufw` specifically to the Tailscale interface so DayZ ports are not exposed unnecessarily on LAN/Wi-Fi, and verify `sudo ufw status` reports `Status: active` (rules do nothing while `ufw` is disabled, since `DayZServer` binds `0.0.0.0`):
     ```bash
     sudo ufw allow in on tailscale0 to any port 2302:2305 proto udp
     sudo ufw allow in on tailscale0 to any port 27016 proto udp
     sudo ufw status
     ```
   - In the Tailscale Admin Console, **share only Jupiter** with each friend's Tailscale account and add an ACL/grant rule targeting `autogroup:shared` restricting shared peers to Jupiter's UDP ports `2302-2305` and `27016`.
   - Record Jupiter's Tailscale IPv4 via `tailscale ip -4` and confirm `ip link show tailscale0` shows `mtu 1280`.

### Phase 2: Repository & Vanilla Network Smoke Test
1. Initialize the Git repo (`dayz-server-ops`), `.gitignore`, `config/server.toml`, `config/mods.toml`, and `config/secrets.env.example`.
2. Implement `scripts/steamcmd-fetch.sh` and `dayzctl/steam.py` (with the desktop Steam session guard and batched `+runscript` support), then run the initial install of AppID `223350` while the desktop Steam client is closed.
3. Implement `dayzctl/config.py`, `dayzctl/renderer.py`, and `scripts/start-server.sh` (using `exec ./DayZServer ...` so `systemd` signals reach the server process directly).
4. **Vanilla Milestone (Local + Remote Friend):**
   - Set `vanilla_mode = true` in `config/server.toml` (so `validate --runtime`, `sync`, and `start-server.sh` skip mods and Terje CE overlays during smoke testing).
   - Run `python3 -m dayzctl update-server --no-restart` first while desktop Steam is closed — this installs AppID `223350` using CLI `+login` and caches your Steam Guard token before Phase 3's `+runscript` Workshop fetch (alternatively run `./steamcmd.sh +login <user> +quit` once interactively).
   - Run `python3 -m dayzctl sync`, boot the vanilla server, confirm `Loaded local 'steamclient.so' OK`, BattlEye initialization (verify lowercase `beserver_x64.cfg` is read cleanly), and diff the stock `mpmissions/dayzOffline.chernarusplus/cfggameplay.json` and `cfgeconomycore.xml` against `mission/overlays/`.
   - Connect locally from your Proton DayZ client (`127.0.0.1:2302`).
   - Have one remote friend connect via Tailscale IPv4 (`100.x.y.z:2302`), confirm `tailscale status` shows a `direct` peer connection, and verify BattlEye stays connected for 5+ minutes with no drops.

### Phase 3: TerjeMods Hardcore PvE Integration & Tuning
1. Implement `dayzctl/mods.py` (including `requires` load-order validation, reflink/hardlink staging, bottom-up lowercasing, `.bikey` sync/pruning, and PBO/bisign checks) and `dayzctl/mission.py` (XML/JSON validation, CE overlays, `TerjeSettings/` sync, and `capture-defaults`).
2. **Confirm Official Workshop IDs & Build Chernarus Steam Collection:**
   - The official TerjeMods Workshop IDs are verified from `TerjeBruoygard/TerjeMods/WIKI/en/Install/README.md`. Before first boot, confirm whether `@nopvp` (`3716852438`) loads as `server_only` (`-serverMod`) or `client_server` (`-mod`) on its Workshop page.
   - Create a single **Steam Workshop Collection** containing all `client_server` mods (`CF`, `COT`, `Terje-Core`, `Terje-CompatibilityCOT`, `Terje-Medicine`, `Terje-Skills`, `Terje-Radiation`, `Terje-StartScreen`) for one-click friend onboarding and record its URL in `config/server.toml`.
3. **Clean Persistence Wipe & First TerjeMods Boot:**
   - Stop the server, set `vanilla_mode = false` in `config/server.toml`, and wipe the **contents** of `storage_1/` (`rm -rf .../storage_1/*`, preserving the directory so Btrfs `chattr +C` remains intact) so `TerjeCore` initializes a clean `players.db`.
   - Ensure your Steam Guard login token is already cached from Phase 2's `update-server` (or one interactive `./steamcmd.sh +login <user> +quit`), close desktop Steam briefly, run `python3 -m dayzctl update-mods`, start the server once so TerjeMods, COT, and `NoPvP` generate baseline `runtime/profiles/` files (`TerjeSettings/`, `PermissionsFramework/`, `NoPvP/NoPvPConfig.json`), verify `-mod=mods/@slug` loads cleanly on Linux, then stop and run `python3 -m dayzctl capture-defaults` to commit the clean defaults to Git.
4. **Apply IntenZ-Style Hardcore PvE Tuning (Chernarus):**
   - Tune `mission/profiles/TerjeSettings/` (`Core.cfg`, `Skills.cfg`, `Medicine.cfg`, `Radiation.cfg`, `StartScreen.cfg` with `OnActiveGodMode = false` and `SoulsEnabled = false`, and `ScriptableAreasSpawner.xml` for Chernarus radiation zones) referencing `WIKI/en/` in `TerjeBruoygard/TerjeMods`.
   - Configure `mission/profiles/NoPvP/NoPvPConfig.json` (enable map-wide PvP damage blocking) and manually add your Steam64 ID under `mission/profiles/PermissionsFramework/` for COT admin access (using `COT_ADMIN_STEAM64_IDS` in `secrets.env` as reference only — `dayzctl` does not auto-write it).
   - The 7 upstream Terje CE XML overlays are already imported in `mission/overlays/custom/types_terje_*.xml` and registered in `cfgeconomycore.xml`; add scarce food/loot tweaks, `cfggameplay.json` (keeping `disablePersonalLight`/`lightingConfig` synced with `config/server.toml`), and optional `cfgweather.xml` overrides as desired, then run `python3 -m dayzctl sync`.
5. **Hardcore PvE Milestone:**
   - Test both local (`127.0.0.1`) and remote friend (`100.x.y.z`) modded joins using `dayzctl client-args`.
   - Verify TerjeSkills UI, TerjeMedicine conditions/items spawning in loot tables, 1PP/no-crosshair/dark nights, and PvE friendly-fire behavior without breaking infected damage or medical states.
6. **Windows Friend Onboarding Guide (`docs/friend-setup-windows.md`):**
   - Document the end-to-end Windows setup for friends:
     1. Install Tailscale for Windows (`https://tailscale.com/download/windows`), sign in with a free account, and accept Jupiter's **Node Share** invite link (noting that only traffic to Jupiter's `100.x.y.z` IP routes through Tailscale—not their general internet traffic).
     2. Confirm **Jupiter** appears in the Tailscale system tray under **Network Devices** and note its IPv4 address (`100.x.y.z`).
     3. Subscribe to all TerjeMods + PvE client mods via your **Steam Workshop Collection** link and wait for Steam downloads to finish.
     4. Open Steam → official **DayZ Launcher** → enable mods in **Mods** (save preset) → **Parameters → Client** → check **Server Address** (`100.x.y.z`) and **Server Port** (`2302`) → click **Play** (recommended; **Servers → Direct Connect** goes through Steam's `ServerBrowser.Service` and often fails on private Tailscale IPs, and bare `-mod=` launch options on Windows require matching `!Workshop/@<Exact Workshop Title>` names rather than lowercase server slugs).
     5. Include Windows troubleshooting: allowing `DayZ_x64.exe` and BattlEye (`BEService`) in Windows Defender Firewall, confirming IPv4 (not IPv6), and checking `tailscale ping 100.x.y.z` for a `direct` peer connection rather than `DERP` relay.

### Phase 4: `systemd --user` Lifecycle, 7950X3D Pinning & Backups
1. Install `systemd/dayz-server.service` into `~/.config/systemd/user/` with:
   - `After=network-online.target` (do not reference system unit `tailscaled.service` from a `--user` unit).
   - `ExecStartPre=/usr/bin/python3 -m dayzctl validate --runtime`
   - `ExecStart=<repo>/scripts/start-server.sh` (which also wraps `./DayZServer` in `taskset -c 8-11` for immediate CPU pinning).
   - `KillSignal=SIGINT` and `TimeoutStopSec=60` (ensures clean persistence flush on stop/reboot).
   - `Restart=on-failure` and `RestartSec=15`.
   - **7950X3D + 64 GB tuning:** `AllowedCPUs=8-11` (requires `user@.service` `cpuset` delegation), `MemoryHigh=12G`, `MemoryMax=16G`, `Nice=0`.
   - Disabled at boot by default (`systemctl --user start dayz-server` on demand when hosting).
2. Implement `dayzctl/backup.py` (with `sqlite3.Connection.backup()` live DB snapshots) and configure `dayz-backup.timer` (hourly with `--if-running` in `dayz-backup.service`, plus pre-update/pre-sync snapshots).
3. Verify clean start, stop, crash-recovery, and persistence restore from a backup archive.

---

## 7. Verification Checklist

| Check | How to Verify |
| :--- | :--- |
| **Config, XML & load-order integrity** | `python3 -m dayzctl validate` exits `0`; reordering `@terje-medicine` ahead of `@terje-core` or breaking a tag in `types_terje_medicine_required.xml` aborts sync cleanly. |
| **Steam session guard** | Run `python3 -m dayzctl update-mods` while desktop Steam is open; verify it aborts cleanly with a warning instead of kicking the session. |
| **Batched SteamCMD fetch** | Close desktop Steam and run `python3 -m dayzctl update-mods`; verify all mods in `mods.toml` download in a single SteamCMD login session. |
| **Lowercase & key hygiene** | Inspect `runtime/server/mods/` (`find ... -name '*[A-Z]*'` returns empty); remove a non-core mod from `mods.toml`, re-run `sync`, verify its `.bikey` is removed while `dayz.bikey` remains. |
| **Source non-mutation** | Confirm timestamps/casing in `runtime/workshop/steamapps/workshop/content/221100/` remain untouched after `dayzctl sync`. |
| **TerjeMods & Hardcore PvE loop** | Join in-game and confirm: 1PP/no crosshair, `TerjeSkills` menu opens & persists across reconnect, `TerjeMedicine` loot spawns in hospitals/clinics, infected inflict real medical injuries/bleeds, and PvP/friendly-fire matches your chosen enforcement mode. |
| **7950X3D CCD isolation** | While both server and client are running, check `ps -Lo pid,psr,ni,comm -p $(pgrep -f '(^\|/)DayZServer([[:space:]]\|$)')` (note: DayZServer renames `comm` to `enfMain`) or `btop` to confirm all server threads stay strictly on CCD1 (`8-11`) while the client uses CCD0 (`0-7`). |
| **Tailscale direct P2P & BattlEye** | While a remote Windows friend follows `docs/friend-setup-windows.md` and connects via `100.x.y.z:2302`, run `tailscale status` (and `tailscale ping` on their PC) to confirm a `direct` connection (not DERP relay) and verify no BattlEye heartbeat kicks or SSH reachability from their node. |
| **Graceful shutdown & restore** | Stop via `systemctl --user stop dayz-server`, confirm clean `storage_1/` flush in `.RPT` log, run `dayzctl backup`, and test extracting the archive to a scratch directory. |
