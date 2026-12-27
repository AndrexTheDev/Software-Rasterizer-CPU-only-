#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Schnelle Kern-Tests für Game Sight (stdlib `unittest`, ohne Engine/Browser).

Deckt die reinen Python-Bausteine ab, die sich ohne GPU/Xvfb/Chromium prüfen lassen —
inklusive der Fehlerfälle, die in der großen Suite (tests/run_tests.py) nicht vorkommen.

    python3 -m unittest discover -s tests -v
    python3 tests/test_core.py
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
SCRIPT = REPO_ROOT / "see_game.py"
if not SCRIPT.is_file():
    SCRIPT = TESTS_DIR / "see_game.py"
sys.path.insert(0, str(SCRIPT.parent))

import see_game as sg  # noqa: E402


class TmpMixin:
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="gs_core_")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()


class TestZipSafety(TmpMixin, unittest.TestCase):
    def _extract(self, name: str, entries):
        zp = self.tmp / f"{name}.zip"
        with zipfile.ZipFile(zp, "w") as zf:
            for fn, data in entries:
                zf.writestr(fn, data)
        dest = self.tmp / f"out_{name}"
        sg.safe_extract_zip(zp, dest)
        return dest

    def test_rejects_parent_traversal(self):
        with self.assertRaises(ValueError):
            self._extract("dotdot", [("../../escape.txt", "x")])

    def test_rejects_absolute_path(self):
        with self.assertRaises(ValueError):
            self._extract("abs", [("/tmp/game_sight_escape.txt", "x")])

    def test_accepts_nested_path(self):
        dest = self._extract("nested", [("sub/ok.txt", "inhalt")])
        self.assertEqual((dest / "sub" / "ok.txt").read_text(), "inhalt")

    def test_does_not_write_outside_destination(self):
        try:
            self._extract("dotdot2", [("../../game_sight_escape_marker.txt", "x")])
        except ValueError:
            pass
        self.assertFalse((self.tmp.parent / "game_sight_escape_marker.txt").exists())


    def test_too_many_entries_is_rejected(self):
        zp = self.tmp / "viele.zip"
        with zipfile.ZipFile(zp, "w") as zf:
            for i in range(20):
                zf.writestr(f"f{i}.txt", "x")
        old = sg.MAX_ZIP_ENTRIES
        sg.MAX_ZIP_ENTRIES = 10
        try:
            with self.assertRaises(ValueError):
                sg.safe_extract_zip(zp, self.tmp / "out_viele")
        finally:
            sg.MAX_ZIP_ENTRIES = old

    def test_oversized_archive_is_rejected(self):
        zp = self.tmp / "gross.zip"
        with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("big.bin", b"\0" * (2 * 1024 * 1024))
        old = sg.MAX_ZIP_TOTAL_BYTES
        sg.MAX_ZIP_TOTAL_BYTES = 1024 * 1024
        try:
            with self.assertRaises(ValueError):
                sg.safe_extract_zip(zp, self.tmp / "out_gross")
        finally:
            sg.MAX_ZIP_TOTAL_BYTES = old


class TestResolution(unittest.TestCase):
    def test_portrait_is_kept(self):
        self.assertEqual(sg.compute_project_resolution({"vp_width": 480, "vp_height": 720}, "auto"), (480, 720))

    def test_4k_is_downscaled_with_aspect(self):
        w, h = sg.compute_project_resolution({"vp_width": 3840, "vp_height": 2160}, "auto")
        self.assertLessEqual(w, 1280)
        self.assertAlmostEqual(w / h, 16 / 9, places=2)

    def test_extreme_aspect_never_collapses(self):
        # Vor dem Fix ergab ein 10000x10-Projekt hier 1280x8 (unbrauchbar für Screenshots).
        w, h = sg.compute_project_resolution({"vp_width": 10000, "vp_height": 10}, "auto")
        self.assertGreaterEqual(min(w, h), 64, f"{w}x{h} ist zu klein zum Rendern")

    def test_explicit_resolution_has_minimum(self):
        self.assertEqual(sg.compute_project_resolution({"vp_width": 800, "vp_height": 450}, "0x0"), (160, 120))

    def test_invalid_string_falls_back_to_project_size(self):
        self.assertEqual(sg.compute_project_resolution({"vp_width": 800, "vp_height": 450}, "quatsch"), (800, 450))

    def test_missing_metadata_uses_defaults(self):
        self.assertEqual(sg.compute_project_resolution({}, "auto"), (1280, 720))


