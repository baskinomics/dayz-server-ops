"""Persistence backup archiving with safe SQLite snapshots and retention pruning."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import tarfile
import tempfile

from .config import AppConfig

EXCLUDED_BACKUP_SUFFIXES = frozenset({".rpt", ".adm", ".log", ".mdmp"})
SQLITE_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")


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


def _is_sqlite_sidecar(path: Path) -> bool:
    name = path.name
    for suffix in SQLITE_SIDECAR_SUFFIXES:
        if name.endswith(suffix):
            base_name = name[: -len(suffix)]
            if base_name.lower().endswith(".db") and path.with_name(base_name).is_file():
                return True
    return False


def _snapshot_sqlite(src: Path, dst: Path) -> bool:
    """Safely snapshot a live SQLite database into dst using sqlite3.Connection.backup()."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    src_conn: sqlite3.Connection | None = None
    dst_conn: sqlite3.Connection | None = None
    try:
        src_conn = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
        dst_conn = sqlite3.connect(str(dst))
        src_conn.backup(dst_conn)
        return True
    except sqlite3.DatabaseError:
        if dst.exists():
            dst.unlink(missing_ok=True)
        return False
    finally:
        if dst_conn is not None:
            dst_conn.close()
        if src_conn is not None:
            src_conn.close()


def _add_tree_with_sqlite_snapshots(
    tf: tarfile.TarFile,
    root: Path,
    arc_prefix: str,
    scratch_dir: Path,
) -> None:
    """Add root tree into tf, snapshotting .db files safely and skipping logs/sidecars."""
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() in EXCLUDED_BACKUP_SUFFIXES:
            continue
        if _is_sqlite_sidecar(path):
            continue

        rel = path.relative_to(root)
        arcname = f"{arc_prefix}/{rel.as_posix()}"

        if path.suffix.lower() == ".db":
            snap_path = scratch_dir / arc_prefix / rel
            if _snapshot_sqlite(path, snap_path):
                tf.add(snap_path, arcname=arcname)
                continue

        tf.add(path, arcname=arcname)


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

    with tempfile.TemporaryDirectory(prefix="dayz_backup_sqlite_") as tmp:
        scratch_dir = Path(tmp)
        with tarfile.open(archive_path, "w:gz") as tf:
            if cfg.storage_dir.is_dir():
                _add_tree_with_sqlite_snapshots(
                    tf,
                    cfg.storage_dir,
                    f"mpmissions/{cfg.server.mission}/storage_1",
                    scratch_dir,
                )
            if cfg.paths.profiles_dir.is_dir():
                _add_tree_with_sqlite_snapshots(
                    tf,
                    cfg.paths.profiles_dir,
                    "profiles",
                    scratch_dir,
                )

    removed = prune_backups(backups_dir, cfg.backup.retention_count)
    return archive_path, removed
