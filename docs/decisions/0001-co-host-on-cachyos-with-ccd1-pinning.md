---
status: "accepted"
date: 2026-12-22
decision-makers: repository maintainer
consulted: ""
informed: ""
---

# Co-host native Linux DayZServer on CachyOS with CCD1 pinning

## Context and Problem Statement

Jupiter (AMD Ryzen 9 7950X3D, 64 GB DDR5, 2× 2 TB NVMe, RTX 4090) needs to run both the DayZ Proton client and the dedicated server simultaneously with minimal frame-time jitter or tick instability, while keeping on-demand startup/shutdown simple for a personal desktop host. Which OS, service model, and CPU isolation strategy should we use?

## Decision Drivers

* Prevent `DayZServer` threads from contending with the DayZ client for CCD0 (3D V-Cache, 96 MB L3)
* Maximize single-thread boost clocks for DayZ simulation ticks (CCD1, up to 5.7 GHz)
* Zero recurring hosting cost and frictionless on-demand lifecycle on Jupiter
* Run TerjeMods without Windows `.dll` dependencies

## Considered Options

* Native Linux `DayZServer` on CachyOS as a `systemd --user` service pinned to CCD1 (`8-11`)
* Hosting from Jupiter's Windows NVMe partition
* Dedicated Linux VPS / external game host
* Unpinned root-owned `systemd` system service

## Decision Outcome

Chosen option: "Native Linux `DayZServer` on CachyOS as a `systemd --user` service pinned to CCD1 (`8-11`)", because TerjeMods are pure Enforce Script/data mods compatible with native Linux `DayZServer`, `systemd --user` requires no `sudo` for day-to-day hosting, and dual-layer pinning (`AllowedCPUs=8-11` with `user@.service` `cpuset` delegation plus `taskset -c 8-11` in `scripts/start-server.sh`) isolates the server to 4 physical CCD1 cores while leaving CCD0 completely free for the client.

### Consequences

* Good, because the client keeps full 3D V-Cache access on CCD0 and the server gets dedicated high-clock physical cores on CCD1 with `Nice=0` and `MemoryHigh=12G` / `MemoryMax=16G` guardrails.
* Good, because hosting is free, local-latency (`127.0.0.1:2302`), and cleanly tears down when rebooting to Windows.
* Bad, because server uptime depends on Jupiter being booted into CachyOS, and any future Windows-only `.dll` mod would force revisiting the Windows NVMe fallback.
* Bad, because `systemd --user` requires `cpuset` delegation for `AllowedCPUs=` (mitigated immediately by `taskset` in `scripts/start-server.sh`).

### Confirmation

Confirmed via `lscpu -e=CPU,CORE,CACHE`, checking `ps -Lo pid,psr,ni,comm -p $(pgrep -f '(^|/)DayZServer([[:space:]]|$)')` while both server and client are running (strictly cores `8-11`; DayZServer renames `comm` to `enfMain`), and verifying `systemd/dayz-server.service` and `scripts/start-server.sh`.

## Pros and Cons of the Options

### Native Linux `DayZServer` on CachyOS as a `systemd --user` service pinned to CCD1 (`8-11`)

* Good, because zero extra cost, native Linux performance, and clean integration with existing Tailscale and SteamCMD tooling.
* Good, because `systemd --user` handles `SIGINT` persistence flush and crash restarts without root privileges for daily control.
* Bad, because Linux case-sensitivity requires normalized lowercase mod trees and careful verification of BattlEye config casing.

### Hosting from Jupiter's Windows NVMe partition

* Good, because Windows avoids Linux case-sensitivity quirks and supports `.dll` server mods.
* Bad, because requires rebooting away from CachyOS to host and forfeits existing Linux/Bash/systemd tooling.

### Dedicated Linux VPS / external game host

* Good, because 24/7 uptime and public IP without Tailscale.
* Bad, because recurring cost and weaker single-thread performance compared to the 7950X3D's CCD1 boost clocks.

### Unpinned root-owned `systemd` system service

* Good, because `AllowedCPUs=` works without `user@.service` delegation and can order on `tailscaled.service`.
* Bad, because unpinned scheduling lets server threads migrate onto CCD0 and a root unit adds friction for local desktop co-hosting and Steam client cache access.

## More Information

* [docs/implementation-plan.md](../implementation-plan.md)
* `systemd/dayz-server.service`
* `scripts/start-server.sh`
* `scripts/bootstrap-cachyos.sh`
