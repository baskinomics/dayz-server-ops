"""Unit tests for dayzctl (stdlib unittest only)."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
import sqlite3
import tarfile
import tempfile
import unittest
from unittest import mock

from dayzctl.__main__ import main as cli_main
from dayzctl.adr import create_adr, list_adrs, validate_adrs
from dayzctl.backup import create_backup
from dayzctl.commits import validate_commit_message
from dayzctl.status import collect_status, format_status_report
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
    is_server_running,
    render_battleye_cfg,
    render_friend_guide,
    render_friend_guide_html,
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
            base = Path(tmp)
            cfg = _make_temp_config(base)
            sargs = build_server_launch_args(cfg)
            self.assertIn("-mod=mods/@cf;mods/@terje-core", sargs)
            self.assertIn("-serverMod=mods/@nopvp", sargs)

            # Default mode is Proton Z:/ paths targeting 127.0.0.1
            expected_ws = cfg.paths.client_workshop_dir.as_posix()
            cargs_proton = build_client_launch_args(cfg)
            self.assertEqual(
                cargs_proton,
                f"-mod=Z:{expected_ws}/100;Z:{expected_ws}/200 -connect=127.0.0.1 -port=2302",
            )
            self.assertNotIn("300", cargs_proton)

            # --remote uses access.tailscale_ipv4
            cargs_remote = build_client_launch_args(cfg, remote=True, mode="slug")
            self.assertEqual(cargs_remote, "-mod=@cf;@terje-core -connect=100.64.0.10 -port=2302")
            self.assertNotIn("@nopvp", cargs_remote)

            # Explicit host overrides --remote
            cargs_host = build_client_launch_args(cfg, host="10.0.0.5", remote=True, mode="slug")
            self.assertEqual(cargs_host, "-mod=@cf;@terje-core -connect=10.0.0.5 -port=2302")

            # Vanilla mode omits -mod= and -serverMod=
            sargs_vanilla = build_server_launch_args(cfg, vanilla=True)
            self.assertFalse(any(a.startswith("-mod=") or a.startswith("-serverMod=") for a in sargs_vanilla))
            cargs_vanilla = build_client_launch_args(cfg, vanilla=True)
            self.assertEqual(cargs_vanilla, "-connect=127.0.0.1 -port=2302")

            # ServerSettings.vanilla_mode also omits mod flags
            vanilla_cfg = dataclasses.replace(
                cfg,
                server=dataclasses.replace(cfg.server, vanilla_mode=True),
            )
            sargs_cfg_vanilla = build_server_launch_args(vanilla_cfg)
            self.assertFalse(any(a.startswith("-mod=") or a.startswith("-serverMod=") for a in sargs_cfg_vanilla))
            self.assertEqual(build_client_launch_args(vanilla_cfg), "-connect=127.0.0.1 -port=2302")

    def test_is_server_running_uses_cmdline_match(self) -> None:
        with mock.patch("dayzctl.renderer.subprocess.run") as mock_run:
            mock_run.return_value = mock.Mock(returncode=0)
            self.assertTrue(is_server_running())
            cmd = mock_run.call_args[0][0]
            self.assertEqual(cmd[0:2], ["pgrep", "-f"])
            self.assertIn("DayZServer", cmd[2])

            mock_run.return_value = mock.Mock(returncode=1)
            self.assertFalse(is_server_running())

    def test_render_friend_guide(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _make_temp_config(base)
            out_path = base / "friend-setup-windows.md"
            rendered = render_friend_guide(cfg, output_path=out_path)
            text = rendered.read_text(encoding="utf-8")
            self.assertIn("100.64.0.10", text)
            self.assertIn("2302", text)
            self.assertIn("https://example.com/collection", text)
            self.assertIn("`@cf` (`100`)", text)
            self.assertIn("`@terje-core` (`200`)", text)
            self.assertNotIn("`@nopvp`", text)
            self.assertIn("enable all 2 mods", text)
            self.assertIn("DZSA Launcher", text)

    def test_render_friend_guide_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _make_temp_config(base)
            out_path = base / "friend-setup-windows.html"
            rendered = render_friend_guide_html(cfg, output_path=out_path)
            text = rendered.read_text(encoding="utf-8")
            self.assertIn("100.64.0.10", text)
            self.assertIn("2302", text)
            self.assertIn('href="https://example.com/collection"', text)
            self.assertIn("@cf", text)
            self.assertIn("@terje-core", text)
            self.assertNotIn("@nopvp", text)
            self.assertIn("Do <strong>NOT</strong> use", text)
            self.assertIn("DZSA Launcher", text)

            # Placeholder URL & HTML escaping
            placeholder_cfg = dataclasses.replace(
                cfg,
                mods_settings=dataclasses.replace(
                    cfg.mods_settings,
                    workshop_collection_url="https://steamcommunity.com/sharedfiles/filedetails/?id=REPLACE_WITH_COLLECTION_ID",
                ),
                access=AccessSettings(tailscale_ipv4="100.64.0.10<script>"),
            )
            ph_text = render_friend_guide_html(placeholder_cfg, output_path=out_path).read_text(encoding="utf-8")
            self.assertIn("Collection link pending", ph_text)
            self.assertNotIn("100.64.0.10<script>", ph_text)
            self.assertIn("100.64.0.10&lt;script&gt;", ph_text)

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

    def test_backup_snapshots_sqlite_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _make_temp_config(base / "runtime")
            cfg.storage_dir.mkdir(parents=True)
            db_path = cfg.storage_dir / "players.db"

            conn = sqlite3.connect(str(db_path))
            try:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("CREATE TABLE survivors (id INTEGER PRIMARY KEY, name TEXT);")
                conn.execute("INSERT INTO survivors (name) VALUES ('Alice');")
                conn.commit()
                # Keep WAL connection open to simulate live DayZServer
                conn.execute("INSERT INTO survivors (name) VALUES ('Bob');")
                conn.commit()

                archive, _ = create_backup(cfg, timestamp="20261202-010000")
            finally:
                conn.close()

            extract_dir = base / "extract"
            with tarfile.open(archive, "r:gz") as tf:
                names = tf.getnames()
                self.assertFalse(any(n.endswith("-wal") or n.endswith("-shm") for n in names), names)
                tf.extractall(extract_dir)

            restored_db = extract_dir / f"mpmissions/{cfg.server.mission}/storage_1/players.db"
            rconn = sqlite3.connect(str(restored_db))
            try:
                check = rconn.execute("PRAGMA integrity_check;").fetchone()[0]
                self.assertEqual(check, "ok")
                rows = [r[0] for r in rconn.execute("SELECT name FROM survivors ORDER BY id;").fetchall()]
                self.assertEqual(rows, ["Alice", "Bob"])
            finally:
                rconn.close()

    def test_backup_if_running_skips_when_stopped(self) -> None:
        with mock.patch("dayzctl.__main__.is_server_running", return_value=False), mock.patch(
            "dayzctl.__main__.create_backup"
        ) as mock_backup:
            rc = cli_main(["backup", "--if-running"])
            self.assertEqual(rc, 0)
            mock_backup.assert_not_called()

    def test_sync_vanilla_mode_skips_mods_and_overlays(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_temp_config(Path(tmp))
            secrets = Secrets(steam_user="tester", admin_password="a", rcon_password="r")
            with mock.patch("dayzctl.__main__.load_config", return_value=cfg), mock.patch(
                "dayzctl.__main__.load_secrets", return_value=secrets
            ), mock.patch("dayzctl.__main__.is_server_running", return_value=False), mock.patch(
                "dayzctl.__main__.sync_all_mods"
            ) as mock_mods, mock.patch(
                "dayzctl.__main__.sync_mission_overlays"
            ) as mock_overlays, mock.patch(
                "dayzctl.__main__.sync_profiles"
            ) as mock_profiles, mock.patch(
                "dayzctl.__main__.create_backup"
            ) as mock_backup:
                rc = cli_main(["sync", "--vanilla"])
                self.assertEqual(rc, 0)
                mock_backup.assert_not_called()
                mock_mods.assert_not_called()
                mock_overlays.assert_not_called()
                mock_profiles.assert_not_called()
                self.assertTrue((cfg.paths.server_dir / "serverDZ.cfg").is_file())
                self.assertTrue((cfg.paths.battleye_dir / "beserver_x64.cfg").is_file())

    def test_sync_creates_pre_sync_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _make_temp_config(Path(tmp))
            cfg.storage_dir.mkdir(parents=True)
            (cfg.storage_dir / "players.db").write_bytes(b"db")
            secrets = Secrets(steam_user="tester", admin_password="a", rcon_password="r")

            with mock.patch("dayzctl.__main__.load_config", return_value=cfg), mock.patch(
                "dayzctl.__main__.load_secrets", return_value=secrets
            ), mock.patch("dayzctl.__main__.is_server_running", return_value=False), mock.patch(
                "dayzctl.__main__.sync_all_mods", return_value=([], [], [])
            ), mock.patch(
                "dayzctl.__main__.sync_mission_overlays", return_value=[]
            ), mock.patch(
                "dayzctl.__main__.sync_profiles", return_value=[]
            ):
                rc = cli_main(["sync"])
                self.assertEqual(rc, 0)
                archives = list(cfg.paths.backups_dir.glob("dayz-backup-*.tar.gz"))
                self.assertEqual(len(archives), 1)


class TestAdrManagement(unittest.TestCase):
    def test_repo_adrs_are_valid(self) -> None:
        self.assertEqual(validate_adrs(REPO_ROOT), [])
        records = list_adrs(REPO_ROOT)
        self.assertGreaterEqual(len(records), 5)
        self.assertEqual([r.number for r in records[:5]], [0, 1, 2, 3, 4])

    def test_adr_create_and_index_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_repo = Path(tmp)
            adr_dir = fake_repo / "docs" / "decisions"
            adr_dir.mkdir(parents=True)
            (adr_dir / "adr-template.md").write_text(
                (REPO_ROOT / "docs" / "decisions" / "adr-template.md").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (adr_dir / "README.md").write_text(
                "# ADRs\n\n<!-- adr-index:start -->\n<!-- adr-index:end -->\n",
                encoding="utf-8",
            )

            first = create_adr(
                fake_repo,
                "Use Btrfs Reflinks",
                status="accepted",
                decision_makers="maintainer",
                adr_date="2026-12-22",
            )
            self.assertEqual(first.name, "0000-use-btrfs-reflinks.md")
            first_text = first.read_text(encoding="utf-8")
            self.assertIn('status: "accepted"', first_text)
            self.assertIn("date: 2026-12-22", first_text)
            self.assertIn("# Use Btrfs Reflinks", first_text)
            self.assertEqual(validate_adrs(fake_repo), [])

            second = create_adr(
                fake_repo,
                "Keep SteamCMD Separate",
                status="proposed",
                adr_date="2026-12-22",
            )
            self.assertEqual(second.name, "0001-keep-steamcmd-separate.md")
            self.assertEqual(validate_adrs(fake_repo), [])

            readme = (adr_dir / "README.md").read_text(encoding="utf-8")
            self.assertIn("[0000](0000-use-btrfs-reflinks.md)", readme)
            self.assertIn("[0001](0001-keep-steamcmd-separate.md)", readme)

    def test_adr_validation_catches_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_repo = Path(tmp)
            adr_dir = fake_repo / "docs" / "decisions"
            adr_dir.mkdir(parents=True)
            (adr_dir / "adr-template.md").write_text("# template\n", encoding="utf-8")
            (adr_dir / "README.md").write_text("# ADRs\n", encoding="utf-8")

            (adr_dir / "0001-bad-one.md").write_text(
                "---\nstatus: \"bogus\"\ndate: 2026/12/22\n---\n\n# Bad ADR\n",
                encoding="utf-8",
            )
            (adr_dir / "0001-dup-one.md").write_text(
                "---\nstatus: \"accepted\"\ndate: 2026-12-22\n---\n\n# Dup ADR\n\n"
                "## Context and Problem Statement\nok\n\n"
                "## Considered Options\nok\n\n"
                "## Decision Outcome\nok\n",
                encoding="utf-8",
            )

            errors = validate_adrs(fake_repo)
            self.assertTrue(any("Duplicate ADR number 0001" in e for e in errors), errors)
            self.assertTrue(any("Invalid ADR status 'bogus'" in e for e in errors), errors)
            self.assertTrue(any("Invalid ADR date '2026/12/22'" in e for e in errors), errors)
            self.assertTrue(any("Missing required heading" in e for e in errors), errors)
            self.assertTrue(any("not listed in" in e for e in errors), errors)


class TestConventionalCommits(unittest.TestCase):
    def test_valid_messages_and_git_noise(self) -> None:
        self.assertEqual(validate_commit_message("feat: add vanilla mode flag\n"), [])
        self.assertEqual(validate_commit_message("fix(backup): snapshot live sqlite db\n"), [])
        self.assertEqual(
            validate_commit_message(
                "feat(renderer)!: default client-args to proton paths\n\n"
                "Longer explanation.\n\n"
                "BREAKING CHANGE: default output changed from slugs to Z:/ paths\n"
            ),
            [],
        )
        self.assertEqual(
            validate_commit_message(
                "docs(adr): add MADR 4.0 template\n"
                "# comment line ignored\n"
                "# ------------------------ >8 ------------------------\n"
                "diff --git a/foo b/foo\n"
            ),
            [],
        )
        self.assertEqual(validate_commit_message("Merge branch 'main' into feature"), [])
        self.assertEqual(validate_commit_message('Revert "feat: something"'), [])

    def test_invalid_messages_detected(self) -> None:
        self.assertTrue(validate_commit_message("   \n# only comment\n"))
        self.assertTrue(validate_commit_message("add something"))
        self.assertTrue(validate_commit_message("feature(dayzctl): wrong type"))
        self.assertTrue(validate_commit_message("fix(Bad Scope): uppercase scope"))
        self.assertTrue(validate_commit_message("fix:no space after colon"))
        self.assertTrue(validate_commit_message("fix:  two spaces after colon"))
        self.assertTrue(validate_commit_message("feat: header\nbody without blank line"))
        self.assertTrue(validate_commit_message("feat: header\n\nBREAKING CHANGE:   "))

    def test_cli_check_commit(self) -> None:
        self.assertEqual(cli_main(["check-commit", "-m", "feat(adr): add madr support"]), 0)
        self.assertEqual(cli_main(["check-commit", "-m", "bad commit message"]), 1)


class TestStatusReport(unittest.TestCase):
    def test_status_fresh_vs_populated_phase1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_home = base / "home"
            fake_home.mkdir()
            runtime_root = base / "runtime"
            cfg = _make_temp_config(runtime_root)

            with mock.patch("dayzctl.status.Path.home", return_value=fake_home), mock.patch(
                "dayzctl.status._run_systemctl_user", return_value=(3, "inactive")
            ):
                fresh = collect_status(cfg)
                by_label = {c.label: c for c in fresh}
                self.assertEqual(by_label["Runtime directories"].state, "TODO")
                self.assertEqual(by_label["secrets.env configured"].state, "TODO")
                self.assertEqual(by_label["SteamCMD & steamclient.so"].state, "TODO")
                self.assertEqual(by_label["systemd --user units installed"].state, "TODO")
                report = format_status_report(fresh)
                self.assertIn("Phase 1: CachyOS Host & Tailscale Prep", report)
                self.assertIn("Phase 4: Lifecycle & Backups", report)

                # Populate Phase 1 runtime items
                for sub in ("steamcmd", "workshop", "server", "profiles", "backups"):
                    (runtime_root / sub).mkdir(parents=True, exist_ok=True)
                steamcmd_sh = runtime_root / "steamcmd" / "steamcmd.sh"
                steamcmd_sh.write_text("#!/bin/sh\n", encoding="utf-8")
                steamcmd_sh.chmod(0o755)
                sdk_so = fake_home / ".steam" / "sdk64" / "steamclient.so"
                sdk_so.parent.mkdir(parents=True)
                sdk_so.write_bytes(b"so")

                secrets = runtime_root / "secrets.env"
                secrets.write_text(
                    'STEAM_USER="alice"\nADMIN_PASSWORD="pw1"\nRCON_PASSWORD="pw2"\n',
                    encoding="utf-8",
                )
                secrets.chmod(0o600)

                systemd_dir = fake_home / ".config" / "systemd" / "user"
                systemd_dir.mkdir(parents=True)
                for unit in ("dayz-server.service", "dayz-backup.service", "dayz-backup.timer"):
                    (systemd_dir / unit).write_text("[Unit]\n", encoding="utf-8")

                pop = {c.label: c for c in collect_status(cfg)}
                self.assertEqual(pop["Runtime directories"].state, "PASS")
                self.assertEqual(pop["SteamCMD & steamclient.so"].state, "PASS")
                self.assertEqual(pop["secrets.env configured"].state, "PASS")
                self.assertEqual(pop["systemd --user units installed"].state, "PASS")
                self.assertEqual(pop["server.toml tailscale_ipv4"].state, "PASS")


if __name__ == "__main__":
    unittest.main()
