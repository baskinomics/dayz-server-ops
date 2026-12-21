"""SteamCMD orchestration with desktop Steam session safety guard."""

from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile

from .config import AppConfig, Secrets
from .mods import WORKSHOP_APP_ID, validate_mod_manifest


def is_desktop_steam_running() -> bool:
    """Return True if a desktop Steam client process is running."""
    try:
        res = subprocess.run(
            ["pgrep", "-x", "steam"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return res.returncode == 0
    except FileNotFoundError:
        return False


def guard_desktop_steam(*, force: bool = False) -> None:
    """Abort before SteamCMD login if desktop Steam is running (prevents session kick)."""
    if is_desktop_steam_running() and not force:
        raise RuntimeError(
            "Desktop Steam client appears to be running. Close Steam first so SteamCMD "
            "does not kick your active session (or re-run with --force)."
        )


def write_workshop_runscript(cfg: AppConfig, steam_user: str, script_path: Path) -> Path:
    """Generate a single-login batched SteamCMD runscript for all enabled mods."""
    errors = validate_mod_manifest(cfg.mods)
    if errors:
        raise ValueError("Mod manifest validation failed:\n- " + "\n- ".join(errors))

    enabled_ids = [mod.id for mod in cfg.mods if mod.enabled]
    lines = [
        "@ShutdownOnFailedCommand 1",
        "@NoPromptForPassword 0",
        f'force_install_dir "{cfg.paths.workshop_dir}"',
        f"login {steam_user}",
    ]
    for mod_id in enabled_ids:
        lines.append(f"workshop_download_item {WORKSHOP_APP_ID} {mod_id} validate")
    lines.append("quit")

    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return script_path


def _fetch_script(cfg: AppConfig) -> Path:
    return cfg.repo_root / "scripts" / "steamcmd-fetch.sh"


def update_server(cfg: AppConfig, secrets: Secrets, *, force: bool = False) -> None:
    """Update DayZ Dedicated Server (AppID 223350) via scripts/steamcmd-fetch.sh."""
    guard_desktop_steam(force=force)
    if not secrets.steam_user:
        raise ValueError("STEAM_USER is empty in secrets.env")

    cfg.paths.server_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            str(_fetch_script(cfg)),
            "server",
            str(cfg.paths.server_dir),
            secrets.steam_user,
        ],
        check=True,
    )


def update_mods(cfg: AppConfig, secrets: Secrets, *, force: bool = False) -> None:
    """Fetch all enabled Workshop mods (AppID 221100) in a single SteamCMD login session."""
    if cfg.mods_settings.source != "steamcmd":
        raise RuntimeError(
            f"update-mods requires mods.source = 'steamcmd' (currently '{cfg.mods_settings.source}')"
        )
    guard_desktop_steam(force=force)
    if not secrets.steam_user:
        raise ValueError("STEAM_USER is empty in secrets.env")

    cfg.paths.workshop_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        prefix="dayz_steamcmd_",
        suffix=".txt",
        delete=False,
    ) as tmp:
        script_path = Path(tmp.name)

    try:
        write_workshop_runscript(cfg, secrets.steam_user, script_path)
        subprocess.run(
            [
                str(_fetch_script(cfg)),
                "runscript",
                str(script_path),
            ],
            check=True,
        )
    finally:
        script_path.unlink(missing_ok=True)