class TestProjectGodotParsing(TmpMixin, unittest.TestCase):
    def _parse(self, text: str):
        d = self.tmp / "p"
        d.mkdir(exist_ok=True)
        (d / "project.godot").write_text(text, encoding="utf-8")
        return sg.parse_project_godot(d / "project.godot")

    def test_basic_fields(self):
        info = self._parse(
            'config_version=5\n\n[application]\nconfig/name="Mein Spiel"\nrun/main_scene="res://main.tscn"\n'
            'config/features=PackedStringArray("4.7", "GL Compatibility")\n\n'
            '[display]\nwindow/size/viewport_width=480\nwindow/size/viewport_height=720\n\n'
            '[rendering]\nrenderer/rendering_method="gl_compatibility"\n'
        )
        self.assertEqual(info["name"], "Mein Spiel")
        self.assertEqual(info["main_scene"], "res://main.tscn")
        self.assertEqual(info["minor_version"], "4.7")
        self.assertEqual((info["vp_width"], info["vp_height"]), (480, 720))
        self.assertEqual(info["rendering_method"], "gl_compatibility")
        self.assertFalse(info["has_csharp"])

    def test_equal_sign_inside_value(self):
        info = self._parse('[application]\nconfig/name="A=B"\n')
        self.assertEqual(info["name"], "A=B")

    def test_csharp_feature_is_detected(self):
        info = self._parse('[application]\nconfig/features=PackedStringArray("4.7", "C#")\n')
        self.assertTrue(info["has_csharp"])

    def test_empty_file_returns_defaults(self):
        info = self._parse("")
        self.assertEqual((info["vp_width"], info["vp_height"]), (1280, 720))

    def test_missing_file_does_not_raise(self):
        info = sg.parse_project_godot(self.tmp / "gibtsnicht" / "project.godot")
        self.assertIsInstance(info, dict)


class TestGodotLogParsing(unittest.TestCase):
    def test_script_error_with_location_and_noise(self):
        log = "\n".join([
            "Godot Engine v4.7.2.stable",
            "[GS-SCENE-MARK] res://kaputt.tscn",
            "SCRIPT ERROR: Invalid call. Nonexistent function 'foo' in base 'Nil'.",
            "   at: _ready (res://scripts/kaputt.gd:42)",
            "ERROR: 2 resources still in use at exit (run with --verbose for details).",
        ])
        la = sg.parse_godot_log(log, "t")
        errs = la["errors_by_segment"]["res://kaputt.tscn"]
        self.assertTrue(any("Invalid call" in e["message"] for e in errs))
        self.assertTrue(any("kaputt.gd:42" in (e.get("location") or "") for e in errs))
        self.assertTrue(any("resources still in use" in h for h in la["hints"]))
        self.assertFalse(any("resources still in use" in e["message"] for e in la["errors"]))

    def test_crlf_log(self):
        la = sg.parse_godot_log("SCRIPT ERROR: boom\r\n\tat: _ready (res://a.gd:1)\r\n", "t")
        self.assertEqual(la["errors"][0]["kind"], "script_error")
        self.assertIn("a.gd:1", la["errors"][0]["location"])

    def test_parse_error_kind(self):
        la = sg.parse_godot_log("Parse Error: Expected end of statement\n", "t")
        self.assertEqual(la["errors"][0]["kind"], "parse_error")

    def test_missing_resource_is_collected(self):
        la = sg.parse_godot_log("ERROR: Failed loading resource: res://art/fehlt.png.\n", "t")
        self.assertTrue(any("fehlt.png" in m for m in la["missing_resources"]))

    def test_ansi_colors_are_stripped(self):
        la = sg.parse_godot_log("\x1b[31mSCRIPT ERROR: colored\x1b[0m\n\t\x1b[36mat: _ready (res://a.gd:7)\x1b[0m\n", "t")
        self.assertEqual(la["errors"][0]["kind"], "script_error")
        self.assertNotIn("\x1b", la["errors"][0]["message"])
        self.assertIn("a.gd:7", la["errors"][0]["location"])

    def test_duplicate_errors_are_counted(self):
        log = "SCRIPT ERROR: gleich\nSCRIPT ERROR: gleich\nSCRIPT ERROR: gleich\n"
        la = sg.parse_godot_log(log, "t")
        self.assertEqual(la["errors"][0]["count"], 3)


