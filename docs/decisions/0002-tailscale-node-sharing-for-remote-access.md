---
status: "accepted"
date: 2026-12-22
decision-makers: repository maintainer
consulted: ""
informed: ""
---

# Use Tailscale Node Sharing with ACLs for remote friend access

## Context and Problem Statement

We do not have administrative access to the Verizon FiOS router to configure UDP port forwarding for DayZ (`2302:2305`, `27016`). Remote Windows friends need reliable, low-latency, NAT-traversing access to Jupiter without exposing SSH or other home-network devices. How should remote access be provided?

## Decision Drivers

* No dependency on FiOS router administration or UPnP
* Least-privilege isolation — friends must reach only DayZ UDP ports on Jupiter, never SSH or other tailnet devices
* Low-jitter direct UDP transport to avoid BattlEye *"Client Not Responding"* kicks
* Minimal extra software (reuse existing Tailscale setup on Jupiter)

## Considered Options

* Tailscale Node Sharing + `autogroup:shared` grants/ACLs + `ufw` rules scoped to `tailscale0`
* FiOS router port forwarding (unavailable)
* Inviting friends as full members of the personal tailnet
* Public Linux VPS forwarding UDP via `nftables` DNAT over Tailscale

## Decision Outcome

Chosen option: "Tailscale Node Sharing + `autogroup:shared` grants/ACLs + `ufw` rules scoped to `tailscale0`", because it solves NAT traversal with zero router access and zero new software while isolating external friends strictly to Jupiter's DayZ UDP ports (`2302:2305`, `27016`) over encrypted IPv4 (`100.x.y.z:2302`).

### Consequences

* Good, because friends' normal internet traffic is untouched and neither SSH (`22`) nor other LAN/tailnet devices are exposed.
* Good, because Jupiter omits `-ip=`, so local play uses `127.0.0.1:2302` while friends use `100.x.y.z:2302`.
* Bad, because the server is not listed in the public Steam server browser and every friend must install Tailscale and accept a Node Share invite.
* Bad, because `DayZServer` binds to `0.0.0.0`, so local `ufw` must be active for `tailscale0`-scoped rules to keep DayZ ports off LAN/Wi-Fi.

### Confirmation

Confirmed via `tailscale status` / `tailscale ping <tailscale-ip>` showing `direct` peer connections (not `DERP` relay), `sudo ufw status` reporting `Status: active`, and verifying SSH (`22`) is unreachable from a shared peer.

## Pros and Cons of the Options

### Tailscale Node Sharing + `autogroup:shared` grants/ACLs + `ufw` rules scoped to `tailscale0`

* Good, because free, encrypted, NAT-traversing, and least-privilege.
* Bad, because requires one-time friend onboarding documented in `docs/friend-setup-windows.md`.

### FiOS router port forwarding

* Good, because no client VPN required for friends and public browser discovery works.
* Bad, because blocked by lack of FiOS router admin access.

### Inviting friends as full members of the personal tailnet

* Good, because slightly simpler invite flow.
* Bad, because over-privileged; increases risk of exposing home devices and management ports.

### Public Linux VPS forwarding UDP via `nftables` DNAT over Tailscale

* Good, because friends need no client VPN software.
* Bad, because adds a monthly \$4–\$5 VPS bill, extra operational surface, and an extra network hop. Kept as a documented fallback only if a friend cannot install Tailscale.

## More Information

* [docs/friend-setup-windows.md](../friend-setup-windows.md)
* `templates/friend-setup-windows.md.tmpl`
* `scripts/bootstrap-cachyos.sh`
