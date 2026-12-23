# NoPvP (PvE Player Damage Blocker)

Leave this directory free of a starter `NoPvPConfig.json` before the first modded server boot so `NoPvP` (`3716852438`) generates its real upstream defaults under `~/.local/share/dayz-server/profiles/NoPvP/`.

## Initial Capture Workflow

1. **Verify mod role on Steam Workshop (`3716852438`):** Confirm whether the active build runs purely as `server_only` (`-serverMod`) or requires `client_server` (`-mod`).
   - If it requires `client_server`, change `role = "client_server"` in `config/mods.toml`, add it to your Steam Workshop Collection, and re-run:
     ```bash
     python3 -m dayzctl render-friend-guide
     ```
2. Boot the server once with `@nopvp` enabled so it generates `runtime/profiles/NoPvP/NoPvPConfig.json`.
3. Stop the server cleanly (`systemctl --user stop dayz-server`).
4. Pull the generated default config into Git:
   ```bash
   python3 -m dayzctl capture-defaults
   ```
5. Review and tune `mission/profiles/NoPvP/NoPvPConfig.json`, validate with `python3 -m dayzctl validate`, deploy with `python3 -m dayzctl sync`, and test friendly-fire shots/melee alongside `TerjeMedicine` (confirming infected, wildlife, diseases, radiation, and cold remain lethal).
