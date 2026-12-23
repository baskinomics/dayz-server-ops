# Joining Jupiter Hardcore PvE (Windows Setup Guide)

This guide walks Windows players through connecting to our private **Chernarus Hardcore PvE (TerjeMods)** DayZ server via **Tailscale Node Sharing** — no port forwarding or public server browser required.

> **Privacy note:** Accepting the Tailscale Node Share only routes traffic destined for Jupiter's single `100.122.119.29` address. Your normal internet, Discord, and other games are completely unaffected.

---

## Step 1: Install Tailscale & Accept the Invite

1. Download and install Tailscale for Windows: <https://tailscale.com/download/windows>
2. Sign in using a free account (Google, Microsoft, GitHub, etc.).
3. Open the **Node Share invite link** I sent you and accept the share for **Jupiter**.
4. Right-click the Tailscale icon in your Windows system tray → **Network Devices** → confirm **Jupiter** appears and note its IPv4 address (`100.122.119.29`).

---

## Step 2: Subscribe to the Mod Collection

1. Open our Steam Workshop Collection link: `https://steamcommunity.com/sharedfiles/filedetails/?id=REPLACE_WITH_COLLECTION_ID`
2. Click **Subscribe to all**.
3. Wait for Steam to finish downloading all items before launching DayZ.

Mods included in the collection (8):
- `@cf` (`1559212036`)
- `@community-online-tools` (`1564026768`)
- `@terje-core` (`3649957186`)
- `@terje-compatibility-cot` (`3649959707`)
- `@terje-medicine` (`3649957536`)
- `@terje-skills` (`3649958397`)
- `@terje-radiation` (`3649958757`)
- `@terje-startscreen` (`3649959402`)

*(Load order matters — let the official DayZ Launcher handle it cleanly below.)*

---

## Step 3: Connect to the Server

> **Usually use DZSA Launcher?** Private Tailscale servers are not listed on `dayzsalauncher.com`, so Jupiter will not appear in DZSA Launcher. Launch **DayZ from Steam** to use the built-in Official DayZ Launcher for Jupiter — it will not interfere with DZSA or your other servers.

### Option A: Official DayZ Launcher (Recommended)
1. Open Steam → launch **DayZ** (select *Play DayZ*).
2. Go to the **Mods** tab and enable all 8 mods listed above (save them as a preset, e.g., `Jupiter Terje PvE`).
3. Go to the **Parameters** tab → **Client** section (do **not** use **Servers → Direct Connect**, which relies on Steam's server browser and often fails on private Tailscale IPs):
   - Check **Server Address** and enter: `100.122.119.29`
   - Check **Server Port** and enter: `2302`
4. Click **Play** (bottom-left) to connect directly to the server with your mod preset loaded.

### Option B: Steam Launch Options (Advanced)
Bare `-mod=` launch options on Windows do **not** resolve lowercase server slugs like `@terje-core` automatically — they require matching `!Workshop/@<Exact Workshop Title>` folder names (or custom symlinks). Prefer **Option A** above unless you have already mapped the exact `!Workshop/` folder names.

If you have matching `@` folder names, connect with:
`-connect=100.122.119.29 -port=2302` alongside your `-mod=!Workshop/@...` list.

---

## Server Rules (Quick Summary)
- **Strict PvE:** No PvP, looting player bodies maliciously, or sabotaging bases.
- **Hardcore settings:** 1PP only, no crosshair, dark nights, complex medical/disease mechanics (`TerjeMedicine`), radiation zones (`TerjeRadiation`), and skill progression (`TerjeSkills`).

---

## Troubleshooting

- **"Connecting failed" / Timeout:**
  - Confirm Tailscale is **Connected** in the system tray and **Jupiter** shows as online.
  - Double-check you typed the **IPv4** address (`100.122.119.29`), **not** an IPv6 address.
  - Confirm the server is currently running on Jupiter.
- **BattlEye kick / "Client Not Responding":**
  - Allow `DayZ_x64.exe` and `BEService` through **Windows Defender Firewall** (both Private and Public networks).
  - Test direct peer-to-peer connectivity from PowerShell/Command Prompt:
    ```powershell
    tailscale ping 100.122.119.29
    ```
    You want to see `via <ip>:<port>` (direct), not `via DERP(...)` (relay). Let me know if it stays stuck on `DERP` so we can check NAT/UDP routing.
- **Signature / Mod mismatch kick:**
  - In the DayZ Launcher **Mods** tab, right-click the affected mod → **Repair**, then reconnect.
