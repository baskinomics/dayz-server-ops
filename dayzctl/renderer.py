"""Template rendering and launch-argument generation for DayZServer and clients."""

from __future__ import annotations

import html
import os
from pathlib import Path
from string import Template
import subprocess

from .config import AppConfig, Secrets
from .mods import split_mod_lists


def is_server_running() -> bool:
    """Return True if a DayZServer process appears active.

    Linux DayZServer renames its main thread comm from 'DayZServer' to 'enfMain',
    so match against the full command line (-f) instead of process name (-x).
    """
    try:
        res = subprocess.run(
            ["pgrep", "-f", r"(^|/)DayZServer([[:space:]]|$)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return res.returncode == 0
    except FileNotFoundError:
        return False


def _format_motd(lines: tuple[str, ...]) -> str:
    if not lines:
        return ""
    escaped = [line.replace('"', '\\"') for line in lines]
    return ",\n".join(f'    "{line}"' for line in escaped)


def render_server_cfg(cfg: AppConfig, secrets: Secrets) -> Path:
    """Render templates/serverDZ.cfg.tmpl into runtime/server/serverDZ.cfg."""
    tmpl_path = cfg.repo_root / "templates" / "serverDZ.cfg.tmpl"
    tmpl = Template(tmpl_path.read_text(encoding="utf-8"))

    rendered = tmpl.substitute(
        hostname=cfg.server.hostname,
        password=secrets.server_password,
        password_admin=secrets.admin_password,
        max_players=cfg.server.max_players,
        verify_signatures=cfg.server.verify_signatures,
        force_same_build=cfg.server.force_same_build,
        disable_voip=cfg.hardcore.disable_voip,
        von_codec_quality=cfg.hardcore.von_codec_quality,
        disable_3rd_person=cfg.hardcore.disable_3rd_person,
        disable_crosshair=cfg.hardcore.disable_crosshair,
        disable_personal_light=cfg.hardcore.disable_personal_light,
        lighting_config=cfg.hardcore.lighting_config,
        enable_cfg_gameplay_file=cfg.hardcore.enable_cfg_gameplay_file,
        server_time=cfg.server.server_time,
        server_time_acceleration=cfg.server.server_time_acceleration,
        server_night_time_acceleration=cfg.server.server_night_time_acceleration,
        server_time_persistent=cfg.server.server_time_persistent,
        instance_id=cfg.server.instance_id,
        storage_auto_fix=cfg.server.storage_auto_fix,
        steam_query_port=cfg.server.steam_query_port,
        motd_items=_format_motd(cfg.server.motd),
        mission=cfg.server.mission,
    )

    out_path = cfg.paths.server_dir / "serverDZ.cfg"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    return out_path


def render_battleye_cfg(cfg: AppConfig, secrets: Secrets, *, force: bool = False) -> Path:
    """Render beserver_x64.cfg and remove stale beserver_x64_active_*.cfg files."""
    if is_server_running() and not force:
        raise RuntimeError(
            "DayZServer is currently running; refusing to overwrite live BattlEye config (stop server or pass --force)."
        )

    be_dir = cfg.paths.battleye_dir
    be_dir.mkdir(parents=True, exist_ok=True)

    for stale in be_dir.glob("beserver_x64_active_*.cfg"):
        stale.unlink()

    tmpl_path = cfg.repo_root / "templates" / "beserver_x64.cfg.tmpl"
    tmpl = Template(tmpl_path.read_text(encoding="utf-8"))
    rendered = tmpl.substitute(
        rcon_password=secrets.rcon_password,
        rcon_port=cfg.server.rcon_port,
    )

    out_path = be_dir / "beserver_x64.cfg"
    out_path.write_text(rendered, encoding="utf-8")
    os.chmod(out_path, 0o600)
    return out_path


def build_server_launch_args(cfg: AppConfig, *, vanilla: bool = False) -> list[str]:
    """Build exact CLI argument list for ./DayZServer."""
    use_vanilla = vanilla or cfg.server.vanilla_mode
    client_server, server_only = split_mod_lists(cfg.mods)

    args = [
        "-config=serverDZ.cfg",
        f"-port={cfg.server.port}",
        f"-BEpath={cfg.paths.battleye_dir}",
        f"-profiles={cfg.paths.profiles_dir}",
        f"-cpuCount={cfg.server.cpu_count}",
        f"-limitFPS={cfg.server.limit_fps}",
        "-dologs",
        "-adminlog",
        "-netlog",
        "-freezecheck",
    ]
    if not use_vanilla:
        if client_server:
            mod_arg = ";".join(f"mods/{slug}" for slug in client_server)
            args.append(f"-mod={mod_arg}")
        if server_only:
            smod_arg = ";".join(f"mods/{slug}" for slug in server_only)
            args.append(f"-serverMod={smod_arg}")
    return args


def build_client_launch_args(
    cfg: AppConfig,
    host: str | None = None,
    *,
    mode: str = "proton",
    remote: bool = False,
    vanilla: bool = False,
) -> str:
    """Build matching client launch options string (excludes server_only mods)."""
    if mode not in {"proton", "slug"}:
        raise ValueError(f"Unsupported client-args mode '{mode}' (expected 'proton' or 'slug')")

    use_vanilla = vanilla or cfg.server.vanilla_mode
    target_host = host if host is not None else (cfg.access.tailscale_ipv4 if remote else "127.0.0.1")

    client_mods = [mod for mod in cfg.mods if mod.enabled and mod.role == "client_server"]
    parts: list[str] = []
    if not use_vanilla and client_mods:
        if mode == "proton":
            mod_paths = [
                f"Z:{(cfg.paths.client_workshop_dir / mod.id).as_posix()}"
                for mod in client_mods
            ]
            parts.append(f"-mod={';'.join(mod_paths)}")
        else:
            parts.append(f"-mod={';'.join(mod.slug for mod in client_mods)}")
    parts.append(f"-connect={target_host}")
    parts.append(f"-port={cfg.server.port}")
    return " ".join(parts)


def render_friend_guide(cfg: AppConfig, output_path: Path | None = None) -> Path:
    """Render docs/friend-setup-windows.md from template + server.toml + mods.toml."""
    tmpl_path = cfg.repo_root / "templates" / "friend-setup-windows.md.tmpl"
    tmpl = Template(tmpl_path.read_text(encoding="utf-8"))

    client_mods = [mod for mod in cfg.mods if mod.enabled and mod.role == "client_server"]
    mod_bullets = "\n".join(f"- `{mod.slug}` (`{mod.id}`)" for mod in client_mods)

    rendered = tmpl.substitute(
        tailscale_ipv4=cfg.access.tailscale_ipv4,
        port=cfg.server.port,
        workshop_collection_url=cfg.mods_settings.workshop_collection_url,
        mod_count=len(client_mods),
        mod_bullets=mod_bullets,
    )

    out_path = output_path or (cfg.repo_root / "docs" / "friend-setup-windows.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    return out_path


def render_friend_guide_html(cfg: AppConfig, output_path: Path | None = None) -> Path:
    """Render standalone HTML visual guide docs/friend-setup-windows.html from template."""
    tmpl_path = cfg.repo_root / "templates" / "friend-setup-windows.html.tmpl"
    tmpl = Template(tmpl_path.read_text(encoding="utf-8"))

    client_mods = [mod for mod in cfg.mods if mod.enabled and mod.role == "client_server"]
    mod_chips_lines: list[str] = []
    for idx, mod in enumerate(client_mods, start=1):
        slug = html.escape(mod.slug, quote=True)
        mod_id = html.escape(mod.id, quote=True)
        mod_chips_lines.append(
            f'        <li class="mod-chip"><span class="mod-order">{idx}</span>'
            f'<span><span class="mod-name mono">{slug}</span>'
            f'<span class="mod-id mono">{mod_id}</span></span></li>'
        )
    mod_chips_html = "\n".join(mod_chips_lines)

    ws_url = cfg.mods_settings.workshop_collection_url
    if ws_url and "REPLACE_WITH_COLLECTION_ID" not in ws_url:
        escaped_url = html.escape(ws_url, quote=True)
        collection_cta_html = (
            f'<a class="cta-btn" href="{escaped_url}" target="_blank" '
            'rel="noopener noreferrer">Open Steam Workshop Collection</a>'
        )
    else:
        collection_cta_html = (
            '<span class="cta-pending">Collection link pending — ask the host for the Steam Workshop Collection URL</span>'
        )

    rendered = tmpl.substitute(
        tailscale_ipv4=html.escape(cfg.access.tailscale_ipv4, quote=True),
        port=html.escape(str(cfg.server.port), quote=True),
        workshop_collection_url=html.escape(ws_url, quote=True),
        mod_count=str(len(client_mods)),
        mod_chips_html=mod_chips_html,
        collection_cta_html=collection_cta_html,
    )

    out_path = output_path or (cfg.repo_root / "docs" / "friend-setup-windows.html")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    return out_path