class TestProjectCopy(TmpMixin, unittest.TestCase):
    def test_readonly_source_copy_is_writable(self):
        """Regression: read-only Quellen (chmod 444/555) machten die Arbeitskopie schreibgeschützt ->
        Godot-Import und Probe-Autoload scheiterten (auf dem CI-Runner gefunden)."""
        src = self._make("readonly_proj")
        for f in src.rglob("*"):
            if f.is_file():
                f.chmod(0o444)
        src.chmod(0o555)
        try:
            dst = self.tmp / "ro_copy"
            sg.copy_project_to(src, dst)
            (dst / "probe_neu.gd").write_text("extends Node\n")
            self.assertTrue((dst / "probe_neu.gd").is_file())
        finally:
            src.chmod(0o755)
            for f in src.rglob("*"):
                if f.is_file():
                    f.chmod(0o644)

    def _make(self, name: str = "proj") -> Path:
        p = self.tmp / name
        (p / ".git").mkdir(parents=True)
        (p / ".git" / "config").write_text("secret")
        (p / ".godot").mkdir()
        (p / "project.godot").write_text('[application]\nconfig/name="X"\n')
        (p / "main.tscn").write_text("[gd_scene format=3]\n")
        return p

    def test_ignores_vcs_and_cache_dirs(self):
        src = self._make()
        dst = self.tmp / "copy"
        sg.copy_project_to(src, dst)
        self.assertTrue((dst / "project.godot").is_file())
        self.assertFalse((dst / ".git").exists())
        self.assertFalse((dst / ".godot").exists())

    def test_output_dir_inside_project_is_not_copied(self):
        src = self._make()
        out = src / "game_sight_out"
        (out / "shots").mkdir(parents=True)
        (out / "shots" / "a.png").write_bytes(b"x")
        dst = self.tmp / "copy2"
        sg.copy_project_to(src, dst, out_dir=out)
        self.assertFalse((dst / "game_sight_out").exists())

    def test_original_is_untouched(self):
        src = self._make()
        dst = self.tmp / "copy3"
        sg.copy_project_to(src, dst)
        self.assertFalse((src / ".godot").exists() is False)  # .godot existiert im Original weiterhin
        self.assertTrue((src / ".git" / "config").is_file())


class TestAutoloadInjection(TmpMixin, unittest.TestCase):
    def test_appends_to_existing_section_and_is_idempotent(self):
        d = self.tmp / "p"
        d.mkdir()
        (d / "project.godot").write_text('[application]\nconfig/name="X"\n\n[autoload]\nMusicPlayer="*res://MusicPlayer.tscn"\n', encoding="utf-8")
        sg.inject_autoload(d, "extends Node\n")
        sg.inject_autoload(d, "extends Node\n")
        txt = (d / "project.godot").read_text(encoding="utf-8")
        self.assertEqual(txt.count("[autoload]"), 1)
        self.assertIn("MusicPlayer=", txt)
        self.assertEqual(txt.count("GameSightProbe="), 1)

    def test_creates_section_when_missing(self):
        d = self.tmp / "p2"
        d.mkdir()
        (d / "project.godot").write_text('[application]\nconfig/name="X"\n', encoding="utf-8")
        sg.inject_autoload(d, "extends Node\n")
        txt = (d / "project.godot").read_text(encoding="utf-8")
        self.assertIn("[autoload]", txt)
        self.assertIn('GameSightProbe="*res://game_sight_probe.gd"', txt)


class TestScenePriority(TmpMixin, unittest.TestCase):
    def test_levels_and_menus_before_prefabs(self):
        d = self.tmp / "p"
        (d / "player").mkdir(parents=True)
        (d / "levels").mkdir(parents=True)
        for rel in ("player/player.tscn", "bullet.tscn", "levels/level_01.tscn", "shop_menu.tscn"):
            (d / rel).write_text("[gd_scene format=3]\n")
        ranked = sg.find_scenes_in_proj(d)
        self.assertIn("res://levels/level_01.tscn", ranked[:2])
        self.assertNotIn("res://bullet.tscn", ranked[:2])


