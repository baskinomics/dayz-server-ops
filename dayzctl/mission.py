"""Mission overlay validation, deployment, and upstream profile config capture."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

from .config import AppConfig

CAPTURE_DIRS = ("TerjeSettings", "NoPvP", "PermissionsFramework")
IGNORED_PROFILE_SUFFIXES = frozenset({".log", ".rpt", ".adm", ".tmp", ".mdmp"})
IGNORED_REPO_PROFILE_NAMES = frozenset({"README.md"})


def validate_mission_files(repo_root: Path) -> list[str]:
    """Validate syntax of all .xml and .json files under mission/."""
    errors: list[str] = []
    mission_root = repo_root / "mission"
    if not mission_root.is_dir():
        return [f"Mission directory missing: {mission_root}"]

    for path in sorted(mission_root.rglob("*")):
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix == ".xml":
            try:
                ET.parse(path)
            except ET.ParseError as exc:
                errors.append(f"Invalid XML in {path.relative_to(repo_root)}: {exc}")
        elif suffix == ".json":
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                errors.append(f"Invalid JSON in {path.relative_to(repo_root)}: {exc}")
    return errors


def _copy_tree_filtered(
    src_root: Path,
    dst_root: Path,
    *,
    ignore_names: frozenset[str] = frozenset(),
    ignore_suffixes: frozenset[str] = frozenset(),
) -> list[Path]:
    """Copy files from src_root to dst_root without removing unrelated destination files."""
    copied: list[Path] = []
    if not src_root.is_dir():
        return copied

    for src in sorted(src_root.rglob("*")):
        if not src.is_file():
            continue
        if src.name in ignore_names or src.suffix.lower() in ignore_suffixes:
            continue
        rel = src.relative_to(src_root)
        dst = dst_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(dst)
    return copied


def sync_mission_overlays(cfg: AppConfig) -> list[Path]:
    """Copy mission/overlays/ into runtime/server/mpmissions/<mission>/ without touching storage_1/."""
    errors = validate_mission_files(cfg.repo_root)
    if errors:
        raise ValueError("Mission validation failed:\n- " + "\n- ".join(errors))

    src_root = cfg.repo_root / "mission" / "overlays"
    dst_root = cfg.mission_dir
    return _copy_tree_filtered(src_root, dst_root)


def sync_profiles(cfg: AppConfig) -> list[Path]:
    """Copy mission/profiles/ (excluding README.md) into runtime/profiles/."""
    src_root = cfg.repo_root / "mission" / "profiles"
    dst_root = cfg.paths.profiles_dir
    dst_root.mkdir(parents=True, exist_ok=True)
    return _copy_tree_filtered(
        src_root,
        dst_root,
        ignore_names=IGNORED_REPO_PROFILE_NAMES,
    )


def capture_defaults(cfg: AppConfig) -> list[Path]:
    """Copy generated mod configs from runtime/profiles/ into mission/profiles/ for git diffing."""
    captured: list[Path] = []
    dst_base = cfg.repo_root / "mission" / "profiles"
    for dirname in CAPTURE_DIRS:
        src_dir = cfg.paths.profiles_dir / dirname
        if not src_dir.is_dir():
            continue
        copied = _copy_tree_filtered(
            src_dir,
            dst_base / dirname,
            ignore_suffixes=IGNORED_PROFILE_SUFFIXES,
        )
        captured.extend(copied)
    return captured
