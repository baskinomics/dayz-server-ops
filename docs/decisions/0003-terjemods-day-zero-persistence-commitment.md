---
status: "accepted"
date: 2026-12-22
decision-makers: repository maintainer
consulted: ""
informed: ""
---

# Commit to TerjeMods from Day 0 of persistence with NoPvP

## Context and Problem Statement

We want an IntenZ-style hardcore PvE survival loop on Chernarus (`dayzOffline.chernarusplus`) featuring deep medical mechanics, skill progression, radiation zones, and character creation without PvP. However, adding or removing `TerjeCore` against an existing `players.db` causes schema corruption, and vanilla DayZ has no native `disablePvP` server flag. How should we structure the mod stack and persistence lifecycle?

## Decision Drivers

* Prevent `players.db` schema corruption when transitioning from smoke testing to modded play
* Strict upstream load order (`CF` → `COT` → `TerjeCore` → `TerjeCompatibilityCOT` → modules)
* Lightweight map-wide PvE damage blocking without zone-editor bloat or broken unmaintained mods
* Keep version-controlled defaults clean (never block upstream config generation with fake placeholders)

## Considered Options

* Day-0 TerjeMods + `NoPvP` (`3716852438`) with `vanilla_mode = true` smoke test and `storage_1/*` wipe before first `TerjeCore` boot
* Incremental rollout of TerjeMods onto an existing vanilla `storage_1/` database
* Using `PVEZ` or `MuchPVE` for PvE enforcement
* Writing a custom local Enforce Script `-serverMod` damage blocker

## Decision Outcome

Chosen option: "Day-0 TerjeMods + `NoPvP` (`3716852438`) with `vanilla_mode = true` smoke test and `storage_1/*` wipe before first `TerjeCore` boot", because it guarantees a clean `players.db` schema for `TerjeCore`, keeps Btrfs `chattr +C` intact by wiping only directory contents (`storage_1/*`), enforces strict load order via `dayzctl validate`, and disables PvP cleanly with a minimal JSON-configured mod.

### Consequences

* Good, because `vanilla_mode = true` lets Phase 2 verify networking, `steamclient.so`, and BattlEye before touching mods or Terje CE overlays.
* Good, because wiping `storage_1/*` (not `storage_1`) before first `TerjeCore` boot preserves Btrfs `nodatacow` (`+C`).
* Good, because leaving `mission/profiles/NoPvP/` without a placeholder JSON lets first boot generate real upstream defaults for `dayzctl capture-defaults`.
* Bad, because removing `@terje-core` in the future requires a planned server wipe.
* Bad, because `StartScreen.SoulsEnabled = false;` and `StartScreen.OnActiveGodMode = false;` must be explicitly set after capturing defaults for strict PvE and COT compatibility, and `NoPvP` (`3716852438`) role (`server_only` vs `client_server`) must be verified on Workshop before first modded boot.

### Confirmation

Confirmed via `python3 -m dayzctl validate` enforcing `mods.toml` `requires` load order, inspecting `mission/profiles/TerjeSettings/StartScreen.cfg` after `capture-defaults`, and testing Phase 3 in-game friendly-fire and medical/infected lethality.

## Pros and Cons of the Options

### Day-0 TerjeMods + `NoPvP` with `vanilla_mode` smoke test

* Good, because safe persistence lifecycle and minimal moving parts aligned with upstream TerjeMods docs.
* Bad, because hard commitment to keeping `@terje-core` installed for the life of a wipe.

### Incremental rollout onto an existing `storage_1/`

* Good, because avoids wiping vanilla test characters.
* Bad, because causes `players.db` schema corruption and broken player state.

### Using `PVEZ` or `MuchPVE`

* Good, because familiar community options.
* Bad, because `PVEZ` adds unneeded zone editors/lawbreaker HUDs, and `MuchPVE` lost active creator maintenance around DayZ 1.26.

### Custom Enforce Script `-serverMod` damage blocker

* Good, because zero third-party dependency and full Git control.
* Bad, because unnecessary custom script maintenance unless `NoPvP` conflicts with `TerjeMedicine`. Kept as the documented fallback.

## More Information

* [TerjeMods repository](https://github.com/TerjeBruoygard/TerjeMods)
* `config/mods.toml`
* `mission/profiles/TerjeSettings/README.md`
* `mission/profiles/NoPvP/README.md`