class TestOriginalPathHint(unittest.TestCase):
    def test_local_project_is_mapped_back(self):
        hint = sg.original_path_hint("sub", {"source_type": "local_project", "original_path": "/work/spiel"})
        self.assertEqual(hint, "/work/spiel/sub")

    def test_zip_keeps_zip_reference(self):
        hint = sg.original_path_hint(".", {"source_type": "zip", "zip": "https://x/y.zip", "used_subdir_in_zip": "paket"})
        self.assertIn("y.zip", hint)
        self.assertIn("paket", hint)


class TestTempCleanup(TmpMixin, unittest.TestCase):
    """Regression: --dry-run/--list-projects ließen jeweils eine komplette Projektkopie in /var/tmp liegen."""

    def _proj(self) -> Path:
        proj = self.tmp / "proj"
        proj.mkdir()
        (proj / "project.godot").write_text('[application]\nconfig/name="Cleanup"\nrun/main_scene="res://main.tscn"\n')
        (proj / "main.tscn").write_text("[gd_scene format=3]\n\n[node name=\"Main\" type=\"Node2D\"]\n")
        return proj

    def test_no_run_dir_left_behind(self):
        proj = self._proj()
        work = self.tmp / "work"
        for extra in (["--dry-run"], ["--list-projects"]):
            subprocess.run([sys.executable, str(SCRIPT), "--project", str(proj), "--work-dir", str(work), *extra],
                           capture_output=True, text=True, timeout=180, check=False)
            leftovers = sorted(p.name for p in work.glob("run_*"))
            self.assertEqual(leftovers, [], f"{extra} hinterlässt Lauf-Ordner: {leftovers}")

    def test_keep_work_keeps_run_dir(self):
        proj = self._proj()
        work = self.tmp / "work2"
        subprocess.run([sys.executable, str(SCRIPT), "--project", str(proj), "--work-dir", str(work),
                        "--dry-run", "--keep-work"], capture_output=True, text=True, timeout=180, check=False)
        self.assertTrue(list(work.glob("run_*")), "--keep-work muss den Lauf-Ordner behalten")


class TestCliContract(unittest.TestCase):
    """CLI-Vertrag, der ohne Engine/Browser in Sekunden prüfbar ist."""

    def _run(self, *args: str, cwd: Path | None = None, timeout: int = 120):
        cmd = [sys.executable, str(SCRIPT), *args]
        return subprocess.run(cmd, cwd=str(cwd or REPO_ROOT), capture_output=True, text=True, timeout=timeout)

    def test_version(self):
        r = self._run("--version")
        self.assertEqual(r.returncode, 0)
        self.assertIn(sg.VERSION, r.stdout)

    def test_check_json(self):
        r = self._run("--check", "--json-check")
        self.assertEqual(r.returncode, 0)
        self.assertIn('"components"', r.stdout)

    def test_missing_project_path_fails_cleanly(self):
        r = self._run("--project", str(Path(tempfile.gettempdir()) / "gibt_es_nicht_gs"), "--dry-run")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("FEHLER", r.stdout + r.stderr)

    def test_help_lists_core_flags(self):
        r = self._run("--help")
        self.assertEqual(r.returncode, 0)
        for flag in ("--project", "--repo", "--zip", "--engine", "--dry-run", "--list-projects", "--json-check"):
            self.assertIn(flag, r.stdout)

    def test_autodiscovery_finds_game_next_to_script(self):
        """Regressionstest: Lag das Spiel im selben Ordner wie see_game.py, fand die Auto-Suche nichts."""
        if not ((SCRIPT.parent / "project.godot").exists() or (SCRIPT.parent / "index.html").exists()):
            self.skipTest("Kein Spiel/Projekt direkt neben see_game.py vorhanden")
        r = self._run("--list-projects", cwd=SCRIPT.parent)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Gefundene Godot-Projekte", r.stdout)
        self.assertNotIn("Kein Spiel im Workspace gefunden", r.stdout)

    def test_list_projects_shows_original_paths_not_temp_copies(self):
        r = self._run("--project", ".", "--list-projects")
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("/var/tmp/game_sight_work/run_", r.stdout.split("(in der isolierten Arbeitskopie")[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
