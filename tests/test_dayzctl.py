"""Unit tests for dayzctl (stdlib unittest only)."""

from __future__ import annotations

import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest import mock

from dayzctl.backup import create_backup
from dayzctl.config import (
    AccessSettings,
    AppConfig,
    BackupSettings,
    HardcoreSettings,
    ModEntry,
    ModsSettings,
    PathsSettings,
    Secrets,
    ServerSettings,
    load_config,
    validate_settings,
)
from dayzctl.mission import validate_mission_files
from dayzctl.mods import (
    lowercase_tree,
    stage_mod,
    sync_keys,
    validate_mod_manifest,
)
from dayzctl.renderer import (
    build_client_launch_args,
    build_server_launch_args,
    render_battleye_cfg,
    render_server_cfg,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_temp_config(runtime_root: Path) -> AppConfig:
    return AppConfig(
        repo_root=REPO_ROOT,
        server=ServerSettings(
            hostname="Test Server",
            mission="dayzOffline.chernarusplus",
            port=2302,
            steam_query_port=27016,
            rcon_port=2306,
            max_players=10,
            verify_signatures=2,
            force_same_build=1,
            cpu_count=4,
            limit_fps=100,
            server_time="SystemTime",
            server_time_acceleration=4,
            server_night_time_acceleration=2,
            server_time_persistent=1,
            instance_id=1,
            storage_auto_fix=1,
            motd=("Line 1", "Line 2"),
        ),
        hardcore=HardcoreSettings(
            disable_3rd_person=1,
            disable_crosshair=1,
            disable_personal_light=1,
            lighting_config=1,
            enable_cfg_gameplay_file=1,
            disable_voip=0,
            von_codec_quality=20,
        ),
        paths=PathsSettings(
            runtime_root=runtime_root,
            client_workshop_dir=runtime_root / "client_ws",
        ),
        mods_settings=ModsSettings(
            source="steamcmd",
            stage_mode="reflink",
            workshop_collection_url="https://example.com/collection",
        ),
        access=AccessSettings(tailscale_ipv4="100.64.0.10"),
        backup=BackupSettings(retention_count=2),
        mods=(
            ModEntry(id="100", slug="@cf", role="client_server", enabled=True),
            ModEntry(id="200", slug="@terje-core", role="client_server", enabled=True),
            ModEntry(
                id="300",
                slug="@nopvp",
                role="server_only",
                enabled=True,
            ),
        ),
    )


class TestConfigAndMods(unittest.TestCase):
    def test_repo_config_and_manifest_are_valid(self) -> None:
        cfg = load_config(REPO_ROOT)
        self.assertEqual(validate_settings(cfg), [])
        self.assertEqual(validate_mod_manifest(cfg.mods), [])

    def test_load_order_violation_detected(self) -> None:
        bad_mods = (
            ModEntry(
                id="3649957536",
                slug="@terje-medicine",
                role="client_server",
                requires=("@terje-core",),
                enabled=True,
            ),
            ModEntry(
                id="3649957186",
                slug="@terje-core",
                role="client_server",
                enabled=True,
            ),
        )
        errors = validate_mod_manifest(bad_mods)
        self.assertTrue(any("Load order error" in err for err in errors), errors)

    def test_stage_mod_and_lowercase_preserves_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "source" / "12345"
            (src / "Addons").mkdir(parents=True)
            (src / "Addons" / "MyMod.PBO").write_bytes(b"pbo")
            (src / "Keys").mkdir(parents=True)
            (src / "Keys" / "MyKey.BiKey").write_bytes(b"key")

            dst = base / "staged" / "@mymod"
            stage_mod(src, dst, stage_mode="reflink")

            # Source must remain untouched (mixed case intact)
            self.assertEqual(
                sorted(p.name for p in src.iterdir()),
                ["Addons", "Keys"],
            )
            self.assertTrue((src / "Addons" / "MyMod.PBO").is_file())

            # Staged directory must be strictly lowercase
            for p in dst.rglob("*"):
                self.assertEqual(p.name, p.name.lower(), f"Not lowercased: {p}")
            self.assertTrue((dst / "addons" / "mymod.pbo").is_file())
            self.assertTrue((dst / "keys" / "mykey.bikey").is_file())

    def test_lowercase_tree_case_only_rename(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "MixedDir").mkdir()
            (root / "MixedDir" / "UpperFile.TXT").write_text("ok", encoding="utf-8")
            renamed = lowercase_tree(root)
            self.assertEqual(renamed, 2)
            self.assertEqual(
                [p.name for p in root.iterdir()],
                ["mixeddir"],
            )
            self.assertEqual(
                [p.name for p in (root / "mixeddir").iterdir()],
                ["upperfile.txt"],
            )

    def test_sync_keys_prunes_removed_and_protects_dayz_bikey(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            keys_dir = base / "keys"
            keys_dir.mkdir()
            (keys_dir / "dayz.bikey").write_bytes(b"bohemia")
            state_file = keys_dir / ".managed_keys.json"

            mod1 = base / "mods" / "@m1"
            (mod1 / "keys").mkdir(parents=True)
            (mod1 / "keys" / "m1.bikey").write_bytes(b"k1")

            mod2 = base / "mods" / "@m2"
            (mod2 / "key").mkdir(parents=True)
            (mod2 / "key" / "m2.bikey").write_bytes(b"k2")

            copied, pruned = sync_keys([mod1, mod2], keys_dir, state_file)
            self.assertEqual(copied, ["m1.bikey", "m2.bikey"])
            self.assertEqual(pruned, [])
            self.assertTrue((keys_dir / "dayz.bikey").is_file())

            # Remove mod2 -> m2.bikey must be pruned while dayz.bikey remains
            copied2, pruned2 = sync_keys([mod1], keys_dir, state_file)
            self.assertEqual(copied2, ["m1.bikey"])
            self.assertEqual(pruned2, ["m2.bikey"])
            self.assertTrue((keys_dir / "dayz.bikey").is_file())
            self.assertTrue((keys_dir / "m1.bikey").is_file())
            self.assertFalse((keys_dir / "m2.bikey").exists())


class TestMissionRendererAndBackup(unittest.TestCase):
    def test_repo_mission_files_valid(self) -> None:
        errors = validate_mission_files(REPO_ROOT)
        self.assertEqual(errors, [])

    def test_malformed_xml_and_json_detected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_repo = Path(tmp)
            overlays = fake_repo / "mission" / "overlays"
            overlays.mkdir(parents=True)
            (overlays / "broken.xml").write_text("<types><type></types>", encoding="utf-8")
            (overlays / "broken.json").write_text('{"bad": }', encoding="utf-8")

            errors = validate_mission_files(fake_repo)
            self.assertEqual(len(errors), 2, errors)
            self.assertTrue(any("broken.xml" in e for e in errors))
            self.assertTrue(any("broken.json" in e for e in errors))

    def test_render_server_and_battleye_cfg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_temp_config(Path(tmp))
            secrets = Secrets(
                steam_user="tester",
                server_password="",
                admin_password="secret_admin",
                rcon_password="secret_rcon",
            )

            server_cfg = render_server_cfg(cfg, secrets)
            content = server_cfg.read_text(encoding="utf-8")
            self.assertIn("disable3rdPerson = 1;", content)
            self.assertIn("disableCrosshair = 1;", content)
            self.assertIn("disablePersonalLight = 1;", content)
            self.assertIn("lightingConfig = 1;", content)
            self.assertIn("enableCfgGameplayFile = 1;", content)
            self.assertIn('template = "dayzOffline.chernarusplus";', content)

            stale_active = cfg.paths.battleye_dir / "beserver_x64_active_deadbeef.cfg"
            cfg.paths.battleye_dir.mkdir(parents=True)
            stale_active.write_text("old", encoding="utf-8")

            with mock.patch("dayzctl.renderer.is_server_running", return_value=False):
                be_cfg = render_battleye_cfg(cfg, secrets)
            self.assertFalse(stale_active.exists())
            be_text = be_cfg.read_text(encoding="utf-8")
            self.assertIn("RConPassword secret_rcon", be_text)
            self.assertIn("RConPort 2306", be_text)

    def test_client_and_server_launch_args(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_temp_config(Path(tmp))
            sargs = build_server_launch_args(cfg)
            self.assertIn("-mod=mods/@cf;mods/@terje-core", sargs)
            self.assertIn("-serverMod=mods/@nopvp", sargs)

            cargs = build_client_launch_args(cfg, host="100.64.0.10")
            self.assertEqual(cargs, "-mod=@cf;@terje-core -connect=100.64.0.10 -port=2302")
            self.assertNotIn("@nopvp", cargs)

    def test_backup_excludes_logs_and_prunes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_temp_config(Path(tmp))
            cfg.storage_dir.mkdir(parents=True)
            (cfg.storage_dir / "players.db").write_bytes(b"db")
            cfg.paths.profiles_dir.mkdir(parents=True)
            (cfg.paths.profiles_dir / "server.RPT").write_text("noise", encoding="utf-8")
            (cfg.paths.profiles_dir / "crash.log").write_text("noise", encoding="utf-8")
            cfg_file = cfg.paths.profiles_dir / "TerjeSettings" / "Core.cfg"
            cfg_file.parent.mkdir(parents=True)
            cfg_file.write_text("ok = true;\n", encoding="utf-8")

            a1, _ = create_backup(cfg, timestamp="20261201-010000")
            a2, _ = create_backup(cfg, timestamp="20261201-020000")
            a3, pruned = create_backup(cfg, timestamp="20261201-030000")

            self.assertEqual(pruned, [a1])
            self.assertFalse(a1.exists())
            self.assertTrue(a2.exists())
            self.assertTrue(a3.exists())

            with tarfile.open(a3, "r:gz") as tf:
                names = tf.getnames()
            self.assertTrue(any(n.endswith("players.db") for n in names), names)
            self.assertTrue(any(n.endswith("Core.cfg") for n in names), names)
            self.assertFalse(any(n.endswith(".RPT") or n.endswith(".log") for n in names), names)


if __name__ == "__main__":
    unittest.main()
