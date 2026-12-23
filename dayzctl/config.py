"""Configuration and secrets loading using Python stdlib tomllib."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import tomllib


@dataclass(frozen=True)
class ServerSettings:
    hostname: str
    mission: str
    port: int
    steam_query_port: int
    rcon_port: int
    max_players: int
    verify_signatures: int
    force_same_build: int
    cpu_count: int
    limit_fps: int
    server_time: str
    server_time_acceleration: int
    server_night_time_acceleration: int
    server_time_persistent: int
    instance_id: int
    storage_auto_fix: int
    vanilla_mode: bool = False
    motd: tuple[str, ...] = ()


@dataclass(frozen=True)
class HardcoreSettings:
    disable_3rd_person: int
    disable_crosshair: int
    disable_personal_light: int
    lighting_config: int
    enable_cfg_gameplay_file: int
    disable_voip: int
    von_codec_quality: int


@dataclass(frozen=True)
class PathsSettings:
    runtime_root: Path
    client_workshop_dir: Path

    @property
    def steamcmd_dir(self) -> Path:
        return self.runtime_root / "steamcmd"

    @property
    def workshop_dir(self) -> Path:
        return self.runtime_root / "workshop"

    @property
    def server_dir(self) -> Path:
        return self.runtime_root / "server"

    @property
    def server_mods_dir(self) -> Path:
        return self.server_dir / "mods"

    @property
    def keys_dir(self) -> Path:
        return self.server_dir / "keys"

    @property
    def managed_keys_file(self) -> Path:
        return self.server_dir / "keys" / ".managed_keys.json"

    @property
    def battleye_dir(self) -> Path:
        return self.server_dir / "battleye"

    @property
    def profiles_dir(self) -> Path:
        return self.runtime_root / "profiles"

    @property
    def backups_dir(self) -> Path:
        return self.runtime_root / "backups"

    @property
    def secrets_file(self) -> Path:
        return self.runtime_root / "secrets.env"


@dataclass(frozen=True)
class ModsSettings:
    source: str
    stage_mode: str
    workshop_collection_url: str


@dataclass(frozen=True)
class AccessSettings:
    tailscale_ipv4: str


@dataclass(frozen=True)
class BackupSettings:
    retention_count: int


@dataclass(frozen=True)
class ModEntry:
    id: str
    slug: str
    role: str
    enabled: bool = True
    requires: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class AppConfig:
    repo_root: Path
    server: ServerSettings
    hardcore: HardcoreSettings
    paths: PathsSettings
    mods_settings: ModsSettings
    access: AccessSettings
    backup: BackupSettings
    mods: tuple[ModEntry, ...]

    @property
    def mission_dir(self) -> Path:
        return self.paths.server_dir / "mpmissions" / self.server.mission

    @property
    def storage_dir(self) -> Path:
        return self.mission_dir / "storage_1"


@dataclass(frozen=True)
class Secrets:
    steam_user: str = ""
    server_password: str = ""
    admin_password: str = ""
    rcon_password: str = ""
    cot_admin_steam64_ids: tuple[str, ...] = ()


def _expand_path(raw: str) -> Path:
    return Path(raw).expanduser()


def _parse_mod_entries(raw_mods: list[dict]) -> tuple[ModEntry, ...]:
    entries: list[ModEntry] = []
    for item in raw_mods:
        entries.append(
            ModEntry(
                id=str(item["id"]).strip(),
                slug=str(item["slug"]).strip(),
                role=str(item["role"]).strip(),
                enabled=bool(item.get("enabled", True)),
                requires=tuple(str(r).strip() for r in item.get("requires", [])),
            )
        )
    return tuple(entries)


def load_config(repo_root: Path | None = None) -> AppConfig:
    """Load config/server.toml and config/mods.toml from the repository root."""
    root = (repo_root or Path(__file__).resolve().parent.parent).resolve()
    server_toml = root / "config" / "server.toml"
    mods_toml = root / "config" / "mods.toml"

    with server_toml.open("rb") as fh:
        raw = tomllib.load(fh)
    with mods_toml.open("rb") as fh:
        raw_mods_doc = tomllib.load(fh)

    srv = raw["server"]
    hc = raw["hardcore"]
    pth = raw["paths"]
    ms = raw["mods"]
    acc = raw["access"]
    bkp = raw["backup"]

    return AppConfig(
        repo_root=root,
        server=ServerSettings(
            hostname=str(srv["hostname"]),
            mission=str(srv["mission"]),
            port=int(srv["port"]),
            steam_query_port=int(srv["steam_query_port"]),
            rcon_port=int(srv["rcon_port"]),
            max_players=int(srv["max_players"]),
            verify_signatures=int(srv["verify_signatures"]),
            force_same_build=int(srv["force_same_build"]),
            cpu_count=int(srv["cpu_count"]),
            limit_fps=int(srv["limit_fps"]),
            server_time=str(srv["server_time"]),
            server_time_acceleration=int(srv["server_time_acceleration"]),
            server_night_time_acceleration=int(srv["server_night_time_acceleration"]),
            server_time_persistent=int(srv["server_time_persistent"]),
            instance_id=int(srv["instance_id"]),
            storage_auto_fix=int(srv["storage_auto_fix"]),
            vanilla_mode=bool(srv.get("vanilla_mode", False)),
            motd=tuple(str(line) for line in srv.get("motd", [])),
        ),
        hardcore=HardcoreSettings(
            disable_3rd_person=int(hc["disable_3rd_person"]),
            disable_crosshair=int(hc["disable_crosshair"]),
            disable_personal_light=int(hc["disable_personal_light"]),
            lighting_config=int(hc["lighting_config"]),
            enable_cfg_gameplay_file=int(hc["enable_cfg_gameplay_file"]),
            disable_voip=int(hc["disable_voip"]),
            von_codec_quality=int(hc["von_codec_quality"]),
        ),
        paths=PathsSettings(
            runtime_root=_expand_path(str(pth["runtime_root"])),
            client_workshop_dir=_expand_path(str(pth["client_workshop_dir"])),
        ),
        mods_settings=ModsSettings(
            source=str(ms["source"]).strip(),
            stage_mode=str(ms["stage_mode"]).strip(),
            workshop_collection_url=str(ms["workshop_collection_url"]).strip(),
        ),
        access=AccessSettings(tailscale_ipv4=str(acc["tailscale_ipv4"]).strip()),
        backup=BackupSettings(retention_count=int(bkp["retention_count"])),
        mods=_parse_mod_entries(raw_mods_doc.get("mod", [])),
    )


def validate_settings(cfg: AppConfig) -> list[str]:
    """Validate basic invariants on AppConfig."""
    errors: list[str] = []
    if cfg.mods_settings.source not in {"steamcmd", "steam_client"}:
        errors.append(
            f"Invalid mods.source '{cfg.mods_settings.source}' (expected 'steamcmd' or 'steam_client')"
        )
    if cfg.mods_settings.stage_mode not in {"reflink", "hardlink", "copy"}:
        errors.append(
            f"Invalid mods.stage_mode '{cfg.mods_settings.stage_mode}' (expected 'reflink', 'hardlink', or 'copy')"
        )
    if cfg.server.port <= 0 or cfg.server.port > 65535:
        errors.append(f"Invalid server.port: {cfg.server.port}")
    if cfg.server.steam_query_port <= 0 or cfg.server.steam_query_port > 65535:
        errors.append(f"Invalid server.steam_query_port: {cfg.server.steam_query_port}")
    if cfg.server.rcon_port <= 0 or cfg.server.rcon_port > 65535:
        errors.append(f"Invalid server.rcon_port: {cfg.server.rcon_port}")
    if cfg.server.verify_signatures not in {0, 1, 2}:
        errors.append(f"Invalid server.verify_signatures: {cfg.server.verify_signatures}")
    if cfg.backup.retention_count < 1:
        errors.append(f"backup.retention_count must be >= 1, got {cfg.backup.retention_count}")
    return errors


def load_secrets(secrets_path: Path) -> Secrets:
    """Parse KEY=VALUE secrets.env file without external libraries."""
    if not secrets_path.is_file():
        raise FileNotFoundError(
            f"Secrets file not found: {secrets_path}. Copy config/secrets.env.example and set chmod 600."
        )

    values: dict[str, str] = {}
    for raw_line in secrets_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"Invalid line in {secrets_path}: {raw_line!r}")
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {'"', "'"}:
            val = val[1:-1]
        values[key] = val

    raw_ids = values.get("COT_ADMIN_STEAM64_IDS", "")
    admin_ids = tuple(item.strip() for item in raw_ids.split(",") if item.strip())

    return Secrets(
        steam_user=values.get("STEAM_USER", ""),
        server_password=values.get("SERVER_PASSWORD", ""),
        admin_password=values.get("ADMIN_PASSWORD", ""),
        rcon_password=values.get("RCON_PASSWORD", ""),
        cot_admin_steam64_ids=admin_ids,
    )
