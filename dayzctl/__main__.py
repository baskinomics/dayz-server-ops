"""CLI entrypoint: python3 -m dayzctl <subcommand>."""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

from .adr import create_adr, list_adrs, update_adr_index, validate_adrs
from .backup import create_backup
from .commits import SPEC_URL as COMMIT_SPEC_URL, validate_commit_file, validate_commit_message
from .config import load_config, load_secrets, validate_settings
from .mission import capture_defaults, sync_mission_overlays, sync_profiles, validate_mission_files
from .mods import sync_all_mods, sync_staged_keys, validate_mod_manifest, validate_staged_mods
from .renderer import (
    build_client_launch_args,
    build_server_launch_args,
    is_server_running,
    render_battleye_cfg,
    render_friend_guide,
    render_friend_guide_html,
    render_server_cfg,
)
from .status import collect_status, format_status_report
from .steam import update_mods, update_server


def _systemctl_user(action: str) -> None:
    subprocess.run(["systemctl", "--user", action, "dayz-server.service"], check=True)


def _cmd_validate(args: argparse.Namespace) -> int:
    cfg = load_config()
    vanilla = cfg.server.vanilla_mode or args.vanilla
    errors: list[str] = []
    errors.extend(validate_settings(cfg))
    errors.extend(validate_mod_manifest(cfg.mods))
    errors.extend(validate_mission_files(cfg.repo_root))
    errors.extend(validate_adrs(cfg.repo_root))
    if args.runtime and not vanilla:
        errors.extend(validate_staged_mods(cfg))

    if errors:
        print("Validation failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    scope = "repo + runtime" if args.runtime else "repo"
    mode_note = ", vanilla mode" if vanilla else ""
    print(
        f"Validation OK ({scope}{mode_note}): "
        f"{len([m for m in cfg.mods if m.enabled])} enabled mods, XML/JSON/ADRs valid."
    )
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
    vanilla = cfg.server.vanilla_mode or args.vanilla
    errors = validate_settings(cfg) + validate_mod_manifest(cfg.mods) + validate_mission_files(cfg.repo_root)
    if errors:
        raise ValueError("Pre-sync validation failed:\n- " + "\n- ".join(errors))

    secrets = load_secrets(cfg.paths.secrets_file)

    if not args.no_backup and not vanilla and (cfg.storage_dir.is_dir() or cfg.paths.profiles_dir.is_dir()):
        archive, _ = create_backup(cfg)
        print(f"Pre-sync backup created: {archive}")

    if vanilla:
        srv_cfg = render_server_cfg(cfg, secrets)
        be_cfg = render_battleye_cfg(cfg, secrets, force=args.force)
        print(f"Rendered {srv_cfg} and {be_cfg}")
        print("Vanilla mode active: skipped staging mods, mission overlays, and profile configs.")
        return 0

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

    if cfg.server.vanilla_mode:
        print("Server binary updated and configs rendered (vanilla_mode = true: skipped overlays/profiles).")
    else:
        sync_mission_overlays(cfg)
        sync_profiles(cfg)
        copied_keys, pruned_keys = sync_staged_keys(cfg)
        print(f"Re-synced staged mod keys (copied {len(copied_keys)}, pruned {len(pruned_keys)}).")
        staged_errors = validate_staged_mods(cfg)
        if staged_errors:
            if was_running and not args.no_restart:
                raise RuntimeError(
                    "Staged mod validation failed after server update; refusing to restart:\n- "
                    + "\n- ".join(staged_errors)
                )
            print("Warning: staged mod validation issues detected:", file=sys.stderr)
            for err in staged_errors:
                print(f"  - {err}", file=sys.stderr)
        print("Server binary updated and configuration synced.")

    if was_running and not args.no_restart:
        _systemctl_user("start")
        print("Restarted dayz-server.service.")
    return 0


def _cmd_backup(args: argparse.Namespace) -> int:
    if args.if_running and not is_server_running():
        print("Server is not running; skipping scheduled backup.")
        return 0
    cfg = load_config()
    archive, removed = create_backup(cfg)
    print(f"Backup created: {archive} (pruned {len(removed)} old archives)")
    return 0


def _cmd_server_args(args: argparse.Namespace) -> int:
    cfg = load_config()
    launch_args = build_server_launch_args(cfg, vanilla=args.vanilla)
    if args.nul:
        sys.stdout.write("\0".join(launch_args) + "\0")
    else:
        print(" ".join(launch_args))
    return 0


def _cmd_client_args(args: argparse.Namespace) -> int:
    cfg = load_config()
    print(
        build_client_launch_args(
            cfg,
            host=args.host,
            mode=args.mode,
            remote=args.remote,
            vanilla=args.vanilla,
        )
    )
    return 0


def _cmd_render_friend_guide(_: argparse.Namespace) -> int:
    cfg = load_config()
    md_path = render_friend_guide(cfg)
    html_path = render_friend_guide_html(cfg)
    print(f"Rendered {md_path}")
    print(f"Rendered {html_path}")
    return 0


def _cmd_adr(args: argparse.Namespace) -> int:
    cfg = load_config()
    if args.adr_command == "list":
        records = list_adrs(cfg.repo_root)
        if not records:
            print("No ADRs found under docs/decisions/.")
            return 0
        for rec in records:
            print(f"{rec.number:04d}  [{rec.status}]  {rec.date}  {rec.title} ({rec.filename})")
        return 0
    if args.adr_command == "new":
        out_path = create_adr(
            cfg.repo_root,
            args.title,
            status=args.status,
            decision_makers=args.decision_makers,
            adr_date=args.date,
        )
        print(f"Created {out_path.relative_to(cfg.repo_root)} and updated docs/decisions/README.md")
        return 0
    if args.adr_command == "index":
        readme_path = update_adr_index(cfg.repo_root)
        print(f"Updated {readme_path.relative_to(cfg.repo_root)}")
        return 0
    raise ValueError(f"Unsupported adr subcommand: {args.adr_command}")


def _cmd_check_commit(args: argparse.Namespace) -> int:
    has_file = args.file is not None
    has_msg = args.message is not None
    if has_file == has_msg:
        raise ValueError("Provide exactly one of <file> or --message/-m.")

    if has_file:
        errors = validate_commit_file(Path(args.file))
    else:
        errors = validate_commit_message(args.message)

    if errors:
        print(f"Commit message rejected (Conventional Commits v1.0.0: {COMMIT_SPEC_URL}):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    if not args.quiet:
        print("Commit message OK (Conventional Commits v1.0.0).")
    return 0


def _cmd_status(_: argparse.Namespace) -> int:
    cfg = load_config()
    print(format_status_report(collect_status(cfg)))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dayzctl",
        description="Manage Jupiter DayZ Standalone hardcore PvE dedicated server.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate config, mod order, XML/JSON (and optionally runtime).")
    p_val.add_argument("--runtime", action="store_true", help="Also verify staged mod dirs, casing, and signatures.")
    p_val.add_argument("--vanilla", action="store_true", help="Skip staged mod checks for vanilla smoke testing.")
    p_val.set_defaults(func=_cmd_validate)

    p_ren = sub.add_parser("render", help="Render serverDZ.cfg and beserver_x64.cfg.")
    p_ren.add_argument("--force", action="store_true", help="Overwrite BattlEye config even if server appears running.")
    p_ren.set_defaults(func=_cmd_render)

    p_sync = sub.add_parser("sync", help="Stage mods, sync keys, render configs, and deploy mission/profile overlays.")
    p_sync.add_argument("--skip-mods", action="store_true", help="Skip staging mods and syncing keys.")
    p_sync.add_argument("--vanilla", action="store_true", help="Render configs only (skip mods, overlays, and profiles).")
    p_sync.add_argument("--no-backup", action="store_true", help="Skip pre-sync backup snapshot.")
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
    p_bkp.add_argument("--if-running", action="store_true", help="Skip backup when DayZServer is not running.")
    p_bkp.set_defaults(func=_cmd_backup)

    p_sargs = sub.add_parser("server-args", help="Print DayZServer launch arguments.")
    p_sargs.add_argument("--nul", action="store_true", help="NUL-delimit arguments for safe shell array loading.")
    p_sargs.add_argument("--vanilla", action="store_true", help="Omit -mod= and -serverMod= arguments.")
    p_sargs.set_defaults(func=_cmd_server_args)

    p_cargs = sub.add_parser("client-args", help="Print matching client launch arguments.")
    p_cargs.add_argument("--host", default=None, help="Server host/IP (overrides --remote and default 127.0.0.1).")
    p_cargs.add_argument("--remote", action="store_true", help="Use access.tailscale_ipv4 from config/server.toml.")
    p_cargs.add_argument(
        "--mode",
        choices=["proton", "slug"],
        default="proton",
        help="Output mod paths as Proton Z:/ Workshop paths (default) or @slug names.",
    )
    p_cargs.add_argument("--vanilla", action="store_true", help="Omit -mod= argument.")
    p_cargs.set_defaults(func=_cmd_client_args)

    p_fguide = sub.add_parser("render-friend-guide", help="Render docs/friend-setup-windows.{md,html} from server/mods config.")
    p_fguide.set_defaults(func=_cmd_render_friend_guide)

    p_adr = sub.add_parser("adr", help="Manage MADR 4.0 architectural decision records under docs/decisions/.")
    adr_sub = p_adr.add_subparsers(dest="adr_command", required=True)
    adr_sub.add_parser("list", help="List all ADRs with status and date.")
    p_adr_new = adr_sub.add_parser("new", help="Create the next numbered MADR 4.0 record and update the index.")
    p_adr_new.add_argument("title", help="Short decision title.")
    p_adr_new.add_argument("--status", default="proposed", help="Initial ADR status (default: proposed).")
    p_adr_new.add_argument("--decision-makers", default="", help="Comma-separated decision makers.")
    p_adr_new.add_argument("--date", default=None, help="Override date (YYYY-MM-DD, defaults to today).")
    adr_sub.add_parser("index", help="Regenerate the ADR index table in docs/decisions/README.md.")
    p_adr.set_defaults(func=_cmd_adr)

    p_cc = sub.add_parser("check-commit", help="Validate a commit message against Conventional Commits v1.0.0.")
    p_cc.add_argument("file", nargs="?", default=None, help="Path to commit message file (e.g. .git/COMMIT_EDITMSG).")
    p_cc.add_argument("-m", "--message", default=None, help="Inline commit message string to validate.")
    p_cc.add_argument("-q", "--quiet", action="store_true", help="Suppress output when the message is valid.")
    p_cc.set_defaults(func=_cmd_check_commit)

    p_stat = sub.add_parser("status", help="Show live host readiness and Phase 1-4 rollout status.")
    p_stat.set_defaults(func=_cmd_status)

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
