"""CLI entrypoint: python3 -m dayzctl <subcommand>."""

from __future__ import annotations

import argparse
import subprocess
import sys

from .backup import create_backup
from .config import load_config, load_secrets, validate_settings
from .mission import capture_defaults, sync_mission_overlays, sync_profiles, validate_mission_files
from .mods import sync_all_mods, validate_mod_manifest, validate_staged_mods
from .renderer import (
    build_client_launch_args,
    build_server_launch_args,
    is_server_running,
    render_battleye_cfg,
    render_server_cfg,
)
from .steam import update_mods, update_server


def _systemctl_user(action: str) -> None:
    subprocess.run(["systemctl", "--user", action, "dayz-server.service"], check=True)


def _cmd_validate(args: argparse.Namespace) -> int:
    cfg = load_config()
    errors: list[str] = []
    errors.extend(validate_settings(cfg))
    errors.extend(validate_mod_manifest(cfg.mods))
    errors.extend(validate_mission_files(cfg.repo_root))
    if args.runtime:
        errors.extend(validate_staged_mods(cfg))

    if errors:
        print("Validation failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    scope = "repo + runtime" if args.runtime else "repo"
    print(f"Validation OK ({scope}): {len([m for m in cfg.mods if m.enabled])} enabled mods, XML/JSON valid.")
    return 0


def _cmd_render(args: argparse.Namespace) -> int:
    cfg = load_config()
    secrets = load_secrets(cfg.paths.secrets_file)
    srv_cfg = render_server_cfg(cfg, secrets)
    be_cfg = render_battleye_cfg(cfg, secrets, force=args.force)
    print(f"Rendered {srv_cfg}")
    print(f"Rendered {be_cfg}")
    return 0


def _cmd_sync(args: argparse.Namespace) -> int:
    cfg = load_config()
    errors = validate_settings(cfg) + validate_mod_manifest(cfg.mods) + validate_mission_files(cfg.repo_root)
    if errors:
        raise ValueError("Pre-sync validation failed:\n- " + "\n- ".join(errors))

    secrets = load_secrets(cfg.paths.secrets_file)
    if not args.skip_mods:
        staged, copied_keys, pruned_keys = sync_all_mods(cfg)
        print(f"Staged {len(staged)} mods; copied {len(copied_keys)} keys, pruned {len(pruned_keys)} keys.")

    srv_cfg = render_server_cfg(cfg, secrets)
    be_cfg = render_battleye_cfg(cfg, secrets, force=args.force)
    overlays = sync_mission_overlays(cfg)
    profiles = sync_profiles(cfg)
    print(f"Rendered {srv_cfg} and {be_cfg}")
    print(f"Synced {len(overlays)} mission overlay files and {len(profiles)} profile files.")
    return 0


def _cmd_capture_defaults(_: argparse.Namespace) -> int:
    cfg = load_config()
    captured = capture_defaults(cfg)
    print(f"Captured {len(captured)} profile config files into mission/profiles/.")
    for path in captured:
        print(f"  - {path.relative_to(cfg.repo_root)}")
    return 0


def _cmd_update_mods(args: argparse.Namespace) -> int:
    cfg = load_config()
    secrets = load_secrets(cfg.paths.secrets_file)
    update_mods(cfg, secrets, force=args.force)
    staged, copied_keys, pruned_keys = sync_all_mods(cfg)
    print(f"Updated and staged {len(staged)} mods; copied {len(copied_keys)} keys, pruned {len(pruned_keys)} keys.")
    return 0


def _cmd_update_server(args: argparse.Namespace) -> int:
    cfg = load_config()
    secrets = load_secrets(cfg.paths.secrets_file)

    was_running = is_server_running()
    if cfg.storage_dir.is_dir() or cfg.paths.profiles_dir.is_dir():
        archive, _ = create_backup(cfg)
        print(f"Pre-update backup created: {archive}")

    if was_running:
        _systemctl_user("stop")

    update_server(cfg, secrets, force=args.force)
    render_server_cfg(cfg, secrets)
    render_battleye_cfg(cfg, secrets, force=args.force)
    sync_mission_overlays(cfg)
    sync_profiles(cfg)
    print("Server binary updated and configuration synced.")

    if was_running and not args.no_restart:
        _systemctl_user("start")
        print("Restarted dayz-server.service.")
    return 0


def _cmd_backup(_: argparse.Namespace) -> int:
    cfg = load_config()
    archive, removed = create_backup(cfg)
    print(f"Backup created: {archive} (pruned {len(removed)} old archives)")
    return 0


def _cmd_server_args(args: argparse.Namespace) -> int:
    cfg = load_config()
    launch_args = build_server_launch_args(cfg)
    if args.nul:
        sys.stdout.write("\0".join(launch_args) + "\0")
    else:
        print(" ".join(launch_args))
    return 0


def _cmd_client_args(args: argparse.Namespace) -> int:
    cfg = load_config()
    print(build_client_launch_args(cfg, host=args.host))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dayzctl",
        description="Manage Jupiter DayZ Standalone hardcore PvE dedicated server.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate config, mod order, XML/JSON (and optionally runtime).")
    p_val.add_argument("--runtime", action="store_true", help="Also verify staged mod dirs, casing, and signatures.")
    p_val.set_defaults(func=_cmd_validate)

    p_ren = sub.add_parser("render", help="Render serverDZ.cfg and beserver_x64.cfg.")
    p_ren.add_argument("--force", action="store_true", help="Overwrite BattlEye config even if server appears running.")
    p_ren.set_defaults(func=_cmd_render)

    p_sync = sub.add_parser("sync", help="Stage mods, sync keys, render configs, and deploy mission/profile overlays.")
    p_sync.add_argument("--skip-mods", action="store_true", help="Skip staging mods and syncing keys.")
    p_sync.add_argument("--force", action="store_true", help="Overwrite BattlEye config even if server appears running.")
    p_sync.set_defaults(func=_cmd_sync)

    p_cap = sub.add_parser("capture-defaults", help="Copy generated profile configs into mission/profiles/ for Git.")
    p_cap.set_defaults(func=_cmd_capture_defaults)

    p_umods = sub.add_parser("update-mods", help="Batch-fetch Workshop mods via SteamCMD and stage them.")
    p_umods.add_argument("--force", action="store_true", help="Proceed even if desktop Steam appears running.")
    p_umods.set_defaults(func=_cmd_update_mods)

    p_usrv = sub.add_parser("update-server", help="Backup, update AppID 223350 via SteamCMD, sync configs.")
    p_usrv.add_argument("--force", action="store_true", help="Proceed even if desktop Steam appears running.")
    p_usrv.add_argument("--no-restart", action="store_true", help="Do not restart dayz-server.service afterward.")
    p_usrv.set_defaults(func=_cmd_update_server)

    p_bkp = sub.add_parser("backup", help="Create timestamped persistence/profiles backup archive.")
    p_bkp.set_defaults(func=_cmd_backup)

    p_sargs = sub.add_parser("server-args", help="Print DayZServer launch arguments.")
    p_sargs.add_argument("--nul", action="store_true", help="NUL-delimit arguments for safe shell array loading.")
    p_sargs.set_defaults(func=_cmd_server_args)

    p_cargs = sub.add_parser("client-args", help="Print matching client launch arguments.")
    p_cargs.add_argument("--host", default=None, help="Server host/IP (defaults to 127.0.0.1).")
    p_cargs.set_defaults(func=_cmd_client_args)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
