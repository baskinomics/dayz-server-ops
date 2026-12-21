"""Persistence backup archiving and retention pruning."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import tarfile

from .config import AppConfig

EXCLUDED_BACKUP_SUFFIXES = frozenset({".rpt", ".adm", ".log", ".mdmp"})


def _tar_filter(tarinfo: tarfile.TarInfo) -> tarfile.TarInfo | None:
    if Path(tarinfo.name).suffix.lower() in EXCLUDED_BACKUP_SUFFIXES:
        return None
    return tarinfo


def prune_backups(backups_dir: Path, retention_count: int) -> list[Path]:
    """Delete oldest dayz-backup-*.tar.gz archives beyond retention_count."""
    if not backups_dir.is_dir():
        return []
    archives = sorted(backups_dir.glob("dayz-backup-*.tar.gz"))
    if len(archives) <= retention_count:
        return []
    removed: list[Path] = []
    for old in archives[: len(archives) - retention_count]:
        old.unlink()
        removed.append(old)
    return removed


def create_backup(cfg: AppConfig, *, timestamp: str | None = None) -> tuple[Path, list[Path]]:
    """Create timestamped tarball containing storage_1/ (if present) and profiles/."""
    backups_dir = cfg.paths.backups_dir
    backups_dir.mkdir(parents=True, exist_ok=True)

    stamp = timestamp or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    archive_path = backups_dir / f"dayz-backup-{stamp}.tar.gz"
    counter = 0
    while archive_path.exists():
        counter += 1
        archive_path = backups_dir / f"dayz-backup-{stamp}-{counter}.tar.gz"

    with tarfile.open(archive_path, "w:gz") as tf:
        if cfg.storage_dir.is_dir():
            tf.add(cfg.storage_dir, arcname=f"mpmissions/{cfg.server.mission}/storage_1", filter=_tar_filter)
        if cfg.paths.profiles_dir.is_dir():
            tf.add(cfg.paths.profiles_dir, arcname="profiles", filter=_tar_filter)

    removed = prune_backups(backups_dir, cfg.backup.retention_count)
    return archive_path, removed
