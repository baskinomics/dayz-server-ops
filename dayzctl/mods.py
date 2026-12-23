"""Mod manifest validation, staging, lowercase normalization, and .bikey syncing."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Iterable

from .config import AppConfig, ModEntry

VALID_ROLES = frozenset({"client_server", "server_only"})
PROTECTED_KEYS = frozenset({"dayz.bikey"})
WORKSHOP_APP_ID = "221100"


def validate_mod_manifest(mods: Iterable[ModEntry]) -> list[str]:
    """Validate mod entries, uniqueness, roles, and load-order dependencies."""
    errors: list[str] = []
    seen_ids: set[str] = set()
    seen_slugs: set[str] = set()
    enabled_index: dict[str, int] = {}

    mod_list = list(mods)
    for idx, mod in enumerate(mod_list):
        if not mod.id.isdigit():
            errors.append(f"Mod '{mod.slug}' has non-numeric Workshop ID '{mod.id}'")
        if not mod.slug.startswith("@") or mod.slug != mod.slug.lower():
            errors.append(f"Mod slug '{mod.slug}' must be lowercase and start with '@'")
        if mod.role not in VALID_ROLES:
            errors.append(
                f"Mod '{mod.slug}' has invalid role '{mod.role}' (expected one of {sorted(VALID_ROLES)})"
            )
        if mod.id in seen_ids:
            errors.append(f"Duplicate Workshop ID '{mod.id}' (mod '{mod.slug}')")
        if mod.slug in seen_slugs:
            errors.append(f"Duplicate mod slug '{mod.slug}'")
        seen_ids.add(mod.id)
        seen_slugs.add(mod.slug)

        if mod.enabled:
            enabled_index[mod.slug] = idx

    for idx, mod in enumerate(mod_list):
        if not mod.enabled:
            continue
        for req in mod.requires:
            req_idx = enabled_index.get(req)
            if req_idx is None:
                errors.append(
                    f"Mod '{mod.slug}' requires '{req}', which is missing or disabled"
                )
            elif req_idx > idx:
                errors.append(
                    f"Load order error: '{mod.slug}' (position {idx + 1}) requires '{req}' "
                    f"(position {req_idx + 1}) to load earlier"
                )
    return errors


def split_mod_lists(mods: Iterable[ModEntry]) -> tuple[list[str], list[str]]:
    """Split enabled mods into (client_server_slugs, server_only_slugs) preserving order."""
    client_server: list[str] = []
    server_only: list[str] = []
    for mod in mods:
        if not mod.enabled:
            continue
        if mod.role == "client_server":
            client_server.append(mod.slug)
        elif mod.role == "server_only":
            server_only.append(mod.slug)
    return client_server, server_only


def resolve_mod_source(cfg: AppConfig, mod: ModEntry) -> Path:
    """Resolve the raw Workshop directory for a mod according to mods.source."""
    if cfg.mods_settings.source == "steamcmd":
        return (
            cfg.paths.workshop_dir
            / "steamapps"
            / "workshop"
            / "content"
            / WORKSHOP_APP_ID
            / mod.id
        )
    if cfg.mods_settings.source == "steam_client":
        return cfg.paths.client_workshop_dir / mod.id
    raise ValueError(f"Unsupported mods.source: {cfg.mods_settings.source}")


def _rename_case_safe(src: Path, dst: Path) -> None:
    """Rename path safely including case-only renames on case-insensitive filesystems (e.g., APFS)."""
    if src == dst:
        return
    if src.name.lower() == dst.name.lower():
        tmp = src.with_name(f".{src.name}.__lower_tmp__")
        counter = 0
        while tmp.exists():
            counter += 1
            tmp = src.with_name(f".{src.name}.__lower_tmp_{counter}__")
        os.rename(src, tmp)
        os.rename(tmp, dst)
    else:
        os.rename(src, dst)


def lowercase_tree(root: Path) -> int:
    """Recursively rename all files and directories under root (excluding root itself) to lowercase."""
    renamed = 0
    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        parent = Path(dirpath)
        for name in filenames:
            lower = name.lower()
            if name != lower:
                _rename_case_safe(parent / name, parent / lower)
                renamed += 1
        for name in dirnames:
            lower = name.lower()
            if name != lower:
                _rename_case_safe(parent / name, parent / lower)
                renamed += 1
    return renamed


def _try_cp(args: list[str]) -> bool:
    """Run cp command; return True if successful."""
    try:
        res = subprocess.run(
            ["cp", *args],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return res.returncode == 0
    except FileNotFoundError:
        return False


def stage_mod(src: Path, dst: Path, stage_mode: str = "reflink") -> Path:
    """Stage src mod directory into dst without mutating src, then lowercase dst contents."""
    if not src.is_dir():
        raise FileNotFoundError(f"Mod source directory does not exist: {src}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        if dst.is_dir() and not dst.is_symlink():
            shutil.rmtree(dst)
        else:
            dst.unlink()

    copied = False
    if stage_mode == "reflink":
        copied = _try_cp(["-a", "--reflink=auto", str(src), str(dst)])
    elif stage_mode == "hardlink":
        copied = _try_cp(["-al", str(src), str(dst)])
    elif stage_mode == "copy":
        copied = False
    else:
        raise ValueError(f"Unsupported stage_mode: {stage_mode}")

    if not copied:
        shutil.copytree(src, dst, symlinks=True)

    lowercase_tree(dst)
    return dst


def sync_keys(
    staged_mod_dirs: Iterable[Path],
    keys_dir: Path,
    state_file: Path,
) -> tuple[list[str], list[str]]:
    """Copy .bikey files from staged mods into keys_dir, pruning removed managed keys safely."""
    keys_dir.mkdir(parents=True, exist_ok=True)

    previous_managed: set[str] = set()
    if state_file.is_file():
        data = json.loads(state_file.read_text(encoding="utf-8"))
        if isinstance(data, list):
            previous_managed = {str(name).lower() for name in data}

    current_managed: set[str] = set()
    copied: list[str] = []

    for mod_dir in staged_mod_dirs:
        for candidate_name in ("keys", "key"):
            key_subdir = mod_dir / candidate_name
            if not key_subdir.is_dir():
                continue
            for entry in sorted(key_subdir.iterdir()):
                if entry.is_file() and entry.suffix.lower() == ".bikey":
                    target_name = entry.name.lower()
                    target_path = keys_dir / target_name
                    shutil.copy2(entry, target_path)
                    current_managed.add(target_name)
                    copied.append(target_name)

    pruned: list[str] = []
    for stale_name in sorted(previous_managed - current_managed):
        if stale_name in PROTECTED_KEYS:
            continue
        stale_path = keys_dir / stale_name
        if stale_path.is_file():
            stale_path.unlink()
            pruned.append(stale_name)

    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(sorted(current_managed), indent=2) + "\n",
        encoding="utf-8",
    )
    return sorted(set(copied)), pruned


def sync_all_mods(cfg: AppConfig) -> tuple[list[Path], list[str], list[str]]:
    """Stage all enabled mods and sync their .bikey files."""
    manifest_errors = validate_mod_manifest(cfg.mods)
    if manifest_errors:
        raise ValueError("Mod manifest validation failed:\n- " + "\n- ".join(manifest_errors))

    enabled_mods = [mod for mod in cfg.mods if mod.enabled]
    staged_dirs: list[Path] = []
    active_slugs: set[str] = set()

    for mod in enabled_mods:
        src = resolve_mod_source(cfg, mod)
        dst = cfg.paths.server_mods_dir / mod.slug
        stage_mod(src, dst, cfg.mods_settings.stage_mode)
        staged_dirs.append(dst)
        active_slugs.add(mod.slug)

    # Prune disabled/removed staged mod directories
    if cfg.paths.server_mods_dir.is_dir():
        for entry in cfg.paths.server_mods_dir.iterdir():
            if entry.name.startswith("@") and entry.name not in active_slugs:
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()

    copied_keys, pruned_keys = sync_keys(
        staged_dirs,
        cfg.paths.keys_dir,
        cfg.paths.managed_keys_file,
    )
    return staged_dirs, copied_keys, pruned_keys


def sync_staged_keys(cfg: AppConfig) -> tuple[list[str], list[str]]:
    """Re-sync .bikey files from already-staged enabled mod directories."""
    staged_dirs = [
        cfg.paths.server_mods_dir / mod.slug
        for mod in cfg.mods
        if mod.enabled and (cfg.paths.server_mods_dir / mod.slug).is_dir()
    ]
    return sync_keys(
        staged_dirs,
        cfg.paths.keys_dir,
        cfg.paths.managed_keys_file,
    )


def validate_staged_mods(cfg: AppConfig) -> list[str]:
    """Verify staged mods exist, are strictly lowercase, and have valid PBO/bisign files."""
    errors: list[str] = []
    for mod in cfg.mods:
        if not mod.enabled:
            continue
        mod_dir = cfg.paths.server_mods_dir / mod.slug
        if not mod_dir.is_dir():
            errors.append(f"Staged mod directory missing: {mod_dir}")
            continue

        for dirpath, dirnames, filenames in os.walk(mod_dir):
            for name in dirnames + filenames:
                if name != name.lower():
                    errors.append(f"Non-lowercase entry in staged mod: {Path(dirpath) / name}")

        addons_dir = mod_dir / "addons"
        if not addons_dir.is_dir():
            errors.append(f"Missing 'addons/' directory in staged mod: {mod_dir}")
            continue

        pbos = sorted(p for p in addons_dir.iterdir() if p.is_file() and p.suffix == ".pbo")
        if not pbos:
            errors.append(f"No .pbo files found in {addons_dir}")
            continue

        if cfg.server.verify_signatures == 2:
            bisigns = [p.name for p in addons_dir.iterdir() if p.is_file() and p.suffix == ".bisign"]
            for pbo in pbos:
                prefix = f"{pbo.name}."
                if not any(name.startswith(prefix) for name in bisigns):
                    errors.append(f"Missing .bisign signature for {pbo}")

    return errors
