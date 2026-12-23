"""Live host readiness and phased rollout progress probe (stdlib only)."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import stat
import subprocess

from .config import AppConfig, load_secrets
from .mods import validate_staged_mods

CORE_TOOLS = ("python3", "git", "curl", "tar", "taskset")
RUNTIME_SUBDIRS = ("steamcmd", "workshop", "server", "profiles", "backups")
SYSTEMD_UNITS = ("dayz-server.service", "dayz-backup.service", "dayz-backup.timer")
SECRET_PLACEHOLDERS = {
    "STEAM_USER": "your_steam_username",
    "ADMIN_PASSWORD": "change_me_admin_password",
    "RCON_PASSWORD": "change_me_rcon_password",
}
PHASE_TITLES = {
    1: "Phase 1: CachyOS Host & Tailscale Prep",
    2: "Phase 2: Vanilla Smoke Test",
    3: "Phase 3: TerjeMods Hardcore PvE",
    4: "Phase 4: Lifecycle & Backups",
}


@dataclass(frozen=True)
class StatusCheck:
    phase: int
    label: str
    state: str  # "PASS", "WARN", or "TODO"
    detail: str


def _check_cpuset_delegation() -> StatusCheck:
    path = Path(f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/cgroup.controllers")
    if not path.is_file():
        return StatusCheck(1, "cpuset cgroup delegation", "WARN", f"{path} not found")
    try:
        controllers = path.read_text(encoding="utf-8").split()
    except OSError as exc:
        return StatusCheck(1, "cpuset cgroup delegation", "WARN", str(exc))
    if "cpuset" in controllers:
        return StatusCheck(1, "cpuset cgroup delegation", "PASS", " ".join(controllers))
    return StatusCheck(
        1,
        "cpuset cgroup delegation",
        "TODO",
        "missing 'cpuset' in user slice (taskset fallback active; configure delegate.conf)",
    )


def _check_secrets(secrets_file: Path) -> StatusCheck:
    if not secrets_file.is_file():
        return StatusCheck(1, "secrets.env configured", "TODO", f"missing {secrets_file}")
    mode = stat.S_IMODE(secrets_file.stat().st_mode)
    if mode != 0o600:
        return StatusCheck(
            1,
            "secrets.env configured",
            "WARN",
            f"permissions are {oct(mode)} (expected 0o600)",
        )
    try:
        secrets = load_secrets(secrets_file)
    except Exception as exc:
        return StatusCheck(1, "secrets.env configured", "WARN", f"parse error: {exc}")

    pending: list[str] = []
    if not secrets.steam_user or secrets.steam_user == SECRET_PLACEHOLDERS["STEAM_USER"]:
        pending.append("STEAM_USER")
    if not secrets.admin_password or secrets.admin_password == SECRET_PLACEHOLDERS["ADMIN_PASSWORD"]:
        pending.append("ADMIN_PASSWORD")
    if not secrets.rcon_password or secrets.rcon_password == SECRET_PLACEHOLDERS["RCON_PASSWORD"]:
        pending.append("RCON_PASSWORD")

    if pending:
        return StatusCheck(
            1,
            "secrets.env configured",
            "TODO",
            f"chmod 600 OK; placeholder/empty values: {', '.join(pending)}",
        )
    return StatusCheck(1, "secrets.env configured", "PASS", "chmod 600 OK; placeholders replaced")


def _check_tailscale_mtu() -> StatusCheck:
    if not shutil.which("ip"):
        return StatusCheck(1, "tailscale0 MTU", "WARN", "'ip' command not found")
    res = subprocess.run(
        ["ip", "link", "show", "tailscale0"],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        return StatusCheck(1, "tailscale0 MTU", "WARN", "tailscale0 interface not visible")
    first_line = res.stdout.splitlines()[0] if res.stdout.splitlines() else ""
    tokens = first_line.split()
    if "mtu" in tokens:
        idx = tokens.index("mtu")
        if idx + 1 < len(tokens):
            mtu = tokens[idx + 1]
            state = "PASS" if mtu == "1280" else "WARN"
            return StatusCheck(1, "tailscale0 MTU", state, f"mtu {mtu} (recommended: 1280)")
    return StatusCheck(1, "tailscale0 MTU", "WARN", f"could not parse MTU from: {first_line}")


def _run_systemctl_user(*args: str) -> tuple[int, str]:
    if not shutil.which("systemctl"):
        return 127, "systemctl not found"
    res = subprocess.run(
        ["systemctl", "--user", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    out = (res.stdout or res.stderr).strip()
    return res.returncode, out


def _has_captured_files(directory: Path) -> list[str]:
    if not directory.is_dir():
        return []
    return sorted(
        str(p.relative_to(directory))
        for p in directory.rglob("*")
        if p.is_file() and p.name != "README.md"
    )


def collect_status(cfg: AppConfig) -> list[StatusCheck]:
    """Collect read-only readiness checks across Phases 1–4."""
    checks: list[StatusCheck] = []

    # Phase 1: Host & Tailscale
    missing_tools = [tool for tool in CORE_TOOLS if not shutil.which(tool)]
    if missing_tools:
        checks.append(StatusCheck(1, "Core CLI tools", "TODO", f"missing: {', '.join(missing_tools)}"))
    else:
        checks.append(StatusCheck(1, "Core CLI tools", "PASS", ", ".join(CORE_TOOLS)))

    checks.append(_check_cpuset_delegation())

    missing_dirs = [name for name in RUNTIME_SUBDIRS if not (cfg.paths.runtime_root / name).is_dir()]
    if missing_dirs:
        checks.append(
            StatusCheck(
                1,
                "Runtime directories",
                "TODO",
                f"missing under {cfg.paths.runtime_root}: {', '.join(missing_dirs)}",
            )
        )
    else:
        checks.append(StatusCheck(1, "Runtime directories", "PASS", str(cfg.paths.runtime_root)))

    steamcmd_bin = cfg.paths.steamcmd_dir / "steamcmd.sh"
    sdk_so = Path.home() / ".steam" / "sdk64" / "steamclient.so"
    if steamcmd_bin.is_file() and os.access(steamcmd_bin, os.X_OK):
        if sdk_so.exists():
            checks.append(StatusCheck(1, "SteamCMD & steamclient.so", "PASS", f"{steamcmd_bin} + {sdk_so}"))
        else:
            checks.append(
                StatusCheck(1, "SteamCMD & steamclient.so", "WARN", f"SteamCMD ready; missing symlink {sdk_so}")
            )
    else:
        checks.append(StatusCheck(1, "SteamCMD & steamclient.so", "TODO", f"missing executable {steamcmd_bin}"))

    checks.append(_check_secrets(cfg.paths.secrets_file))

    if cfg.access.tailscale_ipv4 and cfg.access.tailscale_ipv4 != "100.x.y.z":
        checks.append(StatusCheck(1, "server.toml tailscale_ipv4", "PASS", cfg.access.tailscale_ipv4))
    else:
        checks.append(
            StatusCheck(1, "server.toml tailscale_ipv4", "TODO", "still placeholder '100.x.y.z'")
        )

    systemd_dir = Path.home() / ".config" / "systemd" / "user"
    missing_units = [u for u in SYSTEMD_UNITS if not (systemd_dir / u).is_file()]
    if missing_units:
        checks.append(StatusCheck(1, "systemd --user units installed", "TODO", f"missing: {', '.join(missing_units)}"))
    else:
        checks.append(StatusCheck(1, "systemd --user units installed", "PASS", str(systemd_dir)))

    checks.append(_check_tailscale_mtu())

    # Phase 2: Vanilla Smoke Test
    dayz_bin = cfg.paths.server_dir / "DayZServer"
    if dayz_bin.is_file() and os.access(dayz_bin, os.X_OK):
        checks.append(StatusCheck(2, "DayZServer binary", "PASS", str(dayz_bin)))
    else:
        checks.append(StatusCheck(2, "DayZServer binary", "TODO", f"not installed at {dayz_bin}"))

    srv_cfg = cfg.paths.server_dir / "serverDZ.cfg"
    be_cfg = cfg.paths.battleye_dir / "beserver_x64.cfg"
    be_active = list(cfg.paths.battleye_dir.glob("beserver_x64_active_*.cfg")) if cfg.paths.battleye_dir.is_dir() else []
    if srv_cfg.is_file() and (be_cfg.is_file() or be_active):
        checks.append(StatusCheck(2, "Rendered server configs", "PASS", "serverDZ.cfg + BattlEye cfg present"))
    else:
        missing_cfgs = []
        if not srv_cfg.is_file():
            missing_cfgs.append("serverDZ.cfg")
        if not (be_cfg.is_file() or be_active):
            missing_cfgs.append("beserver_x64.cfg")
        checks.append(StatusCheck(2, "Rendered server configs", "TODO", f"missing: {', '.join(missing_cfgs)}"))

    vanilla_label = "true (ready for Phase 2 smoke test)" if cfg.server.vanilla_mode else "false (modded mode)"
    checks.append(StatusCheck(2, "server.vanilla_mode", "PASS", vanilla_label))

    # Phase 3: TerjeMods Hardcore PvE
    ws_url = cfg.mods_settings.workshop_collection_url
    if ws_url and "REPLACE_WITH_COLLECTION_ID" not in ws_url:
        checks.append(StatusCheck(3, "Workshop collection URL", "PASS", ws_url))
    else:
        checks.append(StatusCheck(3, "Workshop collection URL", "TODO", "still placeholder in config/server.toml"))

    staged_errors = validate_staged_mods(cfg)
    if not staged_errors:
        enabled_count = len([m for m in cfg.mods if m.enabled])
        checks.append(StatusCheck(3, "Staged mods & signatures", "PASS", f"{enabled_count} enabled mods valid"))
    else:
        checks.append(
            StatusCheck(3, "Staged mods & signatures", "TODO", f"{len(staged_errors)} issue(s); e.g. {staged_errors[0]}")
        )

    terje_captured = _has_captured_files(cfg.repo_root / "mission" / "profiles" / "TerjeSettings")
    nopvp_captured = _has_captured_files(cfg.repo_root / "mission" / "profiles" / "NoPvP")
    if terje_captured and nopvp_captured:
        checks.append(
            StatusCheck(
                3,
                "Captured mod defaults",
                "PASS",
                f"TerjeSettings ({len(terje_captured)}), NoPvP ({len(nopvp_captured)})",
            )
        )
    else:
        missing_cap = []
        if not terje_captured:
            missing_cap.append("TerjeSettings")
        if not nopvp_captured:
            missing_cap.append("NoPvP")
        checks.append(
            StatusCheck(
                3,
                "Captured mod defaults",
                "TODO",
                f"awaiting first modded boot + capture-defaults: {', '.join(missing_cap)}",
            )
        )

    # Phase 4: Lifecycle & Backups
    rc_srv, out_srv = _run_systemctl_user("is-active", "dayz-server.service")
    if rc_srv == 0:
        checks.append(StatusCheck(4, "dayz-server.service state", "PASS", out_srv or "active"))
    elif rc_srv == 127:
        checks.append(StatusCheck(4, "dayz-server.service state", "WARN", out_srv))
    else:
        checks.append(StatusCheck(4, "dayz-server.service state", "TODO", out_srv or "inactive"))

    rc_tmr, out_tmr = _run_systemctl_user("is-active", "dayz-backup.timer")
    if rc_tmr == 0:
        checks.append(StatusCheck(4, "dayz-backup.timer state", "PASS", out_tmr or "active"))
    elif rc_tmr == 127:
        checks.append(StatusCheck(4, "dayz-backup.timer state", "WARN", out_tmr))
    else:
        checks.append(StatusCheck(4, "dayz-backup.timer state", "TODO", out_tmr or "inactive"))

    archives = (
        sorted(cfg.paths.backups_dir.glob("dayz-backup-*.tar.gz"))
        if cfg.paths.backups_dir.is_dir()
        else []
    )
    if archives:
        checks.append(StatusCheck(4, "Persistence backups", "PASS", f"{len(archives)} archive(s), latest {archives[-1].name}"))
    else:
        checks.append(StatusCheck(4, "Persistence backups", "TODO", "no archives yet under backups/"))

    return checks


def format_status_report(checks: list[StatusCheck]) -> str:
    """Format status checks grouped by rollout phase."""
    lines: list[str] = ["Jupiter DayZ Server Rollout Status", "=" * 34]
    for phase in (1, 2, 3, 4):
        group = [c for c in checks if c.phase == phase]
        passed = sum(1 for c in group if c.state == "PASS")
        lines.append("")
        lines.append(f"{PHASE_TITLES[phase]} ({passed}/{len(group)} passed)")
        for item in group:
            lines.append(f"  [{item.state}] {item.label}: {item.detail}")
    return "\n".join(lines)
