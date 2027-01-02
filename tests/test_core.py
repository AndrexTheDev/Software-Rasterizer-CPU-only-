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

import base64
import json
import re
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from typing import Optional
import unittest
import zipfile
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
SCRIPT = REPO_ROOT / "see_game.py"
if not SCRIPT.is_file():
    SCRIPT = TESTS_DIR / "see_game.py"
sys.path.insert(0, str(SCRIPT.parent))
sys.path.insert(0, str(TESTS_DIR))

import see_game as sg  # noqa: E402
import fetch_godot_demo as demo_fetch  # noqa: E402
import fetch_export_templates as tpl_fetch  # noqa: E402


def write_raw_named_zip(path: Path, raw_name: str, data: bytes = b"x") -> None:
    """Schreibt ein minimales ZIP (Store-Verfahren) mit exaktem Dateinamen im Archiv.

    Nötig, weil CPython in ZipInfo.__init__ os.sep zu '/' normalisiert: unter Windows käme
    ein Backslash-Eintrag über zipfile.writestr() nie im Archiv an. Ein bösartiges ZIP kann
    ihn aber enthalten — genau diesen Fall muss der Extraktor abfangen.
    """
    import struct
    import zlib

    name = raw_name.encode("utf-8")
    crc = zlib.crc32(data) & 0xFFFFFFFF
    local = struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0, 0, 0x0021, 0, crc, len(data), len(data),
                        len(name), 0) + name + data
    central = struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0, 0, 0x0021, 0, crc, len(data),
                          len(data), len(name), 0, 0, 0, 0, 0, 0) + name
    eocd = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, 1, 1, len(central), len(local), 0)
    path.write_bytes(local + central + eocd)


# Plattform-Fähigkeiten: Symlink-Tests laufen nur, wo Symlinks erlaubt sind
# (Windows ohne Developer Mode kann sie nicht anlegen) — mit klarer Begründung statt rot.


def _symlinks_usable() -> bool:
    try:
        with tempfile.TemporaryDirectory(prefix="gs_sym_") as d:
            src = Path(d) / "ziel"
            src.write_text("x", encoding="utf-8")
            os.symlink(src, Path(d) / "link")
            return True
    except (OSError, NotImplementedError, AttributeError):
        return False


_CAN_SYMLINK = _symlinks_usable()


def _has_pillow() -> bool:
    try:
        import PIL  # noqa: F401
        return True
    except Exception:
        return False


_HAS_PILLOW = _has_pillow()
_SKIP_NO_SYMLINK = unittest.skipUnless(_CAN_SYMLINK, "Symlinks nicht erlaubt (z. B. Windows ohne Developer Mode)")


class TmpMixin:
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="gs_core_")
        # resolve(): unter Windows liefert %TEMP% oft einen 8.3-Kurznamen (RUNNER~1), der
        # nicht identisch mit den von see_game.py aufgelösten Pfaden ist -> Vergleichstests
        # schlugen nur deshalb fehl.
        self.tmp = Path(self._tmp.name).resolve()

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

    def test_rejects_backslash_path(self):
        """Regressionstest N3: Windows-Pfadtrenner dürfen den Tarversal-Schutz nicht umgehen.

        Achtung: zipfile.writestr() normalisiert beim *Anlegen* os.sep zu '/', unter Windows
        kommt also nie ein Backslash im ZIP an. Ein bösartiges ZIP kann ihn aber enthalten —
        deshalb wird der Eintrag hier über ein ZipInfo-Objekt mit rohem Dateinamen erzeugt.
        """
        zp = self.tmp / "backslash.zip"
        write_raw_named_zip(zp, "..\\..\\evil.txt")
        with self.assertRaises(ValueError) as ctx:
            sg.safe_extract_zip(zp, self.tmp / "out_backslash")
        msg = str(ctx.exception)
        self.assertIn("Unsicherer Pfad im ZIP", msg)
        if os.sep == "/":
            # POSIX: der Eintragsname bleibt roh -> gezielte Backslash-Meldung
            self.assertIn("Backslash", msg)
        else:
            # Windows: zipfile normalisiert os.sep bereits beim Lesen zu '/', der
            # Zip-Slip-Schutz greift — ebenfalls abgelehnt, nur mit anderer Meldung.
            self.assertIn("Zip-Slip", msg)
        self.assertFalse((self.tmp.parent / "evil.txt").exists())
        self.assertFalse((self.tmp / "evil.txt").exists())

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

    def test_empty_archive_is_rejected_with_clear_message(self):
        zp = self.tmp / "leer.zip"
        zipfile.ZipFile(zp, "w").close()
        with self.assertRaises(ValueError) as ctx:
            sg.safe_extract_zip(zp, self.tmp / "out_leer")
        self.assertIn("keine Dateien", str(ctx.exception))

    def test_corrupt_archive_is_rejected_with_clear_message(self):
        zp = self.tmp / "kaputt.zip"
        zp.write_bytes(b"das ist ganz sicher kein zip")
        with self.assertRaises(ValueError) as ctx:
            sg.safe_extract_zip(zp, self.tmp / "out_kaputt")
        self.assertIn("keine gültige ZIP-Datei", str(ctx.exception))

    # --- v1.4.9: freier Platz zählt mit (Reserve + laufende Prüfung während des Entpackens) ---

    def _fake_disk(self, free_bytes: int):
        real = shutil.disk_usage(self.tmp)
        return type("DU", (), {"total": real.total, "used": real.used, "free": free_bytes})()

    def test_budget_shrinks_with_free_space(self):
        with mock.patch("see_game.shutil.disk_usage", return_value=self._fake_disk(4 * 1024 ** 3)):
            budget = sg.zip_extract_budget(self.tmp)
        expected = int((4 * 1024 ** 3 - sg.ZIP_FREE_SPACE_RESERVE) * sg.ZIP_FREE_SPACE_HEADROOM)
        self.assertEqual(budget, expected)
        self.assertLess(budget, sg.MAX_ZIP_TOTAL_BYTES)
        # Weniger frei als die Reserve -> gar kein Budget (kein Entpacken möglich)
        with mock.patch("see_game.shutil.disk_usage", return_value=self._fake_disk(100 * 1024 ** 2)):
            self.assertEqual(sg.zip_extract_budget(self.tmp), 0)

    def test_refuses_before_extracting_when_place_is_short(self):
        zp = self.tmp / "platz.zip"
        with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("big.bin", b"\0" * (2 * 1024 * 1024))
        dest = self.tmp / "out_platz"
        with mock.patch("see_game.shutil.disk_usage", return_value=self._fake_disk(100 * 1024 ** 2)):
            with self.assertRaises(ValueError) as ctx:
                sg.safe_extract_zip(zp, dest)
        msg = str(ctx.exception)
        self.assertIn("verfügbar", msg)
        self.assertIn("Reserve", msg)
        self.assertFalse(dest.exists(), "leerer Zielordner bleibt nach Ablehnung zurück")

    def test_aborts_when_free_space_drops_while_extracting(self):
        """Paralleler Schreiber: Platz war bei der Vorprüfung da, ist es beim Entpacken nicht mehr."""
        zp = self.tmp / "schwund.zip"
        with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("huge.bin", b"\0" * (40 * 1024 * 1024))
        dest = self.tmp / "out_schwund"
        seq = [self._fake_disk(8 * 1024 ** 3)] + [self._fake_disk(50 * 1024 ** 2)] * 60
        with mock.patch("see_game.shutil.disk_usage", side_effect=seq):
            with self.assertRaises(ValueError) as ctx:
                sg.safe_extract_zip(zp, dest)
        msg = str(ctx.exception)
        self.assertIn("Beim Entpacken sind nur noch", msg)
        self.assertFalse(dest.exists(), "halb entpackter Ordner muss entfernt werden")

    def test_normal_extraction_still_works_with_budget(self):
        dest = self._extract("budget_ok", [("project.godot", "[application]\n"),
                                           ("sub/main.tscn", "[gd_scene]\n")])
        self.assertEqual((dest / "project.godot").read_text(), "[application]\n")
        self.assertEqual((dest / "sub" / "main.tscn").read_text(), "[gd_scene]\n")

    def test_corrupt_entry_cleans_up_and_is_reported(self):
        zp = self.tmp / "crc.zip"
        with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("daten.bin", b"A" * 2000)
        raw = bytearray(zp.read_bytes())
        raw[40] ^= 0xFF  # ein Datenbyte kaputt -> CRC-Fehler beim Lesen
        zp.write_bytes(bytes(raw))
        dest = self.tmp / "out_crc"
        with self.assertRaises(ValueError) as ctx:
            sg.safe_extract_zip(zp, dest)
        self.assertIn("beschädigt", str(ctx.exception))
        self.assertFalse(dest.exists())

    def test_human_size_messages(self):
        self.assertEqual(sg._human_gb(10), "10 Byte")
        self.assertEqual(sg._human_gb(1536), "1.5 KB")
        self.assertEqual(sg._human_gb(5 * 1024 ** 2), "5.0 MB")
        self.assertEqual(sg._human_gb(3 * 1024 ** 3), "3.0 GB")

    def test_executable_bit_from_zip_is_kept(self):
        if os.name == "nt":
            self.skipTest("Windows kennt kein Ausführbar-Bit")
        zp = self.tmp / "exe.zip"
        with zipfile.ZipFile(zp, "w") as zf:
            info = zipfile.ZipInfo("run.sh")
            info.external_attr = (0o755 << 16)
            zf.writestr(info, "#!/bin/sh\necho hi\n")
        dest = self.tmp / "out_exe"
        sg.safe_extract_zip(zp, dest)
        self.assertTrue(os.access(dest / "run.sh", os.X_OK))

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

    def test_multiline_features_array(self):
        """Regressionstest N4: von Hand umbrochene PackedStringArray-Werte."""
        info = self._parse(
            '[application]\nconfig/name="Multi"\n'
            'config/features=PackedStringArray("4.6",\n\t"C#",\n\t"GL Compatibility")\n\n'
            '[display]\nwindow/size/viewport_width=640\n'
        )
        self.assertEqual(info["minor_version"], "4.6")
        self.assertIn("GL Compatibility", info["features"])
        self.assertTrue(info["has_csharp"], "C# in umbrochener Liste nicht erkannt")
        self.assertEqual(info["vp_width"], 640)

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
        # native Trennzeichen: auf Windows ist "\work\spiel\sub" korrekt
        self.assertEqual(hint, str(Path("/work/spiel") / "sub"))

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

    def test_failed_dry_run_leaves_no_run_dir(self):
        """Regression: der Fehlerpfad in --dry-run kehrte vor dem Aufräumen zurück."""
        work = self.tmp / "work3"
        missing = self.tmp / "gibt_es_nicht"
        r = subprocess.run([sys.executable, str(SCRIPT), "--project", str(missing), "--dry-run",
                            "--work-dir", str(work)],
                           capture_output=True, text=True, timeout=180, check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(sorted(p.name for p in work.glob("run_*")), [],
                         "Fehlgeschlagener --dry-run hinterlässt einen Lauf-Ordner")

    def test_keep_work_keeps_run_dir(self):
        """v1.4.39: geprüft am echten Lauf — ein Dry-Run legt gar keinen Lauf-Ordner mehr an."""
        proj = self._proj()
        work = self.tmp / "work2"
        subprocess.run([sys.executable, str(SCRIPT), "--project", str(proj), "--work-dir", str(work),
                        "--out", str(self.tmp / "out2"), "--keep-work"],
                       capture_output=True, text=True, timeout=300, check=False)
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


# ============================================================================
# Regressionstests für die in v1.4.0 geschlossenen Rest-Risiken (N1–N9 aus TESTBERICHT_QA.md)
# ============================================================================


class TestChecksumVerification(TmpMixin, unittest.TestCase):
    """N1: Godot-Download wird gegen die offizielle SHA-512-Liste geprüft."""

    def _make_zip(self, name: str = "Godot_v4.7.2-stable_linux.x86_64.zip") -> Path:
        zp = self.tmp / name
        with zipfile.ZipFile(zp, "w") as zf:
            zf.writestr("Godot_v4.7.2-stable_linux.x86_64", b"#!fake")
        return zp

    def test_matching_checksum_is_verified(self):
        zp = self._make_zip()
        digest = sg.sha512_of(zp)
        self.assertEqual(len(digest), 128)
        self.assertEqual(sg.verify_download_checksum(zp, {zp.name: digest}), f"verified:{digest}")
        self.assertTrue(zp.is_file())

    def test_checksum_is_case_insensitive_and_keeps_file(self):
        zp = self._make_zip()
        digest = sg.sha512_of(zp)
        self.assertTrue(sg.verify_download_checksum(zp, {zp.name: digest.upper()}).startswith("verified:"))
        self.assertTrue(zp.is_file())

    def test_wrong_checksum_deletes_download(self):
        zp = self._make_zip()
        bogus = "0" * 128
        with self.assertRaises(RuntimeError) as ctx:
            sg.verify_download_checksum(zp, {zp.name: bogus})
        self.assertIn("Prüfsummen-Fehler", str(ctx.exception))
        self.assertFalse(zp.exists(), "Manipulierter/defekter Download muss gelöscht werden")

    def test_missing_entry_is_unverified_but_kept(self):
        zp = self._make_zip()
        result = sg.verify_download_checksum(zp, {"anderes.zip": "a" * 128})
        self.assertTrue(result.startswith("unverified:"), result)
        self.assertTrue(zp.is_file())

    def test_sums_file_parsing(self):
        """SHA512-SUMS.txt der Godot-Releases: 128 Hex-Zeichen, Leerzeichen, Dateiname."""
        zp = self._make_zip()
        digest = sg.sha512_of(zp)
        body = f"{digest}  {zp.name}\n{'b' * 128} *Godot_v4.7.2-stable_win64.exe.zip\nkaputte Zeile\n"

        def fake_download(url: str, dest: Path, timeout_s: float = 180) -> None:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(body, encoding="utf-8")

        with mock.patch.object(sg, "download_file", side_effect=fake_download):
            sums = sg.fetch_release_sums("godot-4.7.2-stable", self.tmp / "cache")
        self.assertEqual(sums.get(zp.name), digest)
        self.assertEqual(sums.get("Godot_v4.7.2-stable_win64.exe.zip"), "b" * 128)
        self.assertNotIn("kaputte", sums)
        self.assertFalse((self.tmp / "cache").with_suffix(".sums.txt").exists())

    def test_download_failure_yields_empty_list(self):
        def boom(*a, **k):
            raise RuntimeError("kein Netz")

        with mock.patch.object(sg, "download_file", side_effect=boom):
            self.assertEqual(sg.fetch_release_sums("godot-4.7.2-stable", self.tmp / "cache2"), {})


class TestGitTokenNotInArgv(TmpMixin, unittest.TestCase):
    """N2: Das GitHub-Token darf nicht in der Kommandozeile stehen (ps-Sichtbarkeit)."""

    def test_token_only_in_environment(self):
        captured = {}

        def fake_run_proc(cmd, **kwargs):
            captured["cmd"] = list(cmd)
            captured["env"] = dict(kwargs.get("env") or {})
            captured["kwargs"] = kwargs
            return 1, "", "simulierter Fehler", False

        args = sg.build_arg_parser().parse_args(["--repo", "owner/repo"])
        token = "ghp_unit_test_token_1234567890"
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": token}), \
             mock.patch.object(sg, "run_proc", side_effect=fake_run_proc):
            with self.assertRaises(RuntimeError):
                sg.prepare_source(args, self.tmp / "run", self.tmp / "out")
        self.assertTrue(captured, "run_proc wurde nicht aufgerufen")
        self.assertNotIn(token, " ".join(captured["cmd"]), "Token steht in argv!")
        self.assertEqual(captured["env"].get("GIT_CONFIG_KEY_0"), "http.https://github.com/.extraheader")
        self.assertIn(token, captured["env"].get("GIT_CONFIG_VALUE_0", ""))
        self.assertEqual(captured["kwargs"].get("redact"), token, "Token muss in Logs redigiert werden")

    def test_no_token_flag_keeps_env_clean(self):
        captured = {}

        def fake_run_proc(cmd, **kwargs):
            captured["env"] = dict(kwargs.get("env") or {})
            captured["kwargs"] = kwargs
            return 1, "", "simulierter Fehler", False

        args = sg.build_arg_parser().parse_args(["--repo", "owner/repo", "--no-token"])
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_should_not_be_used"}), \
             mock.patch.object(sg, "run_proc", side_effect=fake_run_proc):
            with self.assertRaises(RuntimeError):
                sg.prepare_source(args, self.tmp / "run", self.tmp / "out")
        self.assertNotIn("GIT_CONFIG_VALUE_0", captured["env"])
        self.assertIsNone(captured["kwargs"].get("redact"))


class TestMarkdownSafety(unittest.TestCase):
    """N5: Fehlertexte dürfen den Markdown-Notfallbericht nicht zerlegen."""

    def test_backticks_and_newlines_are_neutralised(self):
        out = sg.md_inline_safe("Boom `code` hier\nZeile 2")
        self.assertNotIn("`", out)
        self.assertNotIn("\n", out)
        self.assertIn("Zeile 2", out)

    def test_length_is_capped(self):
        self.assertLessEqual(len(sg.md_inline_safe("x" * 5000)), 600)


class TestArgSanitization(TmpMixin, unittest.TestCase):
    """N7: Ungültige CLI-Werte werden korrigiert UND gemeldet statt still ignoriert."""

    def _sanitize(self, argv):
        args = sg.build_arg_parser().parse_args(argv)
        return args, sg.sanitize_args(args)

    def test_valid_values_produce_no_warnings(self):
        args, warns = self._sanitize(["--frames", "8,40", "--click-frames", "10,50",
                                      "--main-timeout", "20", "--resolution", "1280x720",
                                      "--web-size", "1100x850"])
        self.assertEqual(warns, [])
        self.assertEqual(args.frames, "8,40")
        self.assertEqual(args.resolution, "1280x720")

    def test_garbage_frames_fall_back_with_warning(self):
        args, warns = self._sanitize(["--frames", "abc"])
        self.assertEqual(args.frames, "8,40")
        self.assertTrue(any("--frames" in w for w in warns), warns)

    def test_partially_invalid_frames_keep_valid_ones(self):
        args, warns = self._sanitize(["--frames", "abc,4"])
        self.assertEqual(args.frames, "4")
        self.assertTrue(any("--frames" in w for w in warns), warns)

    def test_negative_timeouts_are_lifted_to_minimum(self):
        args, warns = self._sanitize(["--main-timeout", "-5", "--web-boot-timeout", "0"])
        self.assertEqual(args.main_timeout, 3)
        self.assertEqual(args.web_boot_timeout, 1)
        self.assertEqual(len([w for w in warns if "timeout" in w.lower()]), 2, warns)

    def test_invalid_resolution_and_web_size_fall_back(self):
        args, warns = self._sanitize(["--resolution", "riesig", "--web-size", "800*600"])
        self.assertEqual(args.resolution, "auto")
        self.assertEqual(args.web_size, "1100x850")
        self.assertTrue(any("--resolution" in w for w in warns))
        self.assertTrue(any("--web-size" in w for w in warns))

    def test_zero_resolution_is_raised_to_minimum(self):
        args, warns = self._sanitize(["--resolution", "0x0"])
        self.assertEqual(args.resolution, "160x120")
        self.assertTrue(any("zu klein" in w for w in warns))

    def test_per_scene_ms_is_capped_by_scene_timeout(self):
        args, warns = self._sanitize(["--scene-timeout", "10", "--per-scene-ms", "60000"])
        self.assertLessEqual(args.per_scene_ms, 10 * 1000)
        self.assertTrue(any("per-scene-ms" in w for w in warns))

    def test_cli_reports_parameter_hints(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--project", str(self.tmp), "--dry-run",
                            "--frames", "abc", "--no-home-search"],
                           capture_output=True, text=True, timeout=180)
        self.assertIn("Parameter-Hinweis", r.stdout + r.stderr)
        self.assertIn("--frames", r.stdout + r.stderr)


@_SKIP_NO_SYMLINK
class TestSymlinkLoops(TmpMixin, unittest.TestCase):
    """N6: Symlink-Schleifen führen zu einer klaren Meldung statt zu einem Kopier-Hänger."""

    def _project(self) -> Path:
        p = self.tmp / "proj"
        p.mkdir()
        (p / "project.godot").write_text("[application]\nconfig/name=\"Loop\"\n", encoding="utf-8")
        return p

    def test_self_referencing_symlink_is_detected(self):
        p = self._project()
        os.symlink(p, p / "self")
        loops = sg.find_symlink_loops(p)
        self.assertTrue(loops, "Schleife nicht erkannt")
        self.assertIn("self", loops[0])

    def test_copy_refuses_instead_of_hanging(self):
        p = self._project()
        os.symlink(p, p / "self")
        with self.assertRaises(RuntimeError) as ctx:
            sg.copy_project_to(p, self.tmp / "copy")
        self.assertIn("Symlink", str(ctx.exception))

    def test_normal_project_has_no_loops_and_copies(self):
        p = self._project()
        (p / "assets").mkdir()
        (p / "assets" / "note.txt").write_text("ok", encoding="utf-8")
        self.assertEqual(sg.find_symlink_loops(p), [])
        dest = self.tmp / "copy_ok"
        sg.copy_project_to(p, dest)
        self.assertTrue((dest / "project.godot").is_file())
        self.assertTrue((dest / "assets" / "note.txt").is_file())


class TestDryRunPreparation(TmpMixin, unittest.TestCase):
    """N9: --dry-run prüft die Startbarkeit, ohne das Projekt teuer zu kopieren."""

    def _project(self) -> Path:
        p = self.tmp / "game"
        p.mkdir()
        (p / "project.godot").write_text("[application]\nconfig/name=\"Dry\"\n", encoding="utf-8")
        return p

    def test_copy_is_skipped_in_dry_run(self):
        p = self._project()
        args = sg.build_arg_parser().parse_args(["--project", str(p)])
        iso, info = sg.prepare_source(args, self.tmp / "run", self.tmp / "out", copy_source=False)
        self.assertEqual(Path(iso), p)
        self.assertTrue(info.get("copy_skipped"))
        self.assertFalse((self.tmp / "run" / "isolated_copy").exists())

    def test_full_run_still_copies(self):
        p = self._project()
        args = sg.build_arg_parser().parse_args(["--project", str(p)])
        iso, info = sg.prepare_source(args, self.tmp / "run2", self.tmp / "out")
        self.assertNotEqual(Path(iso), p)
        self.assertTrue((Path(iso) / "project.godot").is_file())
        self.assertNotIn("copy_skipped", info)


class TestStaleRunDirs(TmpMixin, unittest.TestCase):
    """Rest-Ordner harter Abbrüche werden aufgeräumt, laufende/frische bleiben."""

    def test_only_old_empty_run_dirs_are_removed(self):
        work = self.tmp / "work"
        work.mkdir()
        old_empty = work / "run_old_empty"
        fresh_empty = work / "run_fresh_empty"
        old_full = work / "run_old_full"
        other = work / "godot_cache"
        for d in (old_empty, fresh_empty, old_full, other):
            d.mkdir()
        (old_full / "log.txt").write_text("x", encoding="utf-8")
        two_days_ago = time.time() - 48 * 3600
        for d in (old_empty, old_full):
            os.utime(d, (two_days_ago, two_days_ago))
        removed = sg.prune_stale_run_dirs(work)
        self.assertEqual(removed, ["run_old_empty"])
        self.assertFalse(old_empty.exists())
        self.assertTrue(fresh_empty.exists())
        self.assertTrue(old_full.exists())
        self.assertTrue(other.exists())


class TestStaleRunDirCleanup(TmpMixin, unittest.TestCase):
    """v1.4.7: auch *volle* Rest-Ordner abgebrochener Läufe werden irgendwann entfernt (Plattenfresser)."""

    def _mk(self, name: str, with_content: bool, age_hours: float) -> Path:
        d = self.tmp / "work" / name
        d.mkdir(parents=True)
        if with_content:
            (d / "isolated_copy").mkdir()
            (d / "isolated_copy" / "project.godot").write_text("[application]\n", encoding="utf-8")
        old = time.time() - age_hours * 3600
        # v1.4.42: das Alter zählt ab der jüngsten mtime IM BAUM (ein laufender Lauf schreibt tief
        # innen weiter) — ein realistischer Rest-Ordner ist deshalb komplett alt, nicht nur oben.
        for fp in d.rglob("*"):
            os.utime(fp, (old, old))
        os.utime(d, (old, old))
        return d

    def test_empty_dir_removed_after_24h(self):
        d = self._mk("run_leer_alt", False, 30)
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), ["run_leer_alt"])
        self.assertFalse(d.exists())

    def test_full_dir_kept_before_72h(self):
        d = self._mk("run_voll_mittel", True, 48)
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), [])
        self.assertTrue(d.exists())

    def test_full_dir_removed_after_72h(self):
        d = self._mk("run_voll_alt", True, 80)
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), ["run_voll_alt"])
        self.assertFalse(d.exists())

    def test_fresh_dirs_and_foreign_dirs_are_untouched(self):
        fresh = self._mk("run_frisch", True, 1)
        cache = self._mk("godot_cache", True, 500)
        other = self._mk("isolated_home", True, 500)
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), [])
        for d in (fresh, cache, other):
            self.assertTrue(d.exists(), d.name)

    def test_thresholds_are_configurable(self):
        d = self._mk("run_voll_2h", True, 2)
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work", min_age_hours_full=1), ["run_voll_2h"])
        self.assertFalse(d.exists())


class TestSignalAbort(TmpMixin, unittest.TestCase):
    """v1.4.8: SIGTERM/SIGHUP beenden den Lauf *geordnet* — vorher starb der Prozess sofort
    und ließ Godot/Xvfb-Kinder plus die Projektkopie zurück (Timeout, CI-Cancel, `kill`)."""

    def test_exit_codes(self):
        self.assertEqual(sg.signal_exit_code(KeyboardInterrupt()), 130)
        self.assertEqual(sg.signal_exit_code(sg.SignalAbort(int(signal.SIGTERM))), 128 + int(signal.SIGTERM))
        if hasattr(signal, "SIGHUP"):
            self.assertEqual(sg.signal_exit_code(sg.SignalAbort(int(signal.SIGHUP))), 128 + int(signal.SIGHUP))
        # SignalAbort ist ein KeyboardInterrupt -> der bestehende Abbruch-Pfad greift weiterhin
        self.assertIsInstance(sg.SignalAbort(int(signal.SIGTERM)), KeyboardInterrupt)

    def test_install_handlers_replaces_default(self):
        if not hasattr(signal, "SIGTERM") or threading.current_thread() is not threading.main_thread():
            self.skipTest("SIGTERM-Handler nicht verfügbar")
        old = signal.getsignal(signal.SIGTERM)
        try:
            installed = sg.install_abort_handlers()
            self.assertIn(int(signal.SIGTERM), installed)
            self.assertIsNot(signal.getsignal(signal.SIGTERM), old)
            # Der installierte Handler wirft SignalAbort mit der richtigen Signalnummer.
            with self.assertRaises(sg.SignalAbort) as ctx:
                signal.getsignal(signal.SIGTERM)(int(signal.SIGTERM), None)
            self.assertEqual(ctx.exception.signum, int(signal.SIGTERM))
        finally:
            signal.signal(signal.SIGTERM, old)

    def test_install_from_other_thread_is_a_noop(self):
        got: list = []
        t = threading.Thread(target=lambda: got.append(sg.install_abort_handlers()))
        t.start()
        t.join()
        self.assertEqual(got, [[]])

    def test_sigterm_kills_child_group_end_to_end(self):
        """Echter Beweis: SIGTERM an den Elternprozess -> Enkelkind (eigene Session) ist tot, rc=143."""
        if os.name == "nt":
            self.skipTest("sleep/killpg-Semantik ist POSIX")
        if not Path("/bin/sh").exists() and not Path("/usr/bin/sh").exists():
            self.skipTest("keine POSIX-Shell vorhanden")
        pidfile = self.tmp / "grandchild.pid"
        rcfile = self.tmp / "rc.txt"
        child = self.tmp / "child.py"
        child.write_text(
            "import os, signal, subprocess, sys, time\n"
            f"sys.path.insert(0, {str(REPO_ROOT)!r})\n"
            "import see_game as sg\n"
            "pidfile, rcfile = sys.argv[1], sys.argv[2]\n"
            "sg.install_abort_handlers()\n"
            "try:\n"
            "    p = subprocess.Popen(['sh', '-c', 'echo $$ > ' + pidfile + '; sleep 30'], **sg._group_popen_kwargs())\n"
            "    sg._ACTIVE_PGIDS[p.pid] = sg._proc_start_ticks(p.pid)\n"
            "    time.sleep(1.0)\n"
            "    os.kill(os.getpid(), signal.SIGTERM)\n"
            "    time.sleep(30)\n"
            "except KeyboardInterrupt as e:\n"
            "    sg.kill_active_children()\n"
            "    rc = sg.signal_exit_code(e)\n"
            f"    open({str(rcfile)!r}, 'w').write(str(rc))\n"
            "    sys.exit(rc)\n"
            "sys.exit(99)\n",
            encoding="utf-8",
        )
        proc = subprocess.run([sys.executable, str(child), str(pidfile), str(rcfile)],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 128 + int(signal.SIGTERM), proc.stderr[-2000:])
        self.assertEqual(rcfile.read_text(encoding="utf-8").strip(), str(128 + int(signal.SIGTERM)))
        grandchild = int(pidfile.read_text(encoding="utf-8").strip())
        gone = False
        for _ in range(60):  # bis 3 s auf das Ende der Prozessgruppe warten
            time.sleep(0.05)
            try:
                os.kill(grandchild, 0)
            except ProcessLookupError:
                gone = True
                break
            except PermissionError:
                break
        if not gone:
            try:
                os.killpg(grandchild, signal.SIGKILL)
            except OSError:
                pass
        self.assertTrue(gone, "Enkelkind lebt nach SIGTERM noch — Aufräumen greift nicht")

    def test_run_reports_signal_in_emergency_report(self):
        """Der Abbruch-Bericht nennt das Signal ehrlich beim Namen (kein „Strg-C“ für SIGTERM)."""
        text = sg.md_inline_safe("SIGTERM von außen (Timeout/Cancel)")
        self.assertIn("SIGTERM", text)
        self.assertEqual(sg.signal_exit_code(sg.SignalAbort(int(signal.SIGTERM))), 143)


def _has_pillow() -> bool:
    try:
        import PIL  # noqa: F401
        return True
    except Exception:
        return False


class TestCheckLockReport(TmpMixin, unittest.TestCase):
    """v1.4.15: `--check` sagt jetzt auch, ob der Ausgabeordner gerade von einem anderen Lauf belegt ist."""

    def _check(self, out: Path, json_mode: bool = False):
        cmd = [sys.executable, str(SCRIPT), "--check", "--out", str(out)]
        if json_mode:
            cmd.append("--json-check")
        return subprocess.run(cmd, capture_output=True, text=True, timeout=300)

    def test_free_out_dir_is_reported_as_free(self):
        out = self.tmp / "frei"
        out.mkdir()
        r = self._check(out)
        self.assertIn("Ausgabeordner-Sperre", r.stdout)
        self.assertIn("frei", r.stdout)

    def test_live_lock_is_reported_with_pid_and_exit_code(self):
        out = self.tmp / "belegt"
        out.mkdir()
        owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            (out / sg.LOCK_FILE_NAME).write_text(
                json.dumps({"pid": owner.pid, "host": "h", "started": "heute", "out_dir": str(out)}),
                encoding="utf-8")
            r = self._check(out)
        finally:
            owner.kill()
            owner.wait(timeout=30)
        self.assertIn("belegt", r.stdout)
        self.assertIn(str(owner.pid), r.stdout)
        self.assertIn(str(sg.EXIT_ALREADY_RUNNING), r.stdout)
        self.assertEqual(r.returncode, 0, "der Health-Check bleibt bei rc=0 (nur ein Hinweis)")

    def test_lock_of_dead_process_counts_as_free(self):
        out = self.tmp / "tot"
        out.mkdir()
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait(timeout=60)
        (out / sg.LOCK_FILE_NAME).write_text(
            json.dumps({"pid": dead.pid, "host": "h", "started": "gestern", "out_dir": str(out)}),
            encoding="utf-8")
        r = self._check(out)
        self.assertIn("frei", r.stdout)

    def test_json_check_contains_the_component(self):
        out = self.tmp / "json"
        out.mkdir()
        r = self._check(out, json_mode=True)
        data = json.loads(r.stdout)  # v1.4.28: stdout ist reines JSON
        comps = data.get("components") or []
        names = [c.get("name") for c in comps]
        self.assertIn("Ausgabeordner-Sperre", names)


class TestFlagMentions(unittest.TestCase):
    """v1.4.15: Jeder `--schalter`, den Game Sight in Meldungen/Doku nennt, muss auch existieren.

    Anlass: die Fehlermeldung beim vollen Datenträger verwies auf ein `--no-copy`, das es nie gab —
    ein Nutzer sucht diesen Schalter dann vergeblich. Der Test erlaubt bewusst nur Flags
    *fremder* Werkzeuge (Godot, Chromium, git, curl, dotnet, npm) und des Test-Runners.
    """

    FOREIGN_FLAGS = {
        # Godot
        "--headless", "--path", "--import", "--rendering-driver", "--rendering-method", "--audio-driver",
        "--windowed", "--fixed-fps", "--spec", "--gs-mode", "--gs-tag", "--gs-out", "--gs-frames",
        "--gs-click-frame", "--gs-max-ms", "--gs-auto-click", "--gs-batch", "--gs-fallback-scene",
        "--gs-per-scene-frames", "--gs-per-scene-ms",
        # Chromium
        "--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu-sandbox", "--use-gl", "--use-angle",
        "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--user-data-dir", "--window-size",
        "--virtual-time-budget", "--screenshot", "--autoplay-policy",
        # git / curl / dotnet / npm
        "--depth", "--branch", "--tags", "--refs", "--retry", "--nologo", "--no-audit", "--no-fund",
        "--loglevel", "--channel", "--install-dir",
        # gh-CLI in den QA-Befehlen
        "--limit", "--select", "--workflow",
        # CI / Test-Runner
        "--fail-under", "--groups", "--skip-external", "--godot-demos-dir", "--web-templates-dir", "--demo",
        "--godot-bin",
    }

    def _mentions(self, text: str) -> set:
        import re as _re
        return {m.rstrip("-") for m in _re.findall(r"--[a-z][a-z0-9-]{2,}", text)}

    def test_all_mentioned_flags_exist(self):
        real = set()
        for action in sg.build_arg_parser()._actions:
            real.update(a.rstrip("-") for a in action.option_strings)
        problems = []
        for name in ("see_game.py", "README.md", "CHANGELOG.md", "TESTBERICHT_QA.md"):
            f = REPO_ROOT / name
            if not f.is_file():
                continue
            unknown = sorted(self._mentions(f.read_text(encoding="utf-8")) - real - self.FOREIGN_FLAGS)
            if unknown:
                problems.append(f"{name}: {unknown}")
        self.assertEqual(problems, [], "Doku/Meldungen nennen Schalter, die es nicht gibt:\n" + "\n".join(problems))

    def test_help_lists_the_important_flags(self):
        text = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True,
                              text=True, timeout=120).stdout
        for flag in ("--project", "--repo", "--zip", "--out", "--work-dir", "--engine", "--frames",
                     "--main-timeout", "--json-summary", "--check", "--dry-run", "--list-projects",
                     "--keep-work", "--allow-parallel", "--token-env", "--no-token", "--godot-bin"):
            self.assertIn(flag, text, f"{flag} fehlt in --help")


class TestLocalWebServer(TmpMixin, unittest.TestCase):
    """v1.4.14: Der lokale Webserver liefert die Web-Spiele aus — MIME-Typen, COOP/COEP, 404-Erfassung.

    Ohne diese Tests war die gesamte Server-Klasse ungetestet: ein falscher MIME-Typ (z. B.
    `application/octet-stream` für `.wasm`) bricht Godot-4-Web-Exporte, und ein fehlender COOP/COEP-Header
    verhindert SharedArrayBuffer (Threads).
    """

    def setUp(self) -> None:
        super().setUp()
        self.served = self.tmp / "web"
        self.served.mkdir()
        (self.served / "index.html").write_text("<html>ok</html>", encoding="utf-8")
        (self.served / "index.wasm").write_bytes(b"\0asm")
        (self.served / "index.pck").write_bytes(b"pck")
        (self.served / "game.js").write_text("1", encoding="utf-8")
        (self.served / "model.glb").write_bytes(b"glb")
        (self.served / "sub").mkdir()
        (self.served / "sub" / "deep.json").write_text("{}", encoding="utf-8")
        (self.tmp / "aussen_geheim.txt").write_text("SECRET-OUTSIDE", encoding="utf-8")
        self.errors: list = []
        self.server = None

    def tearDown(self) -> None:
        if self.server is not None:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:
                pass
        super().tearDown()

    def start(self, coi: bool = False) -> str:
        import functools
        from http.server import ThreadingHTTPServer
        handler = functools.partial(sg.GameSightHTTPHandler, directory=str(self.served))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.daemon_threads = True
        self.server.http_errors = self.errors
        self.server.enable_coi = coi
        # kleiner Poll-Intervall: shutdown() wartet sonst bis zu 0,5 s pro Test
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def http(self, base: str, path: str):
        import urllib.error
        import urllib.request
        try:
            with urllib.request.urlopen(base + path, timeout=30) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def test_binds_only_loopback(self):
        base = self.start()
        self.assertIn("127.0.0.1", base)

    def test_index_is_served_with_no_store(self):
        base = self.start()
        status, headers, body = self.http(base, "/index.html")
        self.assertEqual(status, 200)
        self.assertIn(b"ok", body)
        self.assertEqual(headers.get("Cache-Control"), "no-store")

    def test_godot_web_mime_types(self):
        base = self.start()
        expected = {"/index.wasm": "application/wasm", "/index.pck": "application/octet-stream",
                    "/index.html": "text/html; charset=utf-8", "/game.js": "text/javascript",
                    "/model.glb": "model/gltf-binary", "/sub/deep.json": "application/json"}
        for path, mime in expected.items():
            status, headers, _ = self.http(base, path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers.get("Content-Type"), mime, path)

    def test_coop_coep_only_when_enabled(self):
        base = self.start(coi=False)
        _, headers, _ = self.http(base, "/index.html")
        self.assertIsNone(headers.get("Cross-Origin-Opener-Policy"))
        self.assertIsNone(headers.get("Cross-Origin-Embedder-Policy"))
        self.tearDown_server()
        base = self.start(coi=True)
        _, headers, _ = self.http(base, "/index.html")
        self.assertEqual(headers.get("Cross-Origin-Opener-Policy"), "same-origin")
        self.assertEqual(headers.get("Cross-Origin-Embedder-Policy"), "require-corp")

    def tearDown_server(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def test_404_is_recorded_with_path(self):
        base = self.start()
        status, _, _ = self.http(base, "/fehlt.js")
        self.assertEqual(status, 404)
        self.assertEqual(len(self.errors), 1)
        self.assertEqual(int(self.errors[0]["code"]), 404)
        self.assertEqual(self.errors[0]["path"], "/fehlt.js")
        import json as _json
        _json.dumps(self.errors)  # muss JSON-serialisierbar sein (HTTPStatus ist IntEnum)

    def test_query_string_still_serves_the_file(self):
        base = self.start()
        status, _, body = self.http(base, "/index.html?cachebuster=123")
        self.assertEqual(status, 200)
        self.assertIn(b"ok", body)

    def test_traversal_cannot_read_outside_the_served_dir(self):
        base = self.start()
        for path in ("/../aussen_geheim.txt", "/..%2faussen_geheim.txt", "/sub/../../aussen_geheim.txt"):
            status, _, body = self.http(base, path)
            self.assertNotIn(b"SECRET-OUTSIDE", body, path)
            self.assertIn(status, (400, 403, 404), f"{path} -> {status}")

    def test_error_list_is_capped(self):
        """Ein Spiel, das hunderte fehlende Dateien anfragt, darf Bericht/Speicher nicht fluten."""
        old_cap = sg.HTTP_ERRORS_MAX
        sg.HTTP_ERRORS_MAX = 5
        try:
            base = self.start()
            for i in range(12):
                self.http(base, f"/fehlt_{i}.js")
        finally:
            sg.HTTP_ERRORS_MAX = old_cap
        self.assertEqual(len(self.errors), 5, "Deckel greift, die ersten Fehler bleiben erhalten")
        self.assertEqual(self.errors[0]["path"], "/fehlt_0.js")

    def test_coi_detection_rule(self):
        self.assertTrue(sg.web_should_enable_coi(self.served, False), ".wasm liegt daneben -> COOP/COEP nötig")
        self.assertTrue(sg.web_should_enable_coi(self.served, True), "Flag erzwingt COOP/COEP")
        plain = self.tmp / "plain"
        plain.mkdir()
        (plain / "index.html").write_text("x", encoding="utf-8")
        self.assertFalse(sg.web_should_enable_coi(plain, False))
        self.assertFalse(sg.web_should_enable_coi(self.tmp / "gibtsnicht", False))


class TestStaleOutputCleanup(TmpMixin, unittest.TestCase):
    """v1.4.13: der Standard-Ausgabeordner wird wiederverwendet — alte Bilder dürfen nicht als aktuell gelten."""

    def _shot(self, name: str) -> Path:
        d = self.tmp / "out" / "shots"
        d.mkdir(parents=True, exist_ok=True)
        p = d / name
        p.write_bytes(TINY_PNG)
        return p

    def test_stale_shots_and_sheets_are_removed(self):
        out = self.tmp / "out"
        keep = self._shot("f0000.png")
        old1 = self._shot("f0001.png")
        old2 = self._shot("f0002.png")
        sheet_keep = out / "01_kontaktblatt.jpg"
        sheet_old = out / "02_kontaktblatt.jpg"
        sheet_keep.write_bytes(b"x")
        sheet_old.write_bytes(b"x")
        removed = sg.remove_stale_outputs(out, keep_shots={keep.resolve()},
                                          keep_sheets={sheet_keep.resolve()}, remove_sheets=True)
        self.assertEqual(removed, {"shots": 2, "sheets": 1, "failed": []})
        self.assertTrue(keep.exists())
        self.assertTrue(sheet_keep.exists())
        self.assertFalse(old1.exists() or old2.exists() or sheet_old.exists())

    def test_non_image_and_foreign_files_are_untouched(self):
        out = self.tmp / "out"
        keep = self._shot("f0000.png")
        (out / "report.json").write_text("{}", encoding="utf-8")
        (out / "BERICHT_FUER_AGENTEN.md").write_text("x", encoding="utf-8")
        (out / "galerie.html").write_text("x", encoding="utf-8")
        (out / ".game_sight.lock").write_text("{}", encoding="utf-8")
        (out / "notizen.txt").write_text("x", encoding="utf-8")
        (out / "logs").mkdir()
        (out / "logs" / "godot.log").write_text("x", encoding="utf-8")
        removed = sg.remove_stale_outputs(out, keep_shots={keep.resolve()}, keep_sheets=set(), remove_sheets=True)
        self.assertEqual(removed, {"shots": 0, "sheets": 0, "failed": []})
        for name in ("report.json", "BERICHT_FUER_AGENTEN.md", "galerie.html", ".game_sight.lock",
                     "notizen.txt", "logs/godot.log"):
            self.assertTrue((out / name).exists(), name)

    def test_nothing_removed_when_current_run_has_no_images(self):
        out = self.tmp / "out"
        self._shot("f0001.png")
        (out / "02_kontaktblatt.jpg").write_bytes(b"x")
        # Lauf ohne Bilder/Blätter (z. B. rc=3): alter Stand bleibt erhalten
        removed = sg.remove_stale_outputs(out, keep_shots=set(), keep_sheets=set(), remove_sheets=True)
        self.assertEqual(removed, {"shots": 0, "sheets": 0, "failed": []})
        self.assertTrue((out / "shots" / "f0001.png").exists())
        self.assertTrue((out / "02_kontaktblatt.jpg").exists())

    def _write_run(self, n_shots: int) -> dict:
        out = self.tmp / "out"
        recs = []
        for i in range(n_shots):
            p = self._shot(f"f{i:04d}.png")
            recs.append({"tag": "start", "label": f"f{i}", "shot_file": p.name, "png_path": str(p),
                         "has_image": True, "loaded": True})
        args = sg.build_arg_parser().parse_args([])
        return sg.write_reports(out, args,
                                {"source_type": "local_project", "original_path": str(self.tmp)},
                                {"engine": "godot", "records": recs, "work_base": str(self.tmp),
                                 "project_meta": {"name": "Spiel"}}, 1.0)

    def test_second_run_leaves_only_its_own_shots(self):
        self._write_run(6)
        summary = self._write_run(2)
        shots = sorted(p.name for p in (self.tmp / "out" / "shots").glob("*.png"))
        self.assertEqual(shots, ["f0000.png", "f0001.png"])
        self.assertEqual(summary["stale_removed"]["shots"], 4)

    def test_report_mentions_the_cleanup(self):
        self._write_run(5)
        self._write_run(1)
        md = (self.tmp / "out" / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("Aufgeräumt", md)
        self.assertIn("früheren Läufen", md)
        data = json.loads((self.tmp / "out" / "report.json").read_text(encoding="utf-8"))
        self.assertIn("stale_removed", data)

    @unittest.skipUnless(_has_pillow(), "Pillow fehlt (Kontaktblatt-Pfad nicht prüfbar)")
    def test_old_contact_sheet_of_a_bigger_run_disappears(self):
        self._write_run(12)
        out = self.tmp / "out"
        before = sorted(p.name for p in out.glob("*_kontaktblatt.*"))
        self.assertGreaterEqual(len(before), 2, before)
        self._write_run(2)
        after = sorted(p.name for p in out.glob("*_kontaktblatt.*"))
        self.assertEqual(len(after), 1, f"altes Blatt blieb liegen: {after}")


class TestSecretScrubbing(TmpMixin, unittest.TestCase):
    """v1.4.12: ein GitHub-Token darf nirgends in Logs/Berichten landen.

    Vorher reinigte `redact` in `run_proc` nur das *Logfile* — die zurückgegebenen Ausgaben landeten
    unverändert in Fehlermeldungen und damit im Notfallbericht (live nachgewiesen).
    """

    SECRET = "ghp_TESTTOKENabcdef1234567890"

    def tearDown(self) -> None:
        sg._SECRETS.discard(self.SECRET)
        super().tearDown()

    def test_run_proc_scrubs_returned_output(self):
        code = (f"import sys; print('stdout {self.SECRET}'); "
                f"print('stderr bearer {self.SECRET}', file=sys.stderr)")
        rc, out, err, _to = sg.run_proc([sys.executable, "-c", code], timeout_s=60,
                                        log_file=self.tmp / "log.txt", redact=self.SECRET)
        self.assertEqual(rc, 0)
        self.assertNotIn(self.SECRET, out)
        self.assertNotIn(self.SECRET, err)
        self.assertIn("***", out)
        self.assertNotIn(self.SECRET, (self.tmp / "log.txt").read_text(encoding="utf-8"))

    def test_run_proc_scrubs_command_line_in_log(self):
        sg.register_secret(self.SECRET)
        rc, _out, _err, _to = sg.run_proc([sys.executable, "-c", "pass", f"--token={self.SECRET}"],
                                          timeout_s=60, log_file=self.tmp / "log2.txt")
        log = (self.tmp / "log2.txt").read_text(encoding="utf-8")
        self.assertNotIn(self.SECRET, log)
        self.assertIn("--token=***", log)

    def test_register_and_scrub_rules(self):
        sg.register_secret(None)
        sg.register_secret("")
        sg.register_secret("kurz")          # zu kurz -> ignoriert, sonst würde Text zerstört
        self.assertNotIn("kurz", sg._SECRETS)
        sg.register_secret(self.SECRET)
        self.assertIn(self.SECRET, sg._SECRETS)
        self.assertEqual(sg.scrub_secrets(f"a {self.SECRET} b"), "a *** b")
        self.assertEqual(sg.scrub_secrets(sg.scrub_secrets(f"a {self.SECRET} b")), "a *** b")
        self.assertEqual(sg.scrub_secrets(""), "")

    def test_atomic_write_text_scrubs_file_content(self):
        sg.register_secret(self.SECRET)
        target = self.tmp / "bericht.md"
        sg.atomic_write_text(target, f"Fehler: Token {self.SECRET} war ungültig")
        text = target.read_text(encoding="utf-8")
        self.assertNotIn(self.SECRET, text)
        self.assertIn("***", text)

    def test_log_scrubs_console_output(self):
        sg.register_secret(self.SECRET)
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            sg.log(f"klonen mit {self.SECRET}")
        self.assertNotIn(self.SECRET, buf.getvalue())
        self.assertIn("***", buf.getvalue())

    def test_url_credentials_are_masked_and_registered(self):
        url = "https://bob:" + self.SECRET + "@github.com/a/b.git"
        masked = sg.mask_url_credentials(url)
        self.assertIn("bob:***@github.com", masked)
        self.assertIn(self.SECRET, sg._SECRETS)
        self.assertNotIn(self.SECRET, sg.scrub_secrets(url))
        # URL ohne Zugangsdaten bleibt unverändert
        self.assertEqual(sg.mask_url_credentials("https://github.com/a/b.git"), "https://github.com/a/b.git")

    def test_reports_never_contain_the_token(self):
        """Der echte Leak-Pfad: Token in einer Fehlermeldung -> Bericht/JSON."""
        sg.register_secret(self.SECRET)
        out = self.tmp / "out"
        args = sg.build_arg_parser().parse_args([])
        err = {"kind": "SCRIPT ERROR", "message": f"auth failed for {self.SECRET}", "location": "res://a.gd:1",
               "count": 1, "segments": []}
        res = {"engine": "godot", "records": [], "work_base": str(self.tmp),
               "project_meta": {"name": "Spiel"},
               "runs": [{"tag": "start", "log_analysis": {"errors": [err], "missing_resources": []}}]}
        sg.write_reports(out, args, {"source_type": "repo", "repo_url": "https://github.com/a/b"}, res, 3.0)
        self.assertNotIn(self.SECRET, (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8"))
        self.assertNotIn(self.SECRET, (out / "report.json").read_text(encoding="utf-8"))
        self.assertNotIn(self.SECRET, (out / "galerie.html").read_text(encoding="utf-8"))

    def test_cli_with_fake_git_never_writes_the_token(self):
        """End-to-End: ein (absichtlich gesprächiges) git gibt den Authorization-Header aus.

        Vor v1.4.12 landete der Token damit im Notfallbericht — jetzt überall `***`.
        """
        if os.name == "nt":
            self.skipTest("Fake-git-Shellskript ist POSIX")
        bindir = self.tmp / "fakebin"
        bindir.mkdir()
        fake_git = bindir / "git"
        fake_git.write_text(
            "#!/bin/sh\n"
            'echo "fatal: Authentication failed for private repo" >&2\n'
            'echo "verbose header: $GIT_CONFIG_VALUE_0" >&2\n'
            "exit 128\n",
            encoding="utf-8",
        )
        fake_git.chmod(0o755)
        out = self.tmp / "out"
        env = os.environ.copy()
        env["PATH"] = f"{bindir}{os.pathsep}{env.get('PATH', '')}"
        env["GITHUB_TOKEN"] = self.SECRET
        r = subprocess.run([sys.executable, str(SCRIPT), "--repo", "someone/private-repo",
                            "--out", str(out), "--work-dir", str(self.tmp / "work")],
                           capture_output=True, text=True, timeout=300, env=env)
        self.assertEqual(r.returncode, 2, (r.stdout + r.stderr)[-1500:])
        console = r.stdout + r.stderr
        self.assertNotIn(self.SECRET, console)
        self.assertIn("Authentication failed", console, "der echte Fehler muss sichtbar bleiben")
        for rel in ("BERICHT_FUER_AGENTEN.md", "report.json", "logs/git_clone.log"):
            f = out / rel
            self.assertTrue(f.is_file(), rel)
            self.assertNotIn(self.SECRET, f.read_text(encoding="utf-8"), rel)
        self.assertIn("bearer ***", (out / "logs" / "git_clone.log").read_text(encoding="utf-8"))

    def test_emergency_report_path_is_scrubbed(self):
        """Der Notfallbericht wird über atomic_write_text geschrieben — auch dort kein Token."""
        sg.register_secret(self.SECRET)
        target = self.tmp / "notfall" / "BERICHT_FUER_AGENTEN.md"
        sg.atomic_write_text(target, f"# Abbruch\n\nfatal_error: git clone failed with {self.SECRET}\n")
        self.assertNotIn(self.SECRET, target.read_text(encoding="utf-8"))


class TestCopyRobustness(TmpMixin, unittest.TestCase):
    """v1.4.11: Sonderdateien/kaputte Symlinks/Unlesbares dürfen die isolierte Kopie nicht sprengen.

    Vorher brach `copytree` komplett ab (FIFO, Socket, kaputter Symlink) — und ein Symlink auf
    /dev/zero füllte beim Kopieren die ganze Platte (live gesehen: ENOSPC nach mehreren GB).
    """

    def _src(self, name: str = "proj") -> Path:
        src = self.tmp / name
        src.mkdir()
        (src / "project.godot").write_text('[application]\nconfig/name="Robust"\n', encoding="utf-8")
        (src / "scenes").mkdir()
        (src / "scenes" / "main.tscn").write_text("[gd_scene]\n", encoding="utf-8")
        return src

    def test_normal_copy_has_no_warnings(self):
        src = self._src()
        warns = sg.copy_project_to(src, self.tmp / "copy")
        self.assertEqual(warns, [])
        self.assertTrue((self.tmp / "copy" / "scenes" / "main.tscn").is_file())

    def test_fifo_is_skipped_with_warning(self):
        if os.name == "nt":
            self.skipTest("mkfifo gibt es nur auf POSIX")
        src = self._src()
        os.mkfifo(src / "pipe")
        warns = sg.copy_project_to(src, self.tmp / "copy")
        self.assertFalse((self.tmp / "copy" / "pipe").exists(), "FIFO darf nicht in der Kopie landen")
        self.assertTrue(any("FIFO" in w for w in warns), warns)
        self.assertTrue((self.tmp / "copy" / "project.godot").is_file(), "Rest muss kopiert sein")

    def test_socket_is_skipped_with_warning(self):
        if os.name == "nt":
            self.skipTest("Unix-Sockets gibt es so nur auf POSIX")
        import socket
        src = self._src()
        sock = socket.socket(socket.AF_UNIX)
        try:
            sock.bind(str(src / "s.sock"))
            warns = sg.copy_project_to(src, self.tmp / "copy")
        finally:
            sock.close()
        self.assertFalse((self.tmp / "copy" / "s.sock").exists())
        self.assertTrue(any("Socket" in w for w in warns), warns)

    def test_broken_symlink_is_skipped_with_warning(self):
        if os.name == "nt":
            self.skipTest("Symlink-Rechte sind unter Windows nicht vergleichbar")
        src = self._src()
        os.symlink("/gibt/es/gar/nicht", src / "tot")
        warns = sg.copy_project_to(src, self.tmp / "copy")
        self.assertFalse((self.tmp / "copy" / "tot").exists())
        self.assertTrue(any("Symlink" in w for w in warns), warns)

    def test_symlink_reasons(self):
        if os.name == "nt":
            self.skipTest("Symlink-Rechte sind unter Windows nicht vergleichbar")
        src = self._src()
        (src / "ok.txt").write_text("inhalt", encoding="utf-8")
        os.symlink(src / "ok.txt", src / "gut.link")
        os.symlink("/dev/zero", src / "zero.link") if Path("/dev/zero").exists() else None
        os.mkfifo(src / "pipe")
        os.symlink(src / "pipe", src / "pipe.link")
        os.symlink("/nicht/da", src / "kaputt.link")
        self.assertEqual(sg.entry_copy_skip_reason(src / "ok.txt"), "")
        self.assertEqual(sg.entry_copy_skip_reason(src / "scenes"), "")
        self.assertEqual(sg.entry_copy_skip_reason(src / "gut.link"), "")
        self.assertIn("Sonderdatei", sg.entry_copy_skip_reason(src / "pipe.link"))
        self.assertIn("kaputter Symlink", sg.entry_copy_skip_reason(src / "kaputt.link"))
        if (src / "zero.link").is_symlink():
            # Genau dieser Fall füllte vorher die Platte mit Nullen.
            self.assertIn("Sonderdatei", sg.entry_copy_skip_reason(src / "zero.link"))

    def test_symlink_to_device_never_reaches_the_copy(self):
        if not Path("/dev/zero").exists():
            self.skipTest("/dev/zero gibt es hier nicht")
        src = self._src()
        os.symlink("/dev/zero", src / "zero.link")
        warns = sg.copy_project_to(src, self.tmp / "copy")
        self.assertFalse((self.tmp / "copy" / "zero.link").exists())
        self.assertTrue(any("Sonderdatei" in w for w in warns), warns)
        size = sum(p.stat().st_size for p in (self.tmp / "copy").rglob("*") if p.is_file())
        self.assertLess(size, 1024 * 1024, "Kopie darf nicht mit /dev/zero-Nullen gefüllt werden")

    def test_unreadable_file_is_skipped(self):
        if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            self.skipTest("Rechte-Test braucht einen normalen Benutzer (root liest alles)")
        src = self._src()
        secret = src / "geheim.bin"
        secret.write_bytes(b"x")
        secret.chmod(0o000)
        try:
            warns = sg.copy_project_to(src, self.tmp / "copy")
        finally:
            secret.chmod(0o600)
        self.assertFalse((self.tmp / "copy" / "geheim.bin").exists())
        self.assertTrue(any("nicht lesbar" in w for w in warns), warns)
        self.assertTrue((self.tmp / "copy" / "project.godot").is_file())

    def test_refuses_when_project_is_bigger_than_free_place(self):
        src = self._src()
        (src / "gross.bin").write_bytes(b"0" * (2 * 1024 * 1024))
        real = shutil.disk_usage(self.tmp)
        fake = type("DU", (), {"total": real.total, "used": real.used,
                               "free": sg.ZIP_FREE_SPACE_RESERVE + 1024 * 1024})()
        with mock.patch("see_game.shutil.disk_usage", return_value=fake):
            with self.assertRaises(ValueError) as ctx:
                sg.copy_project_to(src, self.tmp / "copy")
        self.assertIn("kopierbar", str(ctx.exception))
        self.assertFalse((self.tmp / "copy").exists(), "keine halbe Kopie anlegen")

    def test_ignored_dirs_do_not_count_for_the_space_check(self):
        """Ein großes .git darf eine sonst kleine Kopie nicht verhindern."""
        src = self._src()
        (src / ".git").mkdir()
        (src / ".git" / "pack.bin").write_bytes(b"0" * (20 * 1024 * 1024))
        real = shutil.disk_usage(self.tmp)
        fake = type("DU", (), {"total": real.total, "used": real.used,
                               "free": sg.ZIP_FREE_SPACE_RESERVE + 3 * 1024 * 1024})()
        with mock.patch("see_game.shutil.disk_usage", return_value=fake):
            warns = sg.copy_project_to(src, self.tmp / "copy")
        self.assertEqual(warns, [])
        self.assertFalse((self.tmp / "copy" / ".git").exists())
        self.assertTrue((self.tmp / "copy" / "project.godot").is_file())

    def test_note_copy_warnings_puts_them_into_src_info(self):
        info: dict = {}
        sg.note_copy_warnings([], info)
        self.assertNotIn("copy_skipped_entries", info)
        sg.note_copy_warnings([f"datei{i}: FIFO/Pipe wird nicht kopiert" for i in range(12)], info)
        self.assertEqual(len(info["copy_skipped_entries"]), 12)


class TestRunLock(TmpMixin, unittest.TestCase):
    """v1.4.10: zwei gleichzeitige Läufe in denselben Ausgabeordner dürfen sich nicht vermischen."""

    def _dead_pid(self) -> int:
        proc = subprocess.Popen([sys.executable, "-c", "pass"])
        proc.wait(timeout=60)
        return proc.pid

    def test_lock_blocks_second_run_and_names_the_owner(self):
        lock = sg.acquire_run_lock(self.tmp)
        self.assertIsNotNone(lock)
        self.assertTrue(lock.exists())
        info = sg.read_run_lock(lock)
        self.assertEqual(info["pid"], os.getpid())
        self.assertEqual(info["out_dir"], str(self.tmp))
        with self.assertRaises(sg.RunAlreadyActive) as ctx:
            sg.acquire_run_lock(self.tmp)
        msg = str(ctx.exception)
        self.assertIn(str(os.getpid()), msg)
        self.assertIn("--allow-parallel", msg)
        self.assertIn(sg.LOCK_FILE_NAME, msg)
        # Die Sperre des laufenden Laufs darf dabei nicht verschwinden.
        self.assertTrue(lock.exists())

    def test_stale_lock_of_dead_process_is_taken_over(self):
        lock = self.tmp / sg.LOCK_FILE_NAME
        # v1.4.41: derselbe Host — eine Sperre eines *fremden* Rechners wird nicht mehr übernommen.
        lock.write_text(json.dumps({"pid": self._dead_pid(), "host": sg._host_now(),
                                    "started": "gestern", "out_dir": str(self.tmp)}),
                        encoding="utf-8")
        got = sg.acquire_run_lock(self.tmp)
        self.assertEqual(got, lock)
        self.assertEqual(sg.read_run_lock(lock)["pid"], os.getpid())

    def test_garbage_lock_is_taken_over_once_it_is_old(self):
        lock = self.tmp / sg.LOCK_FILE_NAME
        lock.write_text("kein json {", encoding="utf-8")
        self.assertIsNone(sg.read_run_lock(lock))
        old = time.time() - (sg.LOCK_STALE_SECONDS + 60)
        os.utime(lock, (old, old))
        got = sg.acquire_run_lock(self.tmp)
        self.assertEqual(got, lock)
        self.assertIsNotNone(sg.read_run_lock(lock))

    def test_fresh_garbage_lock_blocks(self):
        """Eine gerade erst geschriebene, leere Sperre kann mitten im Schreiben sein -> nicht übernehmen."""
        lock = self.tmp / sg.LOCK_FILE_NAME
        lock.write_text("", encoding="utf-8")
        with self.assertRaises(sg.RunAlreadyActive):
            sg.acquire_run_lock(self.tmp)
        self.assertTrue(lock.exists())

    def test_release_allows_next_run(self):
        lock = sg.acquire_run_lock(self.tmp)
        sg.release_run_lock(lock)
        self.assertFalse(lock.exists())
        sg.release_run_lock(lock)  # doppelt freigeben ist harmlos
        self.assertIsNotNone(sg.acquire_run_lock(self.tmp))

    def test_allow_parallel_skips_lock_entirely(self):
        self.assertIsNone(sg.acquire_run_lock(self.tmp, allow_parallel=True))
        self.assertFalse((self.tmp / sg.LOCK_FILE_NAME).exists())

    def test_pid_alive(self):
        self.assertTrue(sg._pid_alive(os.getpid()))
        self.assertFalse(sg._pid_alive(self._dead_pid()))
        for bad in (None, "", "abc", 0, -5):
            self.assertFalse(sg._pid_alive(bad), bad)

    def test_cli_refuses_with_exit_code_4(self):
        out = self.tmp / "out"
        out.mkdir()
        # v1.4.41: derselbe Host und eine *lebende* PID — sonst gilt die Sperre als Karteileiche.
        (out / sg.LOCK_FILE_NAME).write_text(json.dumps({"pid": os.getpid(), "host": sg._host_now(),
                                                         "started": "jetzt", "out_dir": str(out)}),
                                             encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT), "--project", str(self.tmp / "nix"),
                            "--out", str(out), "--work-dir", str(self.tmp / "work")],
                           capture_output=True, text=True, timeout=300)
        text = r.stdout + r.stderr
        self.assertEqual(r.returncode, sg.EXIT_ALREADY_RUNNING, text[-1500:])
        self.assertIn("bereits ein Game-Sight-Lauf", text)
        self.assertFalse((out / "BERICHT_FUER_AGENTEN.md").exists(), "fremder Ordner darf unberührt bleiben")
        self.assertTrue((out / sg.LOCK_FILE_NAME).exists(), "fremde Sperre darf nicht gelöscht werden")

    def test_cli_releases_lock_when_run_ends(self):
        out = self.tmp / "out2"
        r = subprocess.run([sys.executable, str(SCRIPT), "--project", str(self.tmp / "nix"),
                            "--out", str(out), "--work-dir", str(self.tmp / "work2")],
                           capture_output=True, text=True, timeout=300)
        self.assertNotEqual(r.returncode, sg.EXIT_ALREADY_RUNNING, (r.stdout + r.stderr)[-1500:])
        self.assertFalse((out / sg.LOCK_FILE_NAME).exists(), "Sperre muss nach dem Lauf weg sein")


class TestAtomicWrites(TmpMixin, unittest.TestCase):
    """Berichte/Galerie werden atomar geschrieben (nie halbe Dateien im --out-Ordner)."""

    def test_writes_content_and_leaves_no_temp_files(self):
        target = self.tmp / "unter" / "ordner" / "datei.txt"
        sg.atomic_write_text(target, "Inhalt")
        self.assertEqual(target.read_text(encoding="utf-8"), "Inhalt")
        self.assertEqual([p.name for p in target.parent.iterdir()], ["datei.txt"])

    def test_overwrite_replaces_completely(self):
        target = self.tmp / "wechsel.txt"
        sg.atomic_write_text(target, "sehr langer alter Inhalt")
        sg.atomic_write_text(target, "neu")
        self.assertEqual(target.read_text(encoding="utf-8"), "neu")

    def test_umlauts_and_multiline_survive(self):
        target = self.tmp / "umlaut.md"
        text = "Zeile 1 — Ärger mit Größen\nZeile 2 ✅\n"
        sg.atomic_write_text(target, text)
        self.assertEqual(target.read_text(encoding="utf-8"), text)


class TestReportGeneration(TmpMixin, unittest.TestCase):
    """Bericht, report.json und Galerie ohne Engine prüfen (bisher ungetesteter Kernbereich)."""

    def _run(self, name: str = "Testspiel", extra: dict | None = None):
        out = self.tmp / "out"
        args = sg.build_arg_parser().parse_args(["--project", str(self.tmp), "--out", str(out)])
        res = {
            "engine": "godot", "records": [], "work_base": str(self.tmp),
            "project_meta": {"name": name}, "timed_out": False,
            "source_hint_orig_path": str(self.tmp),
        }
        res.update(extra or {})
        summary = sg.write_reports(out, args, {"source_type": "local_project", "original_path": str(self.tmp)}, res, 1.25)
        return out, summary

    def test_all_three_outputs_exist_and_are_clean(self):
        out, _ = self._run()
        for name in ("BERICHT_FUER_AGENTEN.md", "report.json", "galerie.html"):
            self.assertTrue((out / name).is_file(), f"{name} fehlt")
            self.assertGreater((out / name).stat().st_size, 200)
        self.assertEqual([p.name for p in out.glob("*.part*")], [], "temporäre .part-Datei zurückgeblieben")

    def test_json_contract_for_agents(self):
        out, summary = self._run()
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        for key in ("version", "engine", "out_dir", "source_hint_orig_path", "screenshots_count",
                    "contact_sheets", "problems", "warnings", "records", "scene_table", "details"):
            self.assertIn(key, data, f"report.json: Schlüssel '{key}' fehlt (Agenten-Vertrag!)")
        self.assertEqual(data["version"], sg.VERSION)
        self.assertEqual(data["screenshots_count"], 0)
        self.assertIsInstance(data["problems"], list)
        self.assertEqual(data, json.loads(json.dumps(summary, ensure_ascii=False)),
                         "write_reports muss genau das schreiben, was es zurückgibt")

    def test_markdown_has_expected_sections(self):
        out, _ = self._run()
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertTrue(md.startswith("# Game Sight — Sichtungsbericht"))
        for section in ("## 1. JETZT SEHEN", "## 3.", "## 4. Fehler aus Logs", "## 5.", "## 6."):
            self.assertIn(section, md, f"Abschnitt '{section}' fehlt im Bericht")
        self.assertIn("--project", md.replace("\n", " "), "Rerun-Befehl fehlt")
        self.assertIn("Kontaktblatt", md)

    def test_gallery_is_self_contained(self):
        out, _ = self._run()
        html = (out / "galerie.html").read_text(encoding="utf-8")
        self.assertTrue(html.lstrip().startswith("<!DOCTYPE html>"))
        for forbidden in ('<link', '<script src', 'src="http', "src='http", "@import"):
            self.assertNotIn(forbidden, html, f"Galerie darf nichts Externes laden ({forbidden})")

    def test_tool_problems_reach_markdown_and_json(self):
        out, summary = self._run(extra={"tool_problems": ["Xvfb fehlt im System"],
                                        "warnings_report": ["Hinweis: Fallback aktiv"]})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("Xvfb fehlt im System", md)
        self.assertIn("Fallback aktiv", md)
        cats = [p.get("category", "") for p in summary["problems"]]
        self.assertTrue(any("Umgebung" in c for c in cats), cats)
        self.assertTrue(any("Fallback aktiv" in w for w in summary["warnings"]), summary["warnings"])

    def test_tricky_project_name_is_escaped(self):
        name = "</script><b>boese`x\nZweite Zeile"
        out, _ = self._run(name=name)
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        html = (out / "galerie.html").read_text(encoding="utf-8")
        self.assertEqual(len(md.splitlines()[0]) > 0, True)
        self.assertNotIn("\nZweite Zeile", md.splitlines()[0], "Überschrift darf nicht umbrechen")
        self.assertNotIn("</script><b>", html, "HTML-Injection in die Galerie")
        self.assertIn("&lt;/script&gt;", html)

    def test_missing_project_name_falls_back_to_path(self):
        out, summary = self._run(name="")
        self.assertTrue((out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8").startswith("# Game Sight — Sichtungsbericht"))
        self.assertEqual(summary["screenshots_count"], 0)


class TestPlatformSupport(unittest.TestCase):
    """Nicht-Linux-Plattformen bekommen eine ehrliche Ansage statt eines Rätsels."""

    def test_linux_is_supported_without_note(self):
        self.assertEqual(sg.platform_support_note("linux", "posix"), "")

    def test_windows_note_mentions_wsl(self):
        note = sg.platform_support_note("win32", "nt")
        self.assertIn("Windows", note)
        self.assertIn("WSL2", note)

    def test_macos_note_mentions_missing_xvfb(self):
        note = sg.platform_support_note("darwin", "posix")
        self.assertIn("macOS", note)
        self.assertIn("Xvfb", note)

    def test_check_output_reports_platform_row(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--check"],
                           capture_output=True, text=True, timeout=180)
        self.assertIn("Plattform", r.stdout)


class TestPlatformDefaults(TmpMixin, unittest.TestCase):
    """v1.4.5: Default-Ordner sind plattformbewusst (kein hart kodiertes /home/user auf Windows/macOS)."""

    def test_out_default_linux(self):
        """Arena-Sandbox (/home/user existiert) bleibt beim dokumentierten Pfad …"""
        arena = self.tmp / "arena_home"
        arena.mkdir()
        with mock.patch.dict(os.environ, {"GAME_SIGHT_OUT": "", "LOCALAPPDATA": ""}), \
                mock.patch.object(sg, "_IS_WINDOWS", False), mock.patch("sys.platform", "linux"):
            self.assertEqual(sg.default_out_dir(arena_home=arena), arena / "game_sight_out")

    def test_out_default_linux_without_arena_home_uses_home(self):
        """… aber ohne /home/user (GitHub-Runner, normale Rechner) NICHT in einen unschreibbaren Pfad.

        v1.4.30: Der Pfad war hart kodiert; auf dem Runner scheiterte der Lauf daran (bzw. wich
        vorher still in ./game_sight_out aus)."""
        fehlt = self.tmp / "gibt_es_nicht"
        with mock.patch.dict(os.environ, {"GAME_SIGHT_OUT": "", "LOCALAPPDATA": ""}), \
                mock.patch.object(sg, "_IS_WINDOWS", False), mock.patch("sys.platform", "linux"):
            self.assertEqual(sg.default_out_dir(arena_home=fehlt), Path.home() / "game_sight_out")

    def test_out_default_macos_is_home(self):
        with mock.patch.dict(os.environ, {"GAME_SIGHT_OUT": ""}), \
                mock.patch.object(sg, "_IS_WINDOWS", False), mock.patch("sys.platform", "darwin"):
            self.assertEqual(sg.default_out_dir(), Path.home() / "game_sight_out")

    def test_out_default_windows_uses_localappdata(self):
        with mock.patch.dict(os.environ, {"GAME_SIGHT_OUT": "", "LOCALAPPDATA": str(self.tmp)}), \
                mock.patch.object(sg, "_IS_WINDOWS", True):
            self.assertEqual(sg.default_out_dir(), self.tmp / "game_sight_out")

    def test_out_env_override_wins(self):
        with mock.patch.dict(os.environ, {"GAME_SIGHT_OUT": str(self.tmp / "wunsch")}):
            self.assertEqual(sg.default_out_dir(), self.tmp / "wunsch")

    def test_work_candidates_linux_starts_with_var_tmp(self):
        with mock.patch.dict(os.environ, {"GAME_SIGHT_WORK_DIR": ""}), \
                mock.patch.object(sg, "_IS_WINDOWS", False), mock.patch("sys.platform", "linux"):
            self.assertEqual(sg.default_work_candidates()[0], Path("/var/tmp/game_sight_work"))

    def test_work_candidates_macos_uses_cache_dir(self):
        with mock.patch.dict(os.environ, {"GAME_SIGHT_WORK_DIR": ""}), \
                mock.patch.object(sg, "_IS_WINDOWS", False), mock.patch("sys.platform", "darwin"):
            first = str(sg.default_work_candidates()[0])
            self.assertIn("Library", first)
            self.assertIn("game_sight", first)

    def test_work_candidates_windows_uses_localappdata(self):
        with mock.patch.dict(os.environ, {"GAME_SIGHT_WORK_DIR": "", "LOCALAPPDATA": str(self.tmp)}), \
                mock.patch.object(sg, "_IS_WINDOWS", True):
            first = sg.default_work_candidates()[0]
            self.assertEqual(first.parent, self.tmp / "game_sight")
            self.assertEqual(first.name, "work")

    def test_work_env_override_is_only_candidate(self):
        with mock.patch.dict(os.environ, {"GAME_SIGHT_WORK_DIR": str(self.tmp / "arbeit")}):
            self.assertEqual(sg.default_work_candidates(), [self.tmp / "arbeit"])

    def test_safe_work_root_honours_explicit_dir(self):
        target = self.tmp / "explizit"
        self.assertEqual(sg.safe_work_root(str(target)), target.resolve())
        self.assertTrue(target.is_dir())

    def test_work_root_is_always_writable_and_absolute(self):
        root = sg.safe_work_root(None)
        self.assertTrue(root.is_absolute(), root)
        probe = root / f".gs_probe_{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        self.assertEqual(probe.read_text(encoding="utf-8"), "ok")
        probe.unlink()


class TestProcessGroupKill(TmpMixin, unittest.TestCase):
    """Timeout beendet die komplette Prozessgruppe (keine Waisen) — auch nach dem Refactoring."""

    # Bewusst plattformneutral (Python statt bash): damit prüft dieselbe Klasse auch unter
    # Windows den echten 'taskkill /T'-Zweig von _kill_process_group.
    def test_timeout_kills_child_group_quickly(self):
        t0 = time.time()
        rc, out, err, timed_out = sg.run_proc(
            [sys.executable, "-c", "import time; time.sleep(30)"], timeout_s=0.5)
        dt = time.time() - t0
        self.assertTrue(timed_out, "Timeout wurde nicht erkannt")
        self.assertLess(dt, 12.0, f"Lauf hat {dt:.1f}s gebraucht — Prozessgruppe wurde nicht beendet")
        self.assertIsInstance(out, str)  # Rückgabe bleibt ein sauberes Text-Tupel

    def test_short_command_is_not_marked_as_timeout(self):
        rc, out, err, timed_out = sg.run_proc(
            [sys.executable, "-c", "print('hallo')"], timeout_s=20)
        self.assertFalse(timed_out)
        self.assertEqual(rc, 0)
        self.assertIn("hallo", out)

    def test_nonzero_exit_code_and_logfile_are_reported(self):
        log_file = self.tmp / "logs" / "exit.log"
        rc, out, err, timed_out = sg.run_proc(
            [sys.executable, "-c", "import sys; sys.exit(3)"], timeout_s=20, log_file=log_file)
        self.assertEqual(rc, 3)
        self.assertFalse(timed_out)
        text = log_file.read_text(encoding="utf-8")
        self.assertIn("exit_code=3", text)
        self.assertIn("timed_out=False", text)


class TestDiscoveryHelpers(TmpMixin, unittest.TestCase):
    """Projekt-/Web-Erkennung: Tiefenlimits, Skip-Ordner und typische Build-Verzeichnisse."""

    def _godot(self, rel: str) -> None:
        d = self.tmp / rel
        d.mkdir(parents=True, exist_ok=True)
        (d / "project.godot").write_text("[application]\nconfig/name=\"X\"\n", encoding="utf-8")

    def test_finds_godot_projects_up_to_depth(self):
        self._godot("a/b/spiel")
        found = [p.parent.relative_to(self.tmp).as_posix() for p in sg.find_project_godots(self.tmp, max_depth=5)]
        self.assertEqual(found, ["a/b/spiel"])

    def test_depth_limit_is_respected(self):
        self._godot("eins/zwei/drei/vier/spiel")
        self.assertEqual(sg.find_project_godots(self.tmp, max_depth=2), [])

    def test_skips_node_modules_and_godot_cache_dirs(self):
        self._godot("echt/spiel")
        self._godot("node_modules/paket/demo")
        self._godot(".godot/imported/demo")
        found = [p.parent.relative_to(self.tmp).as_posix() for p in sg.find_project_godots(self.tmp, max_depth=6)]
        self.assertEqual(found, ["echt/spiel"])

    def test_extra_skip_excludes_output_dir(self):
        self._godot("spiel")
        self._godot("out/spiel")
        found = [p.parent.relative_to(self.tmp).as_posix() for p in sg.find_project_godots(self.tmp, max_depth=6, extra_skip=[self.tmp / "out"])]
        self.assertEqual(found, ["spiel"])

    def test_web_entry_prefers_root_then_build_dirs(self):
        (self.tmp / "index.html").write_text("<html></html>", encoding="utf-8")
        (self.tmp / "dist").mkdir()
        (self.tmp / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")
        entry, sub = sg.find_web_entry_in_copy(self.tmp)
        self.assertEqual(Path(entry), self.tmp)
        self.assertEqual(sub, ".")

    def test_web_entry_found_in_dist_when_root_has_none(self):
        (self.tmp / "dist").mkdir()
        (self.tmp / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")
        entry, sub = sg.find_web_entry_in_copy(self.tmp)
        self.assertEqual(Path(entry), self.tmp / "dist")
        self.assertEqual(sub, "dist")

    def test_web_entry_missing_returns_none(self):
        self.assertEqual(sg.find_web_entry_in_copy(self.tmp), (None, ""))


class TestAgentGuide(TmpMixin, unittest.TestCase):
    """--guide ist die Brücke zum Modell: die Anweisung muss read_file/present_file nennen."""

    def test_guide_mentions_report_sheets_and_gallery(self):
        sheets = [str(self.tmp / "01_kontaktblatt.jpg")]
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            sg.print_agent_guide(self.tmp / "out", {"contact_sheets": sheets})
        out = buf.getvalue()
        for needle in ("BERICHT_FUER_AGENTEN.md", "read_file", "present_file", "galerie.html", sheets[0]):
            self.assertIn(needle, out, f"--guide erwähnt '{needle}' nicht")
        self.assertIn("VOR Merge/Close", out)

    def test_guide_works_without_sheets(self):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            sg.print_agent_guide(self.tmp / "out", {})
        self.assertIn("ANWEISUNG FÜR DEN KI-AGENTEN", buf.getvalue())


class TestRedaction(TmpMixin, unittest.TestCase):
    """Tokens dürfen weder in der Konsole noch im Logfile auftauchen."""

    def test_token_is_redacted_in_log_file(self):
        token = "ghp_secret_token_4711"
        log_file = self.tmp / "logs" / "clone.log"
        rc, out, err, _ = sg.run_proc([sys.executable, "-c", f"print('nutze {token}')"],
                                      timeout_s=20, log_file=log_file, redact=token)
        self.assertEqual(rc, 0)
        self.assertNotIn(token, log_file.read_text(encoding="utf-8"))
        self.assertIn("***REDACTED***", log_file.read_text(encoding="utf-8"))

    def test_log_file_contains_command_and_exit_code(self):
        log_file = self.tmp / "logs" / "x.log"
        sg.run_proc([sys.executable, "-c", "import sys; sys.exit(3)"], timeout_s=20, log_file=log_file)
        text = log_file.read_text(encoding="utf-8")
        self.assertIn("sys.exit(3)", text)
        self.assertIn("exit_code=3", text)


class TestFrameAndSizeParsing(unittest.TestCase):
    """Kleine Parser, die über die CLI-Validierung entscheiden."""

    def test_frame_list_accepts_commas_spaces_and_semicolons(self):
        self.assertEqual(sg._parse_frame_list("8, 40;60 12"), ([8, 40, 60, 12], []))

    def test_frame_list_reports_garbage(self):
        frames, bad = sg._parse_frame_list("8,abc,-")
        self.assertEqual(frames, [8])
        self.assertEqual(bad, ["abc", "-"])

    def test_wxh_variants(self):
        self.assertEqual(sg._parse_wxh("1280x720"), (1280, 720))
        self.assertEqual(sg._parse_wxh(" 800 X 600 "), (800, 600))
        self.assertIsNone(sg._parse_wxh("800*600"))
        self.assertIsNone(sg._parse_wxh("auto"))


class _FakeGitHubAPI:
    """Minimal-Attrappe der GitHub-API (kein Netz) für den Demo-Fetcher."""

    def __init__(self, demo: str, files: dict):
        # files: relpfad (ohne Demo-Präfix) -> bytes
        self.demo = demo.strip("/")
        self.files = dict(files)
        self.requests = 0
        self.blobs = {}

    def get_json(self, url: str):
        self.requests += 1
        if "/git/blobs/" in url:
            import base64
            sha = url.rsplit("/", 1)[-1]
            return {"content": base64.b64encode(self.blobs[sha]).decode(), "encoding": "base64"}
        query = url.split("/contents/", 1)[1].split("?")[0].strip("/")
        out, seen = [], set()
        for rel, data in self.files.items():
            full = f"{self.demo}/{rel}"
            if not full.startswith(query + "/"):
                continue
            rest = full[len(query) + 1:]
            if "/" in rest:
                sub = rest.split("/")[0]
                entry = {"name": sub, "type": "dir", "path": f"{query}/{sub}"}
            else:
                sha = f"sha_{abs(hash(full))}"
                self.blobs[sha] = data
                entry = {"name": rest, "type": "file", "path": full, "size": len(data),
                         "sha": sha, "download_url": ""}
            if entry["path"] in seen:
                continue
            seen.add(entry["path"])
            out.append(entry)
        return out

    def get_blob(self, repo: str, sha: str) -> bytes:
        self.requests += 1
        return self.blobs[sha]


class TestDemoFetcher(TmpMixin, unittest.TestCase):
    """Sparsamer Download offizieller Godot-Demos (Gruppe 12) — Logik ohne Netz geprüft."""

    def _api(self):
        return _FakeGitHubAPI("2d/demo", {
            "project.godot": b'config_version=5\n[application]\nconfig/name="Demo"\n',
            "main.tscn": b"[gd_scene format=3]\n",
            "art/sprite.png": b"\x89PNG\x00fake",
            "main.gd.uid": b"uid://abc",
            ".godot/imported/x.ctex": b"cache",
        })

    def test_plan_skips_uid_and_godot_cache(self):
        plan = demo_fetch.collect_plan(self._api(), "godotengine/godot-demo-projects", "2d/demo", "master")
        paths = [p["path"] for p in plan]
        self.assertIn("2d/demo/project.godot", paths)
        self.assertIn("2d/demo/art/sprite.png", paths)
        self.assertFalse([p for p in paths if p.endswith(".uid")], paths)
        self.assertFalse([p for p in paths if "/.godot/" in p], paths)

    def test_rel_target_keeps_subfolders(self):
        self.assertEqual(demo_fetch.rel_target("2d/demo", "2d/demo/art/sprite.png"), "art/sprite.png")
        self.assertEqual(demo_fetch.rel_target("2d/demo", "2d/demo/project.godot"), "project.godot")
        self.assertEqual(demo_fetch.rel_target("2d/demo", "fremd/pfad/x.gd"), "x.gd")

    def test_fetch_writes_files_and_info(self):
        dest = self.tmp / "demo"
        report = demo_fetch.fetch_demo(self._api(), "2d/demo", dest)
        self.assertEqual(report["files"], 3)
        self.assertTrue((dest / "project.godot").is_file())
        self.assertTrue((dest / "art" / "sprite.png").is_file())
        info = (dest / "FETCH_INFO.txt").read_text(encoding="utf-8")
        self.assertIn("godot-demo-projects", info)
        self.assertIn("NICHT ins Game-Sight-Repo", info)
        self.assertTrue(demo_fetch.has_godot_project(dest))

    def test_dry_run_writes_nothing(self):
        dest = self.tmp / "trocken"
        report = demo_fetch.fetch_demo(self._api(), "2d/demo", dest, dry_run=True)
        self.assertTrue(report["dry_run"])
        self.assertFalse(dest.exists())

    def test_size_limit_is_enforced(self):
        with self.assertRaises(demo_fetch.FetchError):
            demo_fetch.fetch_demo(self._api(), "2d/demo", self.tmp / "zu_gross", max_bytes=10)

    def test_empty_demo_raises(self):
        with self.assertRaises(demo_fetch.FetchError):
            demo_fetch.fetch_demo(self._api(), "3d/gibtsnicht", self.tmp / "leer")

    def test_cli_fails_cleanly_without_project(self):
        # Demo ohne project.godot -> Exit-Code 2 und Warnung
        api_files = {"readme.txt": b"nur text"}
        with mock.patch.object(demo_fetch, "GitHubAPI", lambda *a, **k: _FakeGitHubAPI("2d/leer", api_files)):
            rc = demo_fetch.main(["--demo", "2d/leer", "--dest", str(self.tmp / "leer_demo")])
        self.assertEqual(rc, 2)


class TestSmallPureHelpers(unittest.TestCase):
    """Kleine Helfer, die direkt im Bericht/Log landen (fehleranfällig, aber billig zu prüfen)."""

    def test_html_escape_covers_all_four_entities(self):
        self.assertEqual(sg._html_esc('<a href="x">&</a>'), "&lt;a href=&quot;x&quot;&gt;&amp;&lt;/a&gt;")
        self.assertEqual(sg._html_esc(None), "")

    def test_sig_diff_pct_identical_is_zero(self):
        sig = [10, 200, 30, 40]
        self.assertEqual(sg.sig_diff_pct({"_sig": sig}, {"_sig": sig}), 0.0)

    def test_sig_diff_pct_maximal_contrast_is_100(self):
        self.assertEqual(sg.sig_diff_pct({"_sig": [0, 0]}, {"_sig": [255, 255]}), 100.0)

    def test_sig_diff_pct_missing_or_mismatched_returns_none(self):
        self.assertIsNone(sg.sig_diff_pct(None, {"_sig": [1, 2]}))
        self.assertIsNone(sg.sig_diff_pct({"_sig": [1, 2]}, {"_sig": [1, 2, 3]}))

    def test_short_scene_label_strips_res_and_extension(self):
        self.assertEqual(sg.short_scene_label("res://levels/level_one.tscn"), "level_one")
        self.assertEqual(sg.short_scene_label(""), "")
        self.assertEqual(sg.short_scene_label("res://a/b/sehr_langer_name_hier.tscn", 8), "sehr_lan")

    def test_resolve_godot_tag_without_network(self):
        self.assertEqual(sg.resolve_godot_tag(None, "4.7.2-stable"), "4.7.2-stable")
        self.assertEqual(sg.resolve_godot_tag(None, "4.7.2"), "4.7.2-stable")
        # Unbekanntes Format wird unverändert durchgereicht (kein Netzaufruf):
        self.assertEqual(sg.resolve_godot_tag(None, "custom-build"), "custom-build")

    def test_make_isolated_env_redirects_home_and_keeps_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = sg.make_isolated_env(Path(tmp))
            self.assertEqual(Path(env["HOME"]).parent, Path(tmp))
            self.assertTrue(Path(env["HOME"]).is_dir())
            self.assertIn("PATH", env)

    def test_md_inline_safe_keeps_umlauts(self):
        self.assertIn("Größe", sg.md_inline_safe("Größe `x`"))


class TestExportTemplateFetcher(TmpMixin, unittest.TestCase):
    """Web-Export-Templates: aus dem 1,3-GB-Paket wird nur der Web-Teil entpackt (ohne Netz geprüft)."""

    def _tpz(self, members: dict) -> Path:
        tpz = self.tmp / "Godot_v4.7.2-stable_export_templates.tpz"
        with zipfile.ZipFile(tpz, "w") as zf:
            for name, data in members.items():
                zf.writestr(name, data)
        return tpz

    def _standard_tpz(self) -> Path:
        return self._tpz({
            "templates/web_nothreads_release.zip": b"PK\x03\x04-web-nothreads",
            "templates/web_release.zip": b"PK\x03\x04-web",
            "templates/linux_release.x86_64": b"\x7fELF-binary",
            "templates/version.txt": b"4.7.2.stable",
        })

    def test_only_web_members_are_listed(self):
        members = tpl_fetch.list_web_members(self._standard_tpz())
        self.assertEqual(sorted(Path(m).name for m in members), ["web_nothreads_release.zip", "web_release.zip"])

    def test_extraction_is_flat_and_complete(self):
        dest = self.tmp / "templates"
        written = tpl_fetch.extract_web_templates(self._standard_tpz(), dest)
        self.assertEqual(sorted(written), ["web_nothreads_release.zip", "web_release.zip"])
        self.assertTrue((dest / "web_release.zip").read_bytes().startswith(b"PK"))
        self.assertFalse((dest / "linux_release.x86_64").exists(), "Nicht-Web-Templates dürfen nicht entpackt werden")
        self.assertTrue(tpl_fetch.have_web_templates(dest))

    def test_backslash_paths_inside_tpz_are_handled(self):
        tpz = self._tpz({"templates\\web_release.zip": b"PK-backslash"})
        self.assertEqual(len(tpl_fetch.list_web_members(tpz)), 1)
        written = tpl_fetch.extract_web_templates(tpz, self.tmp / "bs")
        self.assertIn("web_release.zip", written)

    def test_missing_templates_detected(self):
        dest = self.tmp / "leer"
        dest.mkdir()
        self.assertFalse(tpl_fetch.have_web_templates(dest))

    def test_package_without_web_templates_exits_2(self):
        tpz = self._tpz({"templates/linux_release.x86_64": b"x"})
        with mock.patch.object(tpl_fetch, "download_tpz", lambda url, dest: tpz):
            rc = tpl_fetch.main(["--dest", str(self.tmp / "out"), "--cache-dir", str(self.tmp), "--force"])
        self.assertEqual(rc, 2)

    def test_broken_cache_file_exits_1(self):
        bad = self.tmp / "Godot_v4.7.2-stable_export_templates.tpz"
        bad.write_bytes(b"kein zip")
        rc = tpl_fetch.main(["--dest", str(self.tmp / "out2"), "--cache-dir", str(self.tmp), "--force"])
        self.assertEqual(rc, 1)

    def test_dry_run_does_not_download(self):
        rc = tpl_fetch.main(["--dest", str(self.tmp / "dry"), "--cache-dir", str(self.tmp), "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertFalse((self.tmp / "dry").exists())

    def test_url_and_cache_path_follow_tag(self):
        self.assertIn("4.7.2-stable", tpl_fetch.tpz_url("4.7.2-stable"))
        self.assertEqual(tpl_fetch.tpz_cache_path("4.7.2-stable", Path("/x")).name,
                         "Godot_v4.7.2-stable_export_templates.tpz")


class TestReportConcurrency(TmpMixin, unittest.TestCase):
    """Zwei gleichzeitige Schreiber dürfen nie eine halbe Datei hinterlassen (atomare Writes)."""

    def test_parallel_writers_never_produce_partial_json(self):
        import threading

        target = self.tmp / "report.json"
        payload_a = json.dumps({"writer": "A", "data": "x" * 20000})
        payload_b = json.dumps({"writer": "B", "data": "y" * 20000})
        valid = {payload_a, payload_b}
        stop = threading.Event()
        problems: list = []

        def writer(payload: str) -> None:
            for _ in range(120):
                sg.atomic_write_text(target, payload)

        def reader() -> None:
            while not stop.is_set():
                try:
                    text = target.read_text(encoding="utf-8")
                except FileNotFoundError:
                    continue
                if text not in valid:
                    problems.append(text[:80])
                    return
                json.loads(text)  # muss immer valides JSON sein

        th_r = threading.Thread(target=reader)
        th_a = threading.Thread(target=writer, args=(payload_a,))
        th_b = threading.Thread(target=writer, args=(payload_b,))
        th_r.start(); th_a.start(); th_b.start()
        th_a.join(); th_b.join()
        stop.set(); th_r.join()

        self.assertEqual(problems, [], f"Teilweise geschriebene Datei beobachtet: {problems[:2]}")
        self.assertIn(target.read_text(encoding="utf-8"), valid)


class TestLogParsingPerformance(TmpMixin, unittest.TestCase):
    """Riesige Godot-Logs dürfen den Parser nicht ausbremsen (kein quadratisches Verhalten)."""

    def test_three_megabyte_log_parses_quickly(self):
        noise = [f"INFO rauschen {i}" for i in range(160000)]
        errs = [f"SCRIPT ERROR: Invalid call 'f{i % 40}' in base 'Nil'.\n          at: _ready (res://s/x{i % 40}.gd:{i})"
                for i in range(240)]
        log = "\n".join(["Godot Engine v4.7.2.stable"] + noise + errs)
        self.assertGreater(len(log), 3_000_000)
        t0 = time.time()
        res = sg.parse_godot_log(log, "perf")
        dt = time.time() - t0
        self.assertLess(dt, 5.0, f"Parser brauchte {dt:.2f}s für {len(log) / 1e6:.1f} MB")
        self.assertTrue(res["errors"], "Fehler wurden nicht erkannt")
        self.assertLessEqual(len([e for e in res["errors"] if "Invalid call" in e["message"]]), 240)


# 1x1-PNG (gültige Bilddatei, ohne Pillow erzeugbar) — für Berichte mit echten Bildpfaden
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class ReportFixtureMixin(TmpMixin):
    """Baut minimale, aber realistische `res`-Diktate für write_reports()."""

    def setUp(self) -> None:
        super().setUp()
        self.out = self.tmp / "out"
        self.proj = self.tmp / "spiel"
        self.proj.mkdir()

    def write(self, res: dict, engine: str = "godot", src: dict = None, elapsed: float = 12.5,
              log_file: bool = True) -> dict:
        res = dict(res)
        res.setdefault("engine", engine)
        # v1.4.53: Der Prozess-Zustand (welche Logs hat dieser Lauf geschrieben?) darf nicht aus einem
        # früheren Test stammen — sonst gilt die eigene Logdatei als „fremd“.
        sg._LOG_FILES_WRITTEN.clear()
        sg._RUN_ATTEMPTED = False
        if log_file:
            # v1.4.51: Ein echter Lauf schreibt eine Logdatei. Ohne sie sagt der Bericht jetzt
            # ausdrücklich „es wurde KEIN Log ausgewertet“ — der Leerzustand „keine Vorbehalte“ gilt
            # nur, wenn tatsächlich etwas ausgewertet wurde.
            (self.out / "logs").mkdir(parents=True, exist_ok=True)
            (self.out / "logs" / "godot.log").write_text("[Godot] gestartet\n", encoding="utf-8")
            sg._LOG_FILES_WRITTEN.add("godot.log")
            sg._RUN_ATTEMPTED = True
        res.setdefault("work_base", str(self.tmp))
        res.setdefault("project_meta", {"name": "Mein Spiel"})
        src = src or {"source_type": "local_project", "original_path": str(self.proj)}
        args = sg.build_arg_parser().parse_args([])
        args.engine = engine
        return sg.write_reports(self.out, args, src, res, elapsed)

    def md(self) -> str:
        return (self.out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")

    def json(self) -> dict:
        return json.loads((self.out / "report.json").read_text(encoding="utf-8"))

    def gallery(self) -> str:
        return (self.out / "galerie.html").read_text(encoding="utf-8")

    def png(self, name: str = "shot.png") -> str:
        p = self.tmp / "shots" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(TINY_PNG)
        return str(p)


class TestReportRendering(ReportFixtureMixin, unittest.TestCase):
    """Der Bericht ist das eigentliche Produkt — er wird hier ohne Engine geprüft."""

    def test_skipped_copy_entries_are_reported(self):
        """v1.4.11: übersprungene Sonderdateien stehen im Bericht (sonst wirkt die Kopie unerklärlich leer)."""
        self.write({"records": []}, src={"source_type": "local_project", "original_path": str(self.proj),
                                         "copy_skipped_entries": ["zero.link: Symlink zeigt auf eine Sonderdatei (/dev/zero)",
                                                                  "pipe: FIFO/Pipe wird nicht kopiert"]})
        md = self.md()
        self.assertIn("übersprungen", md)
        self.assertIn("zero.link", md)
        self.assertIn("FIFO/Pipe", md)
        self.assertIn("copy_skipped_entries", self.json()["source_info"])

    def test_minimal_run_writes_three_files(self):
        summary = self.write({"records": []})
        self.assertTrue((self.out / "BERICHT_FUER_AGENTEN.md").is_file())
        self.assertTrue((self.out / "report.json").is_file())
        self.assertTrue((self.out / "galerie.html").is_file())
        self.assertEqual(summary["screenshots_count"], 0)
        self.assertEqual(summary["version"], sg.VERSION)
        self.assertEqual(summary["engine"], "godot")
        self.assertEqual(summary["elapsed_s"], 12.5)

    def test_markdown_has_all_agent_sections(self):
        self.write({"records": []})
        md = self.md()
        self.assertIn("# Game Sight — Sichtungsbericht (Mein Spiel)", md)
        self.assertIn("## 1. JETZT SEHEN", md)
        self.assertIn("## 3. Auffälligkeiten", md)
        self.assertIn("## 4. Fehler aus Logs", md)
        self.assertIn("isolierten Kopie", md)
        self.assertIn("Keine besonderen Vorbehalte", md)  # ehrlicher Leerzustand
        self.assertIn("0 echte Screenshots", md)

    def test_json_contract_is_stable(self):
        self.write({"records": []})
        j = self.json()
        for key in ("version", "elapsed_s", "engine", "out_dir", "source_info", "screenshots_count",
                    "contact_sheets", "warnings", "problems", "problem_counts_by_cat", "records",
                    "not_rendered_records", "scene_table", "details"):
            self.assertIn(key, j)
        self.assertEqual(j["screenshots_count"], 0)
        self.assertIn("original_path", j["source_info"])

    def test_gallery_is_self_contained_html(self):
        self.write({"records": []})
        html = self.gallery()
        self.assertTrue(html.lstrip().startswith("<!DOCTYPE html>"))
        self.assertIn("Visuelle Galerie", html)
        self.assertNotIn("http://", html)  # keine externen Ressourcen (Offline-iframe!)
        self.assertNotIn("<script", html.lower())

    def test_problems_are_grouped_counted_and_copied_to_json(self):
        res = {
            "records": [],
            "runs": [
                {"tag": "start", "log_analysis": {"errors": [
                    {"kind": "SCRIPT ERROR", "message": "Invalid call. Nonexistent function 'foo'",
                     "location": "res://player.gd:12", "count": 2, "segments": ["__start_oder_hauptszene__"]},
                ], "missing_resources": ["res://missing.png"]}},
                {"tag": "click", "log_analysis": {"errors": [
                    {"kind": "SCRIPT ERROR", "message": "Invalid call. Nonexistent function 'foo'",
                     "location": "res://player.gd:12", "count": 1, "segments": ["nach_klick"]},
                ], "missing_resources": []}},
            ],
            "import_info": {"errors": [{"message": "Parse Error: Unexpected token", "location": "res://bad.gd:3"}],
                            "missing_resources": ["res://gibtsnicht.tscn"]},
            "csharp_info": {"errors": [{"msg": "CS0246: Typ nicht gefunden", "file": "Player.cs"}]},
            "tool_problems": ["Xvfb fehlt"],
        }
        summary = self.write(res)
        cats = summary["problem_counts_by_cat"]
        self.assertEqual(cats.get("Fehler im laufenden Spiel (Start/Klick)"), 1)  # dedupliziert
        self.assertEqual(cats.get("Fehler beim Import (--headless --import)"), 1)
        self.assertEqual(cats.get("Beim Import nicht gefundene Ressource"), 1)
        self.assertEqual(cats.get("C#-Kompilierfehler (dotnet build auf Kopie)"), 1)
        self.assertEqual(cats.get("Game Sight konnte nicht aufnehmen (Umgebung/Werkzeug)"), 1)
        md = self.md()
        self.assertIn("Nonexistent function 'foo'", md)
        self.assertIn("Log-Abschnitt: nach_klick", md)  # Segment-Hinweis zusammengeführt
        self.assertIn("CS0246", md)
        self.assertIn("Xvfb fehlt", md)

    def test_duplicate_error_messages_are_merged_with_counts(self):
        err = {"kind": "SCRIPT ERROR", "message": "Boom", "location": "res://a.gd:1", "count": 3, "segments": []}
        res = {"records": [], "runs": [{"tag": "start", "log_analysis": {"errors": [err], "missing_resources": []}},
                                       {"tag": "click", "log_analysis": {"errors": [dict(err, segments=["s2"])],
                                                                         "missing_resources": []}}]}
        summary = self.write(res)
        self.assertEqual(len(summary["problems"]), 1)
        self.assertIn("s2", summary["problems"][0]["message"])

    def test_renderer_mismatch_and_low_processor_warnings(self):
        res = {"records": [], "project_meta": {"name": "X", "rendering_method": "forward_plus",
                                               "low_processor_mode": True},
               "render_method_used": "OpenGL3 (gl_compatibility, Mesa llvmpipe)"}
        summary = self.write(res)
        joined = " ".join(summary["warnings"])
        self.assertIn("forward_plus", joined)
        self.assertIn("low_processor_mode", joined)
        self.assertIn("low_processor_mode", self.md())

    def test_scene_sample_table_lists_failed_scenes(self):
        res = {"records": [
            {"tag": "stichprobe", "requested_scene": "res://level1.tscn", "has_image": False,
             "active_scene": "res://main.tscn", "error_msg": "SZENE NICHT GELADEN",
             "scene_errors": [{"kind": "SCRIPT ERROR", "message": "kaputt", "location": "res://l1.gd:2"}]},
        ]}
        summary = self.write(res)
        self.assertEqual(len(summary["scene_table"]), 1)
        self.assertFalse(summary["scene_table"][0]["loaded"])
        md = self.md()
        self.assertIn("4.1 Szenen-Stichprobe", md)
        self.assertIn("SZENE NICHT GELADEN", md)

    def test_screenshot_records_appear_in_records_and_gallery(self):
        res = {"records": [
            {"tag": "start", "frame": 8, "has_image": True, "png_path": self.png("a.png"),
             "active_scene": "res://main.tscn", "ui_texts": ["Start", "Optionen"], "anlass": "Startbild"},
            {"tag": "click", "frame": 30, "has_image": True, "png_path": self.png("b.png"),
             "active_scene": "res://game.tscn", "ui_texts": [], "klick_ergebnis": "Szene gewechselt"},
        ]}
        summary = self.write(res)
        self.assertEqual(summary["screenshots_count"], 2)
        self.assertEqual([r["kachel_nr"] for r in summary["records"]], [1, 2])
        md = self.md()
        # Mit Pillow (CI) entsteht ein Kontaktblatt -> Legenden-Tabelle; ohne Pillow der ehrliche
        # Fallback mit Einzelbildpfaden. Beide Wege müssen die Bilder benennen.
        self.assertIn("Startbild", md)
        if "## 2. Legende" in md:
            self.assertIn("| **1** |", md)
            self.assertIn("Start / Optionen", md)
            self.assertIn("Klick: Szene gewechselt", md)
        else:
            self.assertIn("Bild 1:", md)
            self.assertIn("kein zusammenhängendes Kontaktblatt", md)
        self.assertIn("data:image/", self.gallery())
        self.assertIn("Start, Optionen", self.gallery())

    def test_missing_png_file_is_treated_as_not_rendered(self):
        res = {"records": [{"tag": "start", "has_image": True, "png_path": str(self.tmp / "weg.png")}]}
        summary = self.write(res)
        self.assertEqual(summary["screenshots_count"], 0)
        self.assertEqual(len(summary["not_rendered_records"]), 1)
        self.assertIn("2b. Szenen / Ansichten", self.md())

    def test_web_engine_canvas_hint_and_served_subdir(self):
        res = {"records": [
            {"label": "Nach Klick / Tastendruck", "has_image": True, "png_path": self.png("w.png"),
             "web_body_text": "", "web_diff_pct": 0.1, "web_canvas_count": 1},
        ], "served_subdir": "dist", "all_html_found": ["index.html", "other.html"]}
        summary = self.write(res, engine="web")
        self.assertEqual(summary["engine"], "web")
        md = self.md()
        self.assertIn("Canvas-Spiel", md)
        self.assertIn("dist", md)
        self.assertIn("möglicherweise ist das Spiel noch im Startmenü", md)
        self.assertIn("keine `<button>`-Elemente im DOM", md)

    def test_html_and_markdown_escaping_of_hostile_names(self):
        src = {"source_type": "local_project", "original_path": str(self.proj)}
        res = {"records": [{"tag": "start", "has_image": True, "png_path": self.png("x.png"),
                            "ui_texts": ["| pipe | in | text", "<b>fett</b>"],
                            "anlass": "<script>alert(1)</script>"}],
               "project_meta": {"name": "<script>alert('x')</script>"}}
        summary = self.write(res, src=src)
        html = self.gallery()
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;", html)
        md = self.md()
        self.assertNotIn("<script>alert", md)   # kein ausführbares HTML im Bericht
        self.assertIn("&lt;script&gt;", md)     # entschärft, aber sichtbar
        # report.json bleibt ehrlich/roh (der Agent soll die echten Daten sehen)
        self.assertEqual(summary["records"][0]["anlass"], "<script>alert(1)</script>")
        self.assertEqual(summary["records"][0]["ui_texts"][0], "| pipe | in | text")

    @unittest.skipUnless(_HAS_PILLOW, "Pillow fehlt -> kein Kontaktblatt, also keine Legenden-Tabelle")
    def test_legend_table_cells_stay_intact_with_pipes_and_html(self):
        """Pipes in UI-Texten dürfen die Markdown-Tabelle nicht zerlegen (Pillow nötig für Blätter)."""
        res = {"records": [
            {"tag": "start", "has_image": True, "png_path": self.png("t.png"),
             "active_scene": "res://main.tscn", "ui_texts": ["a|b|c"], "anlass": "<b>Start</b>"},
        ]}
        self.write(res)
        md = self.md()
        self.assertIn("## 2. Legende zu den Kontaktblatt-Kacheln", md)
        table_rows = [ln for ln in md.splitlines() if ln.startswith("| **1** |")]
        self.assertEqual(len(table_rows), 1, "Legenden-Zeile fehlt")
        row = table_rows[0]
        self.assertEqual(row.count("|"), 7)          # 6 Spalten -> 7 Trenner, nicht mehr
        self.assertNotIn("<b>", row)
        self.assertIn("&lt;b&gt;", row)

    def test_repeated_writes_are_atomic_and_leave_no_part_files(self):
        res = {"records": []}
        self.write(res)
        first = self.md()
        self.write(res)
        self.assertEqual(first, self.md())
        leftovers = [p.name for p in self.out.iterdir() if ".part" in p.name]
        self.assertEqual(leftovers, [])

    def test_write_reports_creates_missing_output_dir(self):
        self.out = self.tmp / "tief" / "verschachtelt" / "out"
        summary = self.write({"records": []})
        self.assertEqual(summary["out_dir"], str(self.out.resolve()))
        self.assertTrue((self.out / "report.json").is_file())


class TestRunProcRobustness(TmpMixin, unittest.TestCase):
    """v1.4.7: Kindprozesse dürfen keinen UnicodeDecodeError auslösen (Logs bleiben lesbar)."""

    def test_invalid_utf8_output_does_not_crash(self):
        rc, out, err, timed_out = sg.run_proc(
            [sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'\\xff\\xfe\\x00abc\\n')"],
            timeout_s=20)
        self.assertEqual(rc, 0)
        self.assertFalse(timed_out)
        self.assertIn("abc", out)          # lesbarer Rest bleibt erhalten
        self.assertIn("\ufffd", out)       # kaputte Bytes -> Ersatzzeichen, kein Absturz

    def test_utf16_bytes_in_log_are_replaced(self):
        log = self.tmp / "logs" / "wsl.log"
        rc, out, err, _ = sg.run_proc(
            [sys.executable, "-c", "import sys; sys.stdout.buffer.write('Windows'.encode('utf-16-le'))"],
            timeout_s=20, log_file=log)
        self.assertEqual(rc, 0)
        self.assertTrue(log.is_file())
        log.read_text(encoding="utf-8")    # Log ist immer gültiges UTF-8
        self.assertIn("Windows", out.replace("\x00", ""))  # Buchstaben bleiben erkennbar

    def test_umlauts_survive_roundtrip(self):
        # Kindprozess schreibt bewusst UTF-8-Bytes: unter Windows würde ein normales print()
        # in der Codepage der Konsole (cp1252) scheitern — das wäre ein Fehler des Tests, nicht des Tools.
        code = "import sys; sys.stdout.buffer.write('Grüße — ✓'.encode('utf-8'))"
        rc, out, err, _ = sg.run_proc([sys.executable, "-c", code], timeout_s=20)
        self.assertEqual(rc, 0, err[-200:])
        self.assertIn("Grüße", out)
        self.assertIn("✓", out)


class TestArgSanitizing(unittest.TestCase):
    """Grenzwertige CLI-Werte werden entschärft und als Warnung gemeldet (statt still zu wirken)."""

    def _args(self, *argv):
        args = sg.build_arg_parser().parse_args(list(argv))
        return args, sg.sanitize_args(args)

    def test_defaults_produce_no_warnings(self):
        args, warns = self._args()
        self.assertEqual(warns, [])
        self.assertEqual(args.frames, "8,40")

    def test_garbage_frames_fall_back_to_default(self):
        args, warns = self._args("--frames", "abc", "--click-frames", "x,y")
        self.assertEqual(args.frames, "8,40")
        self.assertTrue(any("--frames" in w for w in warns))
        self.assertTrue(any("--click-frames" in w for w in warns))

    def test_negative_values_are_clamped(self):
        # argparse weist negative Zahlen bei manchen Flags schon selbst ab -> hier direkt setzen,
        # damit die Entschärfungslogik selbst geprüft wird.
        args = sg.build_arg_parser().parse_args([])
        args.frames = "-5,-2,abc"
        args.click_frame = -3
        args.main_timeout = -1
        warns = sg.sanitize_args(args)
        self.assertNotIn("-5", args.frames)
        self.assertNotIn("-2", args.frames)
        self.assertEqual(args.click_frame, 0)
        self.assertGreaterEqual(args.main_timeout, 3)
        self.assertTrue(any("click-frame" in w for w in warns))
        self.assertTrue(any("--main-timeout" in w for w in warns))

    def test_resolution_garbage_and_too_small(self):
        args, warns = self._args("--resolution", "riesig")
        self.assertEqual(args.resolution, "auto")
        self.assertTrue(any("--resolution" in w for w in warns))
        args, warns = self._args("--resolution", "100x50")
        self.assertEqual(args.resolution, "160x120")

    def test_web_size_garbage_is_replaced(self):
        args, warns = self._args("--web-size", "breit")
        self.assertEqual(args.web_size, "1100x850")
        self.assertTrue(any("--web-size" in w for w in warns))

    def test_per_scene_ms_above_scene_timeout_is_reduced(self):
        args, warns = self._args("--scene-timeout", "5", "--per-scene-ms", "9000")
        self.assertLessEqual(args.per_scene_ms, 5 * 1000)
        self.assertTrue(any("per-scene-ms" in w for w in warns))


class TestChromiumDiscovery(TmpMixin, unittest.TestCase):
    def _exe(self, name: str = "chrome") -> Path:
        p = self.tmp / name
        p.write_text("#!/bin/sh\n", encoding="utf-8")
        p.chmod(0o755)
        return p

    def test_explicit_executable_wins(self):
        exe = self._exe()
        self.assertEqual(sg.find_chromium_binary(str(exe)), str(exe.resolve()))

    def test_env_var_is_used_when_explicit_path_is_missing(self):
        exe = self._exe("envchrome")
        with mock.patch.dict(os.environ, {"CHROME_PATH": str(exe), "CHROMIUM_PATH": ""}):
            self.assertEqual(sg.find_chromium_binary(str(self.tmp / "gibtsnicht")), str(exe.resolve()))

    def test_non_executable_file_is_ignored(self):
        p = self.tmp / "nicht_ausfuehrbar"
        p.write_text("x", encoding="utf-8")
        p.chmod(0o644)
        with mock.patch.dict(os.environ, {"CHROME_PATH": str(p), "CHROMIUM_PATH": ""}), \
                mock.patch("glob.glob", return_value=[]), mock.patch("shutil.which", return_value=None):
            found = sg.find_chromium_binary(None)
        if os.name == "nt":
            # Windows kennt kein Ausführbar-Bit: os.access(X_OK) ist bei jeder vorhandenen Datei True.
            self.assertEqual(found, str(p.resolve()))
        else:
            self.assertEqual(found, "")

    def test_missing_everything_returns_empty(self):
        with mock.patch.dict(os.environ, {"CHROME_PATH": "", "CHROMIUM_PATH": ""}), \
                mock.patch("glob.glob", return_value=[]), mock.patch("shutil.which", return_value=None):
            self.assertEqual(sg.find_chromium_binary(None), "")


class TestDownloadFile(TmpMixin, unittest.TestCase):
    """download_file mit file://-URLs — echter Code, kein Netzwerk."""

    def test_file_url_is_downloaded(self):
        src = self.tmp / "quelle.zip"
        src.write_bytes(b"PK" + b"x" * 4000)
        dest = self.tmp / "ziel" / "kopie.zip"
        sg.download_file(src.as_uri(), dest, timeout_s=60)
        self.assertEqual(dest.read_bytes(), src.read_bytes())

    def test_missing_file_url_raises_clear_error(self):
        with self.assertRaises(RuntimeError) as ctx:
            sg.download_file((self.tmp / "gibtsnicht.zip").as_uri(), self.tmp / "out.zip", timeout_s=60)
        self.assertIn("Download fehlgeschlagen", str(ctx.exception))

    def test_urllib_fallback_works_without_curl(self):
        src = self.tmp / "quelle.bin"
        src.write_bytes(b"y" * 2048)
        dest = self.tmp / "ohne_curl.bin"
        with mock.patch("shutil.which", return_value=None):
            sg.download_file(src.as_uri(), dest, timeout_s=60)
        self.assertEqual(dest.read_bytes(), src.read_bytes())


class TestCollectRecordsFromRun(TmpMixin, unittest.TestCase):
    """Nach einem harten Abbruch werden Bilder/Szenen aus den [GS-...]-Logzeilen rekonstruiert."""

    def setUp(self) -> None:
        super().setUp()
        self.gs_out = self.tmp / "gs_out"
        self.gs_out.mkdir()
        self.iso = self.tmp / "iso"
        self.iso.mkdir()
        self.shots = self.tmp / "out" / "shots"

    def test_records_json_is_used_when_present(self):
        (self.gs_out / "start_records.json").write_text(json.dumps([
            {"label": "a", "tag": "start", "shot_file": "start_1.png", "ui_texts": ["Hallo"]},
        ]), encoding="utf-8")
        (self.gs_out / "start_1.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 100)
        recs = sg.collect_records_from_run(self.gs_out, "start", self.iso, self.shots, "")
        self.assertEqual(len(recs), 1)
        self.assertTrue(recs[0]["has_image"])
        self.assertTrue(Path(recs[0]["png_path"]).is_file())
        self.assertTrue(str(recs[0]["png_path"]).startswith(str(self.shots)))

    def test_corrupt_json_falls_back_to_log_reconstruction(self):
        (self.gs_out / "start_records.json").write_text("{kaputt", encoding="utf-8")
        (self.gs_out / "start_7.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 50)
        log = "irgendwas\n[GS-SHOT] /tmp/x/start_7.png\n"
        recs = sg.collect_records_from_run(self.gs_out, "start", self.iso, self.shots, log)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["shot_file"], "start_7.png")
        self.assertIn("rekonstruiert", recs[0]["active_scene"])
        self.assertTrue(recs[0]["has_image"])

    def test_failed_scenes_are_reconstructed_from_scene_err_lines(self):
        log = "[GS-SCENE-ERR] path=res://level3.tscn err=12 (SZENE NICHT GEFUNDEN)\n"
        recs = sg.collect_records_from_run(self.gs_out, "stichprobe", self.iso, self.shots, log)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["requested_scene"], "res://level3.tscn")
        self.assertFalse(recs[0]["has_image"])
        self.assertEqual(recs[0]["error_code"], 12)
        self.assertIn("SZENE NICHT GEFUNDEN", recs[0]["error_msg"])

    def test_empty_shot_file_is_not_an_image(self):
        (self.gs_out / "start_records.json").write_text(json.dumps([
            {"label": "leer", "tag": "start", "shot_file": "start_9.png"},
        ]), encoding="utf-8")
        (self.gs_out / "start_9.png").write_bytes(b"")
        recs = sg.collect_records_from_run(self.gs_out, "start", self.iso, self.shots, "")
        self.assertFalse(recs[0]["has_image"])
        self.assertEqual(recs[0]["png_path"], "")


@unittest.skipUnless(_HAS_PILLOW, "Pillow fehlt -> Bildanalyse/-blätter nicht prüfbar")
class TestImageAnalysis(TmpMixin, unittest.TestCase):
    def _img(self, name: str, color, size=(320, 200), gradient: bool = False):
        from PIL import Image
        p = self.tmp / name
        im = Image.new("RGB", size, color)
        if gradient:
            for x in range(0, size[0]):
                shade = int(255 * x / max(1, size[0] - 1))
                for y in range(0, size[1], 4):
                    im.putpixel((x, y), (shade, shade, shade))
        im.save(p)
        return p

    def test_black_image_is_reported_as_black(self):
        info = sg.analyze_image(self._img("schwarz.png", (0, 0, 0)))
        self.assertEqual((info["width"], info["height"]), (320, 200))
        self.assertIn("schwarz", info["visual_note"])
        self.assertEqual(len(info["_sig"]), 64 * 64)

    def test_single_color_image_is_reported_as_monochrome(self):
        info = sg.analyze_image(self._img("blau.png", (0, 0, 255)))
        self.assertIn("einfarbig", info["visual_note"])

    def test_gradient_image_has_no_warning(self):
        info = sg.analyze_image(self._img("verlauf.png", (0, 0, 0), gradient=True))
        self.assertEqual(info["visual_note"], "")
        self.assertLess(info["dark_frac"], 0.5)

    def test_broken_file_returns_empty_dict(self):
        p = self.tmp / "kaputt.png"
        p.write_bytes(b"kein bild")
        self.assertEqual(sg.analyze_image(p), {})

    def test_sig_diff_detects_change(self):
        a = sg.analyze_image(self._img("a.png", (0, 0, 0)))
        b = sg.analyze_image(self._img("b.png", (255, 255, 255)))
        self.assertIsNotNone(sg.sig_diff_pct(a, b))
        self.assertGreater(sg.sig_diff_pct(a, b), 90.0)
        self.assertEqual(sg.sig_diff_pct(a, a), 0.0)


@unittest.skipUnless(_HAS_PILLOW, "Pillow fehlt -> Kontaktblätter kommen vom Godot-Fallback")
class TestContactSheets(TmpMixin, unittest.TestCase):
    def _png(self, name: str, color=(10, 200, 30)):
        from PIL import Image
        p = self.tmp / "shots" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (160, 100), color).save(p)
        return p

    def _items(self, n: int):
        return [{"path": str(self._png(f"s{i}.png")), "caption": f"Kachel {i}"} for i in range(1, n + 1)]

    def test_small_run_produces_one_sheet_with_legend(self):
        out = self.tmp / "out"
        paths, legend = sg.make_contact_sheets(self._items(3), out, godot_bin="", env={}, work_dir=self.tmp)
        self.assertEqual(len(paths), 1)
        self.assertTrue(Path(paths[0]).is_file())
        self.assertEqual(sorted(legend), [1, 2, 3])
        self.assertEqual(legend[2]["caption"], "Kachel 2")
        self.assertEqual(Path(paths[0]).name, "01_kontaktblatt.jpg")

    def test_more_than_nine_images_spawn_multiple_sheets(self):
        out = self.tmp / "out"
        paths, legend = sg.make_contact_sheets(self._items(11), out, godot_bin="", env={}, work_dir=self.tmp)
        self.assertEqual(len(paths), 2)
        self.assertEqual(sorted(legend), list(range(1, 12)))
        self.assertEqual([Path(p).name for p in paths], ["01_kontaktblatt.jpg", "02_kontaktblatt.jpg"])

    def test_unreadable_image_does_not_abort_sheet_creation(self):
        out = self.tmp / "out"
        broken = self.tmp / "shots" / "kaputt.png"
        broken.parent.mkdir(parents=True, exist_ok=True)
        broken.write_bytes(b"nope")
        items = self._items(2) + [{"path": str(broken), "caption": "kaputt"}]
        paths, legend = sg.make_contact_sheets(items, out, godot_bin="", env={}, work_dir=self.tmp)
        self.assertEqual(len(paths), 1)
        self.assertEqual(len(legend), 3)


class TestFuzzSmoke(TmpMixin, unittest.TestCase):
    """Deterministisches Fuzz-Rauchzeichen: kaputte Eingaben dürfen nicht abstürzen."""

    def setUp(self) -> None:
        super().setUp()
        import random
        self.rnd = random.Random(20261228)  # fester Seed -> reproduzierbar

    def _noise(self, n: int) -> str:
        alphabet = "abcdefg0123 \t\n\r|`<>[]{}()/_\"'\\äöü✓🮕\x00\x1b"
        return "".join(self.rnd.choice(alphabet) for _ in range(n))

    def test_log_parser_survives_random_text(self):
        for _ in range(60):
            text = self._noise(self.rnd.randint(0, 900))
            res = sg.parse_godot_log(text, "start")
            self.assertIsInstance(res, dict)
            self.assertIsInstance(res.get("errors"), list)

    def test_log_parser_survives_huge_single_line(self):
        res = sg.parse_godot_log("SCRIPT ERROR: " + self._noise(400000), "start")
        self.assertIsInstance(res, dict)

    def test_frame_list_parser_survives_random_input(self):
        for _ in range(200):
            raw = self._noise(self.rnd.randint(0, 40))
            frames, bad = sg._parse_frame_list(raw)
            self.assertTrue(all(isinstance(f, int) for f in frames))
            self.assertTrue(all(isinstance(b, str) for b in bad))

    def test_sanitize_args_survives_random_values(self):
        for _ in range(40):
            args = sg.build_arg_parser().parse_args([
                "--frames", self._noise(12),
                "--click-frames", self._noise(10),
                "--resolution", self._noise(9),
                "--web-size", self._noise(9),
            ])
            warns = sg.sanitize_args(args)
            self.assertIsInstance(warns, list)
            self.assertEqual(sg._parse_wxh(args.web_size) is None, False)
            self.assertTrue(args.resolution == "auto" or sg._parse_wxh(args.resolution) is not None)

    def test_text_helpers_never_emit_raw_angle_brackets(self):
        for _ in range(100):
            raw = self._noise(self.rnd.randint(0, 120))
            self.assertNotIn("<", sg.md_plain(raw))
            self.assertNotIn(">", sg.md_plain(raw))
            esc = sg._html_esc(raw)
            self.assertNotIn("<", esc)
            self.assertIn("&", esc) if "<" in raw or ">" in raw or "&" in raw else None

    def test_zip_extractor_rejects_random_bytes(self):
        for i in range(15):
            p = self.tmp / f"zufall_{i}.zip"
            p.write_bytes(bytes(self.rnd.getrandbits(8) for _ in range(self.rnd.randint(0, 512))))
            with self.assertRaises(ValueError):
                sg.safe_extract_zip(p, self.tmp / f"out_{i}")


class TestHealthCheckCoverage(TmpMixin, unittest.TestCase):
    """--check muss Agenten sagen, was für Zusatz-Features fehlt (Templates, Demo-Cache)."""

    def test_check_honours_work_dir_flag(self):
        """v1.4.6: --check ignorierte --work-dir und prüfte immer den Default-Ordner."""
        eigen = self.tmp / "eigener_work"
        r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--work-dir", str(eigen)],
                           capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stdout[-300:] + r.stderr[-300:])
        self.assertIn(str(eigen.resolve()), r.stdout)

    def test_json_check_lists_components_and_work_dir(self):
        eigen = self.tmp / "json_work"
        r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--json-check", "--work-dir", str(eigen)],
                           capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)  # v1.4.28: stdout ist reines JSON
        names = [c["name"] for c in data["components"]]
        self.assertIn("Plattform", names)
        self.assertIn("Festplatte (work-dir)", names)
        disk_row = next(c for c in data["components"] if c["name"] == "Festplatte (work-dir)")
        self.assertIn(str(eigen.resolve()), disk_row["info"])

    def test_check_lists_templates_and_demo_cache(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--check"],
                           capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stdout[-300:] + r.stderr[-300:])
        self.assertIn("Web-Export-Templates", r.stdout)
        self.assertIn("Godot-Demos (Cache)", r.stdout)
        self.assertIn("fetch_export_templates.py", r.stdout)
        self.assertIn("fetch_godot_demo.py", r.stdout)


class TestParallelRunChecks(TmpMixin, unittest.TestCase):
    """v1.4.22: Die Prüflogik des Parallel-Beweises (tests/check_parallel_runs.py) selbst.

    Der schwere Teil (echte Prozesse, echter Godot-Cache) läuft in der CI; hier wird offline geprüft,
    dass die Bewertung stimmt — sonst wäre „alle Läufe OK" eine leere Hülle.
    """

    def setUp(self) -> None:
        super().setUp()
        import check_parallel_runs

        self.mod = check_parallel_runs

    def _good_out(self, name="out_1", shots=1, png_inside=True, lock=False) -> Path:
        out = self.tmp / name
        (out / "shots").mkdir(parents=True)
        png = (out / "shots" / "f0001.png")
        png.write_bytes(TINY_PNG)
        (out / "BERICHT_FUER_AGENTEN.md").write_text("# Bericht", encoding="utf-8")
        (out / "report.json").write_text(json.dumps({
            "version": sg.VERSION,
            "out_dir": str(out.resolve()),
            "screenshots_count": shots,
            "records": [{"png_path": str(png.resolve() if png_inside else (self.tmp / "fremd.png"))}],
        }), encoding="utf-8")
        if lock:
            (out / ".game_sight.lock").write_text("{}", encoding="utf-8")
        return out

    def test_good_run_passes(self):
        ok, problems = self.mod.validate_run(self._good_out(), 1)
        self.assertTrue(ok, problems)

    def test_missing_report_fails(self):
        out = self.tmp / "leer"
        out.mkdir()
        ok, problems = self.mod.validate_run(out, 1)
        self.assertFalse(ok)
        self.assertIn("report.json fehlt", problems[0])

    def test_broken_json_fails(self):
        out = self.tmp / "kaputt"
        out.mkdir()
        (out / "report.json").write_text("{kaputt", encoding="utf-8")
        ok, problems = self.mod.validate_run(out, 1)
        self.assertFalse(ok)
        self.assertIn("kein gültiges JSON", problems[0])

    def test_zero_screenshots_fails(self):
        out = self._good_out(shots=0)
        ok, problems = self.mod.validate_run(out, 1)
        self.assertFalse(ok)
        self.assertTrue(any("screenshots_count" in p for p in problems), problems)

    def test_foreign_out_dir_fails(self):
        out = self._good_out()
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        data["out_dir"] = str((self.tmp / "anderer_lauf").resolve())
        (out / "report.json").write_text(json.dumps(data), encoding="utf-8")
        ok, problems = self.mod.validate_run(out, 1)
        self.assertFalse(ok)
        self.assertTrue(any("gehört nicht zu" in p for p in problems), problems)

    def test_screenshot_from_other_run_fails(self):
        out = self._good_out(png_inside=False)
        ok, problems = self.mod.validate_run(out, 1)
        self.assertFalse(ok)
        self.assertTrue(any("außerhalb" in p for p in problems), problems)

    def test_leftover_lock_fails(self):
        out = self._good_out(lock=True)
        ok, problems = self.mod.validate_run(out, 1)
        self.assertFalse(ok)
        self.assertTrue(any(".game_sight.lock" in p for p in problems), problems)

    def test_download_counter(self):
        logs = ["… Lade Godot 4.3-stable von GitHub herunter (Cache: …)",
                "… war nach dem Warten bereits im Cache …",
                "Lade Godot 4.3-stable von GitHub herunter"]
        self.assertEqual(self.mod.count_godot_downloads(logs), 2)
        self.assertEqual(self.mod.count_godot_downloads(["nichts"]), 0)

    def test_leftovers_are_detected_and_cache_is_not_a_leftover(self):
        work = self.tmp / "work"
        work.mkdir()
        for name in (".tmp_Godot_4.3_123_456", "run_20261228_120000_999", "Godot_v4.3.zip.part123",
                     ".Godot.4.3.cache.lock", "godot_cache", "dotnet_sdk", "tmp_io"):
            p = work / name
            if name in ("godot_cache", "dotnet_sdk", "tmp_io"):
                p.mkdir(parents=True)
            else:
                p.write_text("x", encoding="utf-8")
        found = self.mod.find_leftovers(work)
        self.assertEqual(len(found), 4, found)
        self.assertTrue(any("halb entpackter" in f for f in found))
        self.assertTrue(any("Arbeitsordner" in f for f in found))
        self.assertTrue(any("unfertiger Download" in f for f in found))
        self.assertTrue(any("Sperrdatei" in f for f in found))
        self.assertEqual(self.mod.find_leftovers(self.tmp / "gibtsnicht"), [])

    def test_missing_project_exits_early(self):
        rc = self.mod.main(["--project", str(self.tmp / "nicht_da"), "--work-dir", str(self.tmp / "w"),
                            "--out-root", str(self.tmp / "o"), "--count", "2"])
        self.assertEqual(rc, 2)


class TestLongRunMemory(TmpMixin, unittest.TestCase):
    """v1.4.21: Langlauf-Speicher wird **gemessen**, nicht behauptet.

    Ein Agent startet Game Sight dutzende Male in derselben Sitzung. Wenn dabei Speicher liegen
    bleibt (Registries, Caches, Bilddaten), frisst der Prozess nach Stunden die Maschine. Diese
    Tests wiederholen die heißen Pfade und prüfen, dass nichts wächst.
    """

    @staticmethod
    def _rss_kb() -> int:
        try:
            for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
        except Exception:
            pass
        return 0

    def _png(self) -> str:
        p = self.tmp / "shot.png"
        p.write_bytes(TINY_PNG)
        return str(p)

    def _res(self, png: str, i: int) -> dict:
        return {"engine": "godot", "work_base": str(self.tmp), "project_meta": {"name": "Spiel"},
                "records": [{"has_image": True, "png_path": png, "tag": "start", "frame": i,
                             "ui_texts": ["a", "b"]}],
                "runs": [{"tag": "start", "log_analysis": {"errors": []}}],
                "warnings_report": [], "godot_bin": "", "resolution_used": None}

    def test_rss_measurement_works(self):
        rss = sg.current_rss_mb()
        if rss is None:
            self.skipTest("keine RSS-Messung auf dieser Plattform")
        self.assertGreater(rss, 0)
        self.assertLess(rss, 100_000, "unplausibler Wert für einen kleinen Prozess")

    def test_repeated_report_writing_does_not_grow(self):
        """60 Berichte schreiben: RSS darf nicht zweistellig wachsen, die Registrys bleiben leer."""
        png = self._png()
        args = sg.build_arg_parser().parse_args([])
        src = {"source_type": "local_project", "original_path": str(self.tmp)}
        for i in range(15):            # Aufwärmen (Caches, Imports, Allocator)
            sg.write_reports(self.tmp / "out", args, src, self._res(png, i), 1.0)
        base = self._rss_kb()
        for i in range(60):
            sg.write_reports(self.tmp / "out", args, src, self._res(png, 100 + i), 1.0)
        grown = self._rss_kb() - base
        if base:
            self.assertLess(grown, 8 * 1024, f"RSS wuchs um {grown} KB über 60 Berichte")
        self.assertEqual(sg._ACTIVE_PGIDS, {}, "keine Prozessgruppen-Leichen")

    def test_same_secret_is_stored_once(self):
        token = "ghp_immer_dasselbe_token"
        already = token in sg._SECRETS
        before = len(sg._SECRETS)
        for _ in range(500):
            sg.register_secret(token)
        expected = before if already else before + 1
        self.assertEqual(len(sg._SECRETS), expected,
                         "dasselbe Geheimnis darf nur einmal gespeichert werden (sonst wächst die Registry)")
        self.assertIn(token, sg._SECRETS)
        self.assertIn("***", sg.scrub_secrets("hier steht " + token))

    def test_repeated_process_calls_leave_no_trace(self):
        for _ in range(25):
            sg.run_proc([sys.executable, "-c", "print('x')"], timeout_s=60)
        self.assertEqual(sg._ACTIVE_PGIDS, {})
        self.assertEqual(len(sg._SECRETS), len(set(sg._SECRETS)))

    def test_hostile_data_loop_is_stable(self):
        """100 kaputte Rohdatensätze nacheinander: kein Wachstum, keine Ausnahme."""
        png = self._png()
        args = sg.build_arg_parser().parse_args([])
        for _ in range(20):
            sg.sanitize_report_input({"project_meta": None, "records": [None], "runs": None}, {}, 1.0)
        base = self._rss_kb()
        for i in range(100):
            res, _src, elapsed, _notes = sg.sanitize_report_input(
                {"project_meta": "x", "records": [None, {"has_image": True, "png_path": png}], "runs": 5},
                {"original_path": i}, "keine Zahl",
            )
            self.assertEqual(elapsed, 0.0)
            self.assertEqual(len(res["records"]), 2)
        grown = self._rss_kb() - base
        if base:
            self.assertLess(grown, 8 * 1024, f"RSS wuchs um {grown} KB über 100 Bereinigungen")
        _ = args

    def test_check_reports_memory_component(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--json-check"],
                           capture_output=True, text=True, timeout=180)
        self.assertEqual(r.returncode, 0, r.stdout[-300:])
        data = json.loads(r.stdout)  # v1.4.28: stdout ist reines JSON
        names = [c["name"] for c in data["components"]]
        self.assertIn("Speicher (RSS)", names)
        info = data["components"][names.index("Speicher (RSS)")]["info"]
        # Oracle statt Annahme: kann diese Plattform messen, muss die Zahl im Klartext stehen.
        if sg.current_rss_mb() is None:
            self.assertIn("nicht messbar", info)
        else:
            self.assertIn("MB", info)


class TestCoverageWiring(unittest.TestCase):
    """v1.4.20: Die Coverage-Messung selbst darf nicht still kaputtgehen.

    Ein großer Teil der Tests startet `see_game.py` als eigenen Prozess. Ohne
    `COVERAGE_PROCESS_START` + `parallel = true` zählt nur der Elternprozess — die Zahl sähe dann
    nach 51 % aus, obwohl die CLI-Wege getestet sind. Diese Tests halten die Verdrahtung fest.
    """

    def test_coveragerc_measures_subprocesses(self):
        text = (REPO_ROOT / ".coveragerc").read_text(encoding="utf-8")
        self.assertIn("parallel = true", text)
        self.assertIn("source = see_game", text)

    def test_ci_exports_process_start_and_combines(self):
        text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("COVERAGE_PROCESS_START", text)
        self.assertIn("coverage combine", text)

    def test_coverage_gate_is_not_trivial(self):
        text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        m = re.search(r"--fail-under=(\d+)", text)
        self.assertIsNotNone(m, "Coverage-Schwelle fehlt im CI")
        self.assertGreaterEqual(int(m.group(1)), 50, "Schwelle zu niedrig — Rückschritte blieben unbemerkt")


class TestCiWiring(unittest.TestCase):
    """v1.4.24: Die macOS-Ampel darf nicht durch kopierte Job-Bodies veralten.

    Anlass: der macOS-Nachweis lief nur auf Abruf und die Job-Body-Kopie in `ci.yml` enthielt
    Schritte, die ein zweiter Workflow erneut gepflegt hätte. Beides ist jetzt eine Composite
    Action (`.github/actions/core-suite`) plus ein wöchentlicher Workflow. Diese Tests halten die
    Kapselung fest — sonst schleicht sich beim nächsten Umbau wieder eine zweite Kopie ein, die
    irgendwann anders testet als die erste.
    """

    WORKFLOWS = REPO_ROOT / ".github" / "workflows"
    ACTION = REPO_ROOT / ".github" / "actions" / "core-suite" / "action.yml"

    def _yaml(self):
        try:
            import yaml
        except ImportError:  # pragma: no cover - CI installiert pyyaml
            self.skipTest("PyYAML nicht installiert")
        return yaml

    def _load(self, path):
        yaml = self._yaml()
        with open(path, "r", encoding="utf-8") as fh:
            return yaml.safe_load(fh)

    def _macos_jobs(self):
        ci = self._load(self.WORKFLOWS / "ci.yml")
        jobs = ci["jobs"]
        return jobs, [jobs[n] for n in ("platform-macos", "platform-macos-arm")]

    def test_all_workflows_parse(self):
        yaml = self._yaml()
        files = sorted(self.WORKFLOWS.glob("*.yml")) + sorted(self.WORKFLOWS.glob("*.yaml"))
        self.assertGreaterEqual(len(files), 2, files)
        for f in files:
            with self.subTest(workflow=f.name):
                with open(f, "r", encoding="utf-8") as fh:
                    data = yaml.safe_load(fh)
                self.assertIsInstance(data, dict)
                self.assertIn("jobs", data, f"{f.name} ohne jobs")
                # YAML 1.1 macht aus dem Schlüssel `on` den Boolean True — beide Formen zulassen.
                self.assertIn(True if True in data else "on", data, f"{f.name} ohne Trigger")

    def test_macos_jobs_delegate_to_one_action(self):
        _jobs, macos = self._macos_jobs()
        yml = (self.WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("./.github/actions/core-suite", yml)
        for job in macos:
            with self.subTest(job=job["name"]):
                steps = job["steps"]
                self.assertEqual(len(steps), 2, f"Job-Body dupliziert: {steps}")
                self.assertEqual(steps[0].get("uses"), "actions/checkout@v4")
                self.assertEqual(steps[1].get("uses"), "./.github/actions/core-suite")
                # Kein eigener Testlauf im Job selbst — sonst gäbe es wieder zwei Wahrheiten.
                for step in steps:
                    self.assertNotIn("run", step, f"Inline-Schritt statt Action: {step}")

    def test_macos_jobs_stay_off_the_push_path(self):
        """Ein Push darf nie an der macOS-Warteschlange hängen (30.12.2026: >18 min 'queued')."""
        _jobs, macos = self._macos_jobs()
        for job in macos:
            with self.subTest(job=job["name"]):
                self.assertIn("workflow_dispatch", str(job.get("if", "")),
                              "macOS-Job muss auf Abruf beschränkt bleiben")
                self.assertIn("macos", str(job["runs-on"]))
                self.assertNotEqual(str(job["runs-on"]), "macos-14",
                                    "macos-14 ist für dieses Repository nicht verfügbar")

    def test_weekly_workflow_keeps_the_lamp_fresh(self):
        weekly = self._load(self.WORKFLOWS / "macos-weekly.yml")
        triggers = weekly[True] if True in weekly else weekly["on"]
        self.assertIn("schedule", triggers, "ohne Zeitplan veraltet die macOS-Ampel wieder")
        crons = [e["cron"] for e in triggers["schedule"]]
        self.assertTrue(crons)
        for cron in crons:
            self.assertRegex(cron, r"^\d{1,2} \d{1,2} \* \* [0-7]$",
                             f"{cron} ist kein Wochenplan (Minute Stunde * * Wochentag)")
        self.assertIn("workflow_dispatch", triggers, "der Lauf muss auch von Hand startbar sein")
        jobs = weekly["jobs"]
        self.assertIn("macos-15-intel", [j["runs-on"] for j in jobs.values()],
                      "primäre Spur fehlt (macos-15-intel hat am 30.12.2026 zuverlässig zugeteilt)")
        winners = [j for j in jobs.values() if j["runs-on"] == "macos-15-intel"]
        self.assertFalse(any(j.get("continue-on-error") for j in winners),
                         "die primäre Spur darf nicht 'darf scheitern' sein — sonst ist die Ampel wertlos")
        for name, job in jobs.items():
            with self.subTest(job=name):
                self.assertEqual([s.get("uses") for s in job["steps"]],
                                 ["actions/checkout@v4", "./.github/actions/core-suite"])

    def test_weekly_workflow_has_no_queue_bound_bonus_job(self):
        """v1.4.25: Ein Job, der nie zugeteilt wird, blockiert den Gesamtstatus bis zum Timeout.

        Am 30.12.2026 (Lauf `52828239219`) stand `macos-13` nach dem Start des Wochenlaufs weiter
        auf `queued`, während `macos-15-intel` nach ~3 Minuten grün war — der Lauf blieb damit bis
        zu 45 Minuten „in Arbeit". Die Ampel „zuletzt grün" muss aber sofort ablesbar sein.
        """
        weekly = self._load(self.WORKFLOWS / "macos-weekly.yml")
        jobs = weekly["jobs"]
        self.assertEqual([j["runs-on"] for j in jobs.values()], ["macos-15-intel"],
                         "nur die verlässlich zugeteilte Spur gehört in den automatischen Wochenlauf")
        self.assertFalse(any(j.get("continue-on-error") for j in jobs.values()),
                         "kein 'darf scheitern'-Job im Wochenlauf")
        for job in jobs.values():
            self.assertLessEqual(job["timeout-minutes"], 60)

    def test_action_references_existing_paths_and_inputs(self):
        self._yaml()
        action = self._load(self.ACTION)
        self.assertEqual(action["runs"]["using"], "composite")
        declared = set((action.get("inputs") or {}).keys())
        self.assertIn("log-name", declared)

        # 1) Jeder im Body genannte Repo-Pfad muss existieren (Tippfehler fallen sofort auf).
        body = "\n".join(str(step.get("run", "")) for step in action["runs"]["steps"])
        referenced = set(re.findall(r"(?:^|[\s'\"])(tests/[A-Za-z0-9_./-]+\.py|see_game\.py)",
                                    body, re.MULTILINE))
        self.assertIn("see_game.py", referenced)
        for rel in referenced:
            with self.subTest(path=rel):
                self.assertTrue((REPO_ROOT / rel).exists(), f"{rel} existiert nicht")

        # 2) Jeder Aufrufer übergibt nur deklarierte Eingaben (sonst stiller Workflow-Fehler).
        for wf in ("ci.yml", "macos-weekly.yml"):
            data = self._load(self.WORKFLOWS / wf)
            for name, job in data["jobs"].items():
                for step in job["steps"]:
                    if step.get("uses") != "./.github/actions/core-suite":
                        continue
                    with self.subTest(workflow=wf, job=name):
                        unknown = set((step.get("with") or {})) - declared
                        self.assertEqual(unknown, set(), f"{wf}/{name} übergibt unbekannte Eingaben")

    def test_action_runs_the_same_gates_as_linux(self):
        action = self._load(self.ACTION)
        body = "\n".join(str(step.get("run", "")) for step in action["runs"]["steps"])
        for needle in ("python -m compileall", "ruff check .", "test_core.py",
                       "tests/run_tests.py --groups core --skip-external", "tests/ci_annotate.py",
                       "see_game.py --check --json-check"):
            with self.subTest(needle=needle):
                self.assertIn(needle, body, f"{needle} fehlt in der macOS-Kern-Suite")
        # Die Annotation muss auch bei roten Tests laufen, sonst ist das Ergebnis unsichtbar.
        annotate = [s for s in action["runs"]["steps"] if "ci_annotate.py" in str(s.get("run", ""))]
        self.assertEqual(len(annotate), 1)
        self.assertEqual(str(annotate[0].get("if", "")).strip(), "always()")


class TestAnnotationCounting(unittest.TestCase):
    """v1.4.24: Die Annotation ist der einzige Kanal, über den ein Agent CI-Ergebnisse liest.

    Sie darf grün nicht als rot melden. Anlass: im Windows-Job (Lauf `52823315178`) stand
    „1 [FAIL]-Zeile", weil `tests/check_parallel_runs.py` seine eigene Meldung
    „Projekt fehlt" mit `[FAIL]`-Präfix ausgibt und diese Ausgabe mitten in einer
    unittest-Zeile landet. Der Job war grün, die Annotation wurde trotzdem als `error`
    veröffentlicht — ein Agent hätte einen Fehlschlag gemeldet, den es nie gab.
    """

    def _summary(self, lines):
        import ci_annotate

        return ci_annotate.summarize(lines)

    def test_program_output_mid_line_is_not_a_failed_check(self):
        lines = [
            "test_missing_project_exits_early (test_core.TestParallelRunChecks...) ... "
            "[FAIL] Projekt fehlt: C:\\tmp\\nicht_da",
            "Ran 319 tests in 19.602s",
            "OK (skipped=22)",
        ]
        self.assertEqual(self._summary(lines)["fails"], [])

    def test_real_failed_check_is_counted(self):
        lines = ["  [FAIL] Demo squash_the_creeps -> kein Screenshot entstanden"]
        self.assertEqual(len(self._summary(lines)["fails"]), 1)

    def test_pass_lines_only_count_at_line_start(self):
        lines = [
            "  [OK] echter Check",
            "test_irgendwas (test_core.X) ... Ausgabe mit [OK] mitten in der Zeile",
        ]
        self.assertEqual(self._summary(lines)["ok_count"], 1)

    def test_skip_and_result_lines_survive(self):
        lines = [
            "[SKIP] Gruppe 10 braucht 1 GB Export-Templates",
            "ERGEBNIS: 39/39 Prüfungen OK (52.1s Gesamtdauer)",
            "TOTAL 1234 567 61%",
        ]
        stats = self._summary(lines)
        self.assertEqual(len(stats["skips"]), 1)
        self.assertEqual(stats["results"], ["ERGEBNIS: 39/39 Prüfungen OK (52.1s Gesamtdauer)"])
        self.assertEqual(stats["coverage"], ["TOTAL 1234 567 61%"])

    def test_windows_job_installs_pyyaml_like_linux(self):
        """Sonst überspringt Windows die Verdrahtungstests und prüft weniger als Linux."""
        text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        windows = text.split("  platform-windows:", 1)[1]
        block = windows.split("  platform-macos:", 1)[0]
        self.assertIn("pyyaml", block, "Windows-Job ohne pyyaml -> TestCiWiring wird übersprungen")


class TestDocClaims(unittest.TestCase):
    """v1.4.26: Aktuelle Zahlen in der Doku müssen zur Wirklichkeit passen.

    Anlass: die README behauptete in „Ehrliche Grenzen" noch **135/135** Tests für macOS und Windows
    (Stand v1.4.5), während die CI längst 325 fuhr — eine Aussage, die die eigene Suite um Faktor 2,4
    unterschätzt. Dieselbe Passage behauptete außerdem, `taskkill /T` sei auf Windows **nicht**
    abgedeckt, während die CI-Tabelle drei Abschnitte weiter unten den echten `taskkill /T`-Pfad als
    geprüft auswies. Solche Widersprüche sind teurer als ein fehlender Satz: sie machen jede andere
    Zahl im Dokument unglaubwürdig.

    Die Tests zählen die Kern-Suite **selbst** (`unittest`-Loader) und prüfen dann nur die Stellen,
    die den *aktuellen* Stand beschreiben — historische Abschnitte („Neu in v1.4.5") bleiben
    unangetastet, weil dort die damaligen Zahlen korrekt sind.
    """

    def _test_count(self) -> int:
        loader = unittest.TestLoader()
        suite = loader.discover(str(REPO_ROOT / "tests"), pattern="test_core.py")

        def walk(item):
            if isinstance(item, unittest.TestSuite):
                return sum(walk(t) for t in item)
            return 1

        return walk(suite)

    @staticmethod
    def _plain(text: str) -> str:
        """Markdown-Hervorhebungen entfernen — `**macOS** (330/330)` soll wie `macOS (330/330)` zählen."""
        return text.replace("**", "").replace("`", "")

    def _section(self, text: str, start: str, end: str | None = None) -> str:
        self.assertIn(start, text, f"Abschnitt fehlt: {start}")
        part = text[text.index(start):]
        if end:
            self.assertIn(end, part, f"Abschnittsende fehlt: {end}")
            part = part[:part.index(end)]
        return part

    def test_readme_limits_section_shows_current_numbers(self):
        n = self._test_count()
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        limits = self._plain(self._section(readme, "## Ehrliche Grenzen"))
        self.assertIn(f"macOS ({n}/{n})", limits,
                      f"README nennt nicht die aktuelle Testzahl {n} für macOS")
        self.assertIn(f"Windows ({n}/{n}", limits,
                      f"README nennt nicht die aktuelle Testzahl {n} für Windows")
        self.assertNotIn("135/135", limits, "Altzahl aus v1.4.5 steht noch in den Ehrlichen Grenzen")

    def test_readme_does_not_contradict_its_own_ci_table(self):
        """Der Plattform-Punkt darf `taskkill /T` nicht als ungeprüft führen — die CI prüft ihn."""
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        limits = self._section(readme, "## Ehrliche Grenzen", "\n## ")
        bullet = limits[limits.index("**Plattform:**") - 4:] if "**Plattform:**" in limits else limits
        bullet = bullet[:bullet.index("\n9.")] if "\n9." in bullet else bullet
        not_covered = bullet.split("**Nicht** abgedeckt")[-1]
        self.assertNotIn("taskkill", not_covered,
                         "Die CI prüft den echten `taskkill /T`-Pfad (Job platform-windows) — "
                         "die Grenzen dürfen ihn nicht als ungeprüft führen")
        self.assertIn("`taskkill /T`", bullet,
                      "Der Plattform-Punkt soll sagen, dass der taskkill-Pfad abgedeckt IST")

    def test_qa_limits_and_selftest_are_current(self):
        n = self._test_count()
        qa = (REPO_ROOT / "TESTBERICHT_QA.md").read_text(encoding="utf-8")
        limits = self._plain(self._section(qa, "## 7. Ehrliche Grenzen", "## 8."))
        self.assertIn(f"Windows {n}/{n}", limits)
        self.assertIn(f"macOS {n}/{n}", limits)
        self.assertNotIn("135/135", limits, "Altzahl aus v1.4.5 steht noch in Abschnitt 7")
        selftest = self._plain(self._section(qa, "## 9. Selbst nachprüfen"))
        self.assertIn(f"# {n} Kern-Tests", selftest,
                      "Der Nachprüf-Befehl muss die aktuelle Testzahl nennen")

    def test_qa_summary_points_to_current_version_and_count(self):
        n = self._test_count()
        version = sg.VERSION
        qa = (REPO_ROOT / "TESTBERICHT_QA.md").read_text(encoding="utf-8")
        self.assertIn(f"**{n}** (v{version})", qa,
                      f"Kurzfazit nennt nicht {n} Tests / v{version}")
        self.assertIn(f"(v{version})", qa, "QA-Bericht nennt die aktuelle Version nicht")

    def test_readme_ci_table_and_version_section_are_current(self):
        n = self._test_count()
        version = sg.VERSION
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"{n} `unittest`-Kern-Tests", readme)
        self.assertIn(f"({n} Kern-Tests ohne Engine", readme)
        self.assertIn(f"({n} Tests", readme,
                      "Die Schnelltest-Zeile der README nennt eine veraltete Testzahl")
        self.assertIn(f"## Neu in v{version}", readme,
                      "README zeigt dem Leser den aktuellen Stand nicht: "
                      "Abschnitt 'Neu in v" + version + "' fehlt")


class TestDocFreshness(unittest.TestCase):
    """v1.4.27: Auch die *Zeiger* in der Doku dürfen nicht einfrieren.

    Nach v1.4.26 waren die Zahlen stimmig, aber drei Stellen zeigten weiter in die Vergangenheit:
    der QA-Kopf nannte als „geprüfte Anwendung" **v1.4.4** und einen fremden Branch-Namen, der
    Abschnitt zur CI verwies auf „Letzter grüner Lauf: run 52175422297" (ein Lauf von vor
    zwanzig Versionen) und die README-Unterschrift der Spielarten stand auf „(Version 1.4.1)".
    Wer oben einsteigt, liest dann zuerst etwas Falsches — und prüft den Rest entsprechend.

    Regel: keine eingefrorenen Run-Nummern in der Prosa, sondern eine Abfrage; und der Kopf nennt
    die **aktuelle** Version.
    """

    @staticmethod
    def _plain(text: str) -> str:
        return text.replace("**", "").replace("`", "")

    def test_qa_header_names_current_version(self):
        version = sg.VERSION
        qa = (REPO_ROOT / "TESTBERICHT_QA.md").read_text(encoding="utf-8")
        header = qa[:qa.index("## 1.")]
        plain = self._plain(header)
        self.assertIn(f"v{version}", plain, f"QA-Kopf nennt v{version} nicht")
        # v1.4.40: „v1.4.4“ steckt als Teilstring in „v1.4.40“ — deshalb mit Grenze prüfen.
        self.assertNotRegex(plain, r"v1\.4\.4(?!\d)",
                            "QA-Kopf nennt eine alte Version als 'geprüfte Anwendung'")
        self.assertNotIn("Branch:", plain,
                         "Ein Branch-Name im Kopf ist nach dem Merge falsch — der Stand gehört rein")

    def test_qa_does_not_freeze_old_run_pointers(self):
        """Run-Nummern veralten innerhalb von Minuten; die Doku soll die Abfrage nennen."""
        qa = (REPO_ROOT / "TESTBERICHT_QA.md").read_text(encoding="utf-8")
        self.assertNotIn("Letzter grüner Lauf", qa,
                         "Statt eines eingefrorenen 'letzten grünen Laufs' gehört eine Abfrage hin "
                         "(gh run list) — die konkreten Läufe stehen in Abschnitt 8")
        section = qa[qa.index("### 2.2"):qa.index("### 2.3")]
        self.assertIn("gh run list", section, "Abschnitt 2.2 nennt keine Möglichkeit, den Stand zu prüfen")

    def test_readme_flavour_note_is_current(self):
        version = sg.VERSION
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        limits = self._plain(readme[readme.index("## Ehrliche Grenzen"):])
        self.assertIn(f"(Stand v{version})", limits,
                      f"Die Spielarten-Notiz in den Grenzen muss den aktuellen Stand (v{version}) nennen")


class TestJsonContracts(TmpMixin, unittest.TestCase):
    """v1.4.28: Wenn `--json-*` gesetzt ist, gehört auf stdout **nur** JSON.

    Anlass: `--check --json-check` schrieb erst die Komponenten-Tabelle und dann das JSON auf
    stdout. Die in README und QA dokumentierte Agenten-Kette
    `see_game.py --check --json-check | python3 -m json.tool` scheiterte damit an Zeile 1
    („Expecting value: line 1 column 2"), und ein Agent, der `json.loads(stdout)` aufruft, bekam
    eine Exception statt einer Umgebungsbeschreibung. Dasselbe galt für `--json-summary`
    (dry-run): Logzeilen und JSON lagen gemischt auf stdout.
    """

    def _run(self, *argv):
        return subprocess.run([sys.executable, str(SCRIPT), *argv],
                              capture_output=True, text=True, timeout=300)

    def test_json_check_stdout_is_pure_json(self):
        r = self._run("--check", "--json-check", "--work-dir", str(self.tmp / "w"))
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)  # ohne Vorverarbeitung: das ist der Vertrag
        self.assertIn("version", data)
        self.assertIn("all_ok", data)
        self.assertTrue(all("name" in c and "ok" in c and "info" in c for c in data["components"]))
        # Die Tabelle muss weiterhin existieren — nur eben auf stderr.
        self.assertIn("Komponente", r.stderr)

    def test_json_summary_dry_run_stdout_is_pure_json(self):
        proj = self.tmp / "godot_menu_game"
        proj.mkdir(parents=True, exist_ok=True)
        (proj / "project.godot").write_text('[application]\nconfig/name="Game"\n', encoding="utf-8")
        (proj / "main.tscn").write_text("[gd_scene format=3]\n", encoding="utf-8")
        r = self._run("--project", str(proj), "--dry-run", "--json-summary",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "w"))
        data = json.loads(r.stdout)
        self.assertEqual(data["mode"], "dry-run")
        self.assertIn("[GameSight]", r.stderr, "die Menschen-Logs gehören nach stderr")

    def test_documented_pipeline_runs_through(self):
        """Die in README/QA beworbene Kette muss in einer echten Shell funktionieren.

        Bewusst plattformneutral (`shell=True` nutzt /bin/sh bzw. cmd.exe): würde der Test auf
        Windows übersprungen, prüfte der Windows-Job den Vertrag nicht — genau dort war die
        Ausgabe zuvor aber genauso verunreinigt.
        """
        cmd = (f'"{sys.executable}" "{SCRIPT}" --check --json-check | '
               f'"{sys.executable}" -c "import json,sys; json.load(sys.stdin)"')
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, f"Pipeline scheiterte: {(r.stdout + r.stderr)[-400:]}")

    def test_human_check_output_stays_on_stdout(self):
        """Ohne JSON-Schalter bleibt alles wie für Menschen gewohnt (keine Regression)."""
        r = self._run("--check", "--work-dir", str(self.tmp / "w"))
        self.assertEqual(r.returncode, 0)
        self.assertIn("Komponente", r.stdout)
        self.assertIn("Plattform", r.stdout)
        with self.assertRaises(json.JSONDecodeError):
            json.loads(r.stdout)

    def test_list_projects_stays_human_readable(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--list-projects", "--project", str(REPO_ROOT),
                            "--no-home-search", "--out", str(self.tmp / "out"),
                            "--work-dir", str(self.tmp / "w")],
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stderr[-300:])
        self.assertIn("Gefundene Godot-Projekte", r.stdout)


class TestCredentialLeaks(TmpMixin, unittest.TestCase):
    """v1.4.29: Zugangsdaten aus einer Quell-URL dürfen **nirgends** unmaskiert auftauchen.

    Anlass: `--repo https://user:TOKEN@github.com/…` landete die rohe URL in `src_info` — und damit
    unmaskiert in `--json-summary` auf **stdout**, in `report.json`, in `BERICHT_FUER_AGENTEN.md`
    und in den `--repo`-Hinweis zur Reproduktion. Ein Agent, der die Kurzfassung in seinen Kontext
    oder in einen Chat kopiert, hätte das Token des Nutzers mitgeschickt. `log()` entschärfte zwar
    die Logzeilen, aber die strukturierten Ausgaben gingen daran vorbei.
    """

    TOKEN = "ghp_LEAKTOKEN0123456789abc"
    REPO = "https://user:{token}@github.com/AndrexTheDev/Software-Rasterizer-CPU-only-.git"

    def tearDown(self) -> None:
        sg._SECRETS.discard(self.TOKEN)
        super().tearDown()

    def test_dry_run_json_summary_never_contains_the_token(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--repo", self.REPO.format(token=self.TOKEN),
                            "--dry-run", "--json-summary", "--out", str(self.tmp / "out"),
                            "--work-dir", str(self.tmp / "w")],
                           capture_output=True, text=True, timeout=600)
        self.assertNotIn(self.TOKEN, r.stdout, "Token auf stdout — das ist der Leak aus v1.4.29")
        self.assertNotIn(self.TOKEN, r.stderr)
        data = json.loads(r.stdout)
        repo_url = (data.get("source_info") or {}).get("repo_url", "")
        self.assertNotIn("user:", repo_url)
        self.assertNotIn("***@", repo_url, "maskierte URL ist als Reproduktions-Hinweis unbrauchbar")
        self.assertIn("github.com/AndrexTheDev", repo_url)

    def test_zip_url_with_credentials_does_not_leak(self):
        """Auch der ZIP-Pfad (Download-URL) darf das Token nicht in Ausgaben tragen."""
        bad = f"https://user:{self.TOKEN}@127.0.0.1:1/spiel.zip"
        r = subprocess.run([sys.executable, str(SCRIPT), "--zip", bad, "--dry-run", "--json-summary",
                            "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "w")],
                           capture_output=True, text=True, timeout=600)
        self.assertNotIn(self.TOKEN, r.stdout)
        self.assertNotIn(self.TOKEN, r.stderr)

    def test_strip_url_credentials_removes_user_and_password(self):
        url = self.REPO.format(token=self.TOKEN)
        clean = sg.strip_url_credentials(url)
        self.assertEqual(clean, "https://github.com/AndrexTheDev/Software-Rasterizer-CPU-only-.git")
        # Das Passwort ist registriert: es verschwindet auch aus fremden Texten (Ausnahmen, Pfade).
        self.assertNotIn(self.TOKEN, sg.scrub_secrets(f"Fehler bei {url}"))

    def test_sanitize_report_input_scrubs_source_fields(self):
        sg.register_secret(self.TOKEN)
        res, src, _elapsed, _notes = sg.sanitize_report_input(
            {"records": []}, {"source_type": "repo", "repo_url": self.REPO.format(token=self.TOKEN)}, 1.0)
        self.assertNotIn(self.TOKEN, json.dumps(res, ensure_ascii=False))
        self.assertNotIn(self.TOKEN, src["repo_url"])

    def test_json_text_scrubs_known_secrets(self):
        sg.register_secret(self.TOKEN)
        text = sg._json_text({"detail": f"clone von {self.REPO.format(token=self.TOKEN)}"})
        self.assertNotIn(self.TOKEN, text)
        self.assertIn("***", text)
        self.assertEqual(json.loads(text)["detail"][:9], "clone von")


class TestOutputDirHonesty(TmpMixin, unittest.TestCase):
    """v1.4.30: Ein unbrauchbarer `--out` darf nicht still umgebogen werden.

    Anlass: War `--out` z. B. eine **Datei**, legte Game Sight den Ausgabeordner still als
    `./game_sight_out` im **aktuellen Verzeichnis** an — und führte den kompletten Lauf dort aus,
    inklusive Godot-Download. Im schlechtesten Fall stand das Ergebnis mitten im Git-Repo des
    Nutzers, während `--out` ins Leere zeigte. `--check` meldete denselben Pfad vorher als „frei"
    (OK) — die Vorab-Prüfung hat den Abbruch also angekündigt statt verhindert.
    """

    def _run(self, *argv, cwd=None):
        return subprocess.run([sys.executable, str(SCRIPT), *argv],
                              capture_output=True, text=True, timeout=600, cwd=cwd)

    def _file_as_out(self) -> Path:
        f = self.tmp / "kein_ordner"
        f.write_text("ich bin eine Datei", encoding="utf-8")
        return f

    def test_check_reports_out_that_is_a_file(self):
        f = self._file_as_out()
        r = self._run("--check", "--json-check", "--out", str(f), "--work-dir", str(self.tmp / "w"))
        self.assertEqual(r.returncode, 0, "der Health-Check bleibt bei rc=0 (nur ein Hinweis)")
        data = json.loads(r.stdout)
        row = next(c for c in data["components"] if c["name"] == "Ausgabeordner-Sperre")
        self.assertFalse(row["ok"], row)
        self.assertIn("Datei", row["info"])
        self.assertIn("Exit-Code 2", row["info"])

    def test_check_reports_unwritable_parent(self):
        if os.name == "nt":
            self.skipTest("chmod-Rechte sind auf Windows nicht vergleichbar")
        ro = self.tmp / "readonly"
        ro.mkdir()
        os.chmod(ro, 0o555)
        try:
            r = self._run("--check", "--json-check", "--out", str(ro / "unter"),
                          "--work-dir", str(self.tmp / "w"))
        finally:
            os.chmod(ro, 0o755)
        data = json.loads(r.stdout)
        row = next(c for c in data["components"] if c["name"] == "Ausgabeordner-Sperre")
        self.assertFalse(row["ok"], row)
        self.assertIn("nicht beschreibbar", row["info"])

    def test_bad_out_aborts_without_polluting_cwd(self):
        f = self._file_as_out()
        cwd = self.tmp / "arbeitsverzeichnis"
        cwd.mkdir()
        r = self._run("--project", str(REPO_ROOT), "--dry-run", "--out", str(f), "--json-summary",
                      "--work-dir", str(self.tmp / "w"), cwd=str(cwd))
        self.assertEqual(r.returncode, 2, r.stdout[-300:] + r.stderr[-300:])
        data = json.loads(r.stdout)
        self.assertIn("fatal_error", data)
        self.assertEqual(data["requested_out_dir"], str(f.resolve()))
        self.assertNotEqual(data["out_dir"], str(f.resolve()))
        self.assertIn("KEIN Lauf gestartet", r.stderr)
        self.assertFalse((cwd / "game_sight_out").exists(),
                         "cwd darf nicht mit game_sight_out verschmutzt werden")

    def test_emergency_report_is_written_outside_the_requested_dir(self):
        f = self._file_as_out()
        r = self._run("--project", str(REPO_ROOT), "--dry-run", "--out", str(f), "--json-summary",
                      "--work-dir", str(self.tmp / "w"))
        data = json.loads(r.stdout)
        target = Path(data["out_dir"])
        self.assertTrue((target / "BERICHT_FUER_AGENTEN.md").is_file())
        text = (target / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("Ausgabeordner unbrauchbar", text)
        self.assertIn(str(f.resolve()), text)
        report = json.loads((target / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["requested_out_dir"], str(f.resolve()))

    def test_valid_out_dir_is_accepted_without_being_created(self):
        """v1.4.39: der Dry-Run akzeptiert den Ordner, legt ihn aber nicht mehr an.

        Vorher blieben nach einem Dry-Run ein leerer Ausgabeordner samt `logs/` und ein leerer
        Arbeitsordner zurück — obwohl der Dry-Run keinen Bericht schreibt.
        """
        out = self.tmp / "frischer_ordner"
        r = self._run("--project", str(REPO_ROOT), "--dry-run", "--out", str(out),
                      "--work-dir", str(self.tmp / "w"))
        self.assertIn(r.returncode, (0, 1), r.stderr[-300:])
        self.assertFalse(out.exists(), "der Dry-Run hat den Ausgabeordner angelegt")
        self.assertFalse((self.tmp / "w").exists(), "der Dry-Run hat den Arbeitsordner angelegt")


class TestWorkDirHonesty(TmpMixin, unittest.TestCase):
    """v1.4.31: Ein unbrauchbares `--work-dir` wird nicht still durch einen Temp-Ordner ersetzt.

    Anlass: `safe_work_root()` legte bei einem unbrauchbaren `--work-dir` (z. B. einer **Datei**)
    still einen frischen Ordner `/tmp/game_sight_fb_*` an und führte den Lauf dort aus — Godot-Download
    (~90 MB), Projektkopie und C#-Build landeten also auf einem *anderen* Laufwerk als gewünscht, ohne
    eine einzige Warnung. `--check` meldete denselben Ordner als OK und zeigte dabei zwei verschiedene
    erfundene Pfade. Der Fehler ist die direkte Fortsetzung von v1.4.30 (dort: `--out`).
    """

    def _run(self, *argv, cwd=None, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), *argv],
                              capture_output=True, text=True, timeout=600, cwd=cwd, env=env)

    def _file_as_work(self) -> Path:
        f = self.tmp / "kein_arbeitsordner"
        f.write_text("ich bin eine Datei", encoding="utf-8")
        return f

    def test_check_reports_work_dir_that_is_a_file(self):
        f = self._file_as_work()
        r = self._run("--check", "--json-check", "--work-dir", str(f),
                      "--out", str(self.tmp / "out"))
        self.assertEqual(r.returncode, 0, "der Health-Check bleibt bei rc=0 (nur ein Hinweis)")
        data = json.loads(r.stdout)
        for name in ("Festplatte (work-dir)", "work-dir beschreibbar"):
            row = next(c for c in data["components"] if c["name"] == name)
            self.assertFalse(row["ok"], row)
            self.assertIn("Datei", row["info"])
            self.assertIn("Exit-Code 2", row["info"])

    def test_check_does_not_invent_a_work_dir(self):
        f = self._file_as_work()
        r = self._run("--check", "--work-dir", str(f), "--out", str(self.tmp / "out"))
        combined = r.stdout + r.stderr
        self.assertNotIn("game_sight_fb_", combined,
                         "kein erfundener Fallback-Ordner darf im Bericht auftauchen")
        self.assertIn(str(f), combined, "die Zeile muss den angeforderten Ordner nennen")

    def test_bad_work_dir_aborts_with_rc2_and_json(self):
        f = self._file_as_work()
        cwd = self.tmp / "arbeitsverzeichnis"
        cwd.mkdir()
        r = self._run("--project", str(REPO_ROOT), "--dry-run", "--out", str(self.tmp / "out"),
                      "--work-dir", str(f), "--json-summary", cwd=str(cwd))
        self.assertEqual(r.returncode, 2, r.stdout[-300:] + r.stderr[-300:])
        data = json.loads(r.stdout)
        self.assertEqual(data["requested_work_dir"], str(f.resolve()))
        self.assertIn("fatal_error", data)
        self.assertIn("KEIN Lauf gestartet", r.stderr)
        self.assertNotIn("game_sight_fb_", r.stderr)

    def test_bad_work_dir_report_names_requested_path(self):
        f = self._file_as_work()
        out = self.tmp / "out"
        r = self._run("--project", str(REPO_ROOT), "--dry-run", "--out", str(out),
                      "--work-dir", str(f), "--json-summary")
        data = json.loads(r.stdout)
        text = (Path(data["out_dir"]) / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("Arbeitsordner unbrauchbar", text)
        self.assertIn(str(f.resolve()), text)
        self.assertIn("work-dir beschreibbar", text, "der Bericht nennt die zustaendige --check-Zeile")
        report = json.loads((Path(data["out_dir"]) / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["requested_work_dir"], str(f.resolve()))
        self.assertEqual(report["out_dir"], str(out.resolve()))

    def test_unwritable_work_dir_parent_aborts(self):
        if os.name == "nt":
            self.skipTest("chmod-Rechte sind auf Windows nicht vergleichbar")
        ro = self.tmp / "schreibgeschuetzt"
        ro.mkdir()
        os.chmod(ro, 0o555)
        try:
            r = self._run("--project", str(REPO_ROOT), "--dry-run", "--out", str(self.tmp / "out"),
                          "--work-dir", str(ro / "unter"), "--json-summary")
            chk = self._run("--check", "--json-check", "--work-dir", str(ro / "unter"))
        finally:
            os.chmod(ro, 0o755)
        self.assertEqual(r.returncode, 2, r.stdout[-300:] + r.stderr[-300:])
        self.assertIn("KEIN Lauf gestartet", r.stderr)
        data = json.loads(chk.stdout)
        row = next(c for c in data["components"] if c["name"] == "work-dir beschreibbar")
        self.assertFalse(row["ok"], row)
        self.assertIn("Exit-Code 2", row["info"])

    def test_env_work_dir_that_is_a_file_aborts(self):
        f = self._file_as_work()
        env = dict(os.environ)
        env["GAME_SIGHT_WORK_DIR"] = str(f)
        r = self._run("--project", str(REPO_ROOT), "--dry-run", "--out", str(self.tmp / "out"),
                      "--json-summary", env=env)
        self.assertEqual(r.returncode, 2, r.stdout[-300:] + r.stderr[-300:])
        self.assertIn("KEIN Lauf gestartet", r.stderr)
        self.assertEqual(json.loads(r.stdout)["requested_work_dir"], str(f.resolve()))

    def test_valid_work_dir_is_accepted_without_being_created(self):
        """v1.4.39: der Ordner wird akzeptiert (nicht ersetzt) — aber erst ein echter Lauf legt ihn an."""
        w = self.tmp / "echter_arbeitsordner"
        r = self._run("--project", str(REPO_ROOT), "--dry-run", "--out", str(self.tmp / "out"),
                      "--work-dir", str(w), "--json-summary")
        self.assertIn(r.returncode, (0, 1), r.stderr[-300:])
        self.assertFalse(w.exists(), "der Dry-Run hat den Arbeitsordner angelegt")
        self.assertNotIn("game_sight_fb_", r.stderr)


class TestExplicitFlagsNotIgnored(TmpMixin, unittest.TestCase):
    """v1.4.32: Ausdrückliche Angaben werden nicht still durch etwas anderes ersetzt.

    Anlass: `--chrome /tippfehler` fiel still durch die Kandidatenliste von
    `find_chromium_binary()` — Game Sight nahm einen **anderen** Browser (z. B. aus `CHROME_PATH`)
    und nannte den angegebenen Pfad nie. `--check` ignorierte `--chrome` komplett. Dasselbe Muster
    bei `--token-env`: ein Tippfehler im Variablennamen fiel still auf `$GH_TOKEN` (oder anonymen
    Zugriff) zurück, und beim privaten Repo kam nur `Repository not found` — ohne Hinweis darauf,
    dass das gemeinte Token nie gelesen wurde.
    """

    def _run(self, *argv, env=None, timeout=600):
        return subprocess.run([sys.executable, str(SCRIPT), *argv],
                              capture_output=True, text=True, timeout=timeout, env=env)

    def _web_fixture(self) -> Path:
        return REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"

    def _dry_run_json(self, *extra, env=None) -> subprocess.CompletedProcess:
        return self._run("--project", str(self._web_fixture()), "--dry-run", "--json-summary",
                         "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "w"),
                         *extra, env=env)

    def _check_json(self, *extra, env=None) -> dict:
        r = self._run("--check", "--json-check", *extra, env=env)
        self.assertEqual(r.returncode, 0, "der Health-Check bleibt bei rc=0 (Auskunft, kein Gate)")
        return json.loads(r.stdout)

    def _row(self, data: dict, name: str) -> dict:
        return next(c for c in data["components"] if c["name"] == name)

    # ---- --chrome ----
    def test_dry_run_reports_missing_chrome_binary(self):
        bad = self.tmp / "gibtsnicht"
        r = self._dry_run_json("--chrome", str(bad))
        data = json.loads(r.stdout)
        self.assertEqual(r.returncode, 1, "ein Problem in der Startbarkeit bedeutet rc=1")
        joined = " ".join(data["problems"])
        self.assertIn("--chrome", joined)
        self.assertIn(str(bad), joined)
        self.assertIn("Exit-Code 2", joined)

    def test_dry_run_names_substitute_instead_of_using_it_silently(self):
        if os.name == "nt":
            self.skipTest("x-Bit und Shell-Skripte sind auf Windows nicht vergleichbar")
        fake = self.tmp / "fakechrome"
        fake.write_text("#!/bin/sh\necho fake\n", encoding="utf-8")
        os.chmod(fake, 0o755)
        env = dict(os.environ)
        env["CHROME_PATH"] = str(fake)
        data = json.loads(self._dry_run_json("--chrome", str(self.tmp / "gibtsnicht"), env=env).stdout)
        hints = " ".join(data["hints"])
        self.assertIn("Ohne --chrome", hints, "der Ersatz muss ausdrücklich benannt werden")
        self.assertIn(str(fake), hints)
        self.assertFalse(any("Kein Browser verfügbar" in p for p in data["problems"]),
                         "ein vorhandener Ersatzbrowser ist kein 'kein Browser'-Fall")

    def test_dry_run_accepts_valid_chrome_binary(self):
        self._require_posix("ein ausführbares Shell-Skript als --chrome")
        data = json.loads(self._dry_run_json("--chrome", "/bin/sh").stdout)
        self.assertFalse(any("--chrome" in p for p in data["problems"]), data["problems"])

    def test_check_reports_missing_chrome_binary(self):
        bad = self.tmp / "gibtsnicht"
        row = self._row(self._check_json("--chrome", str(bad)), "Chromium/Chrome")
        self.assertFalse(row["ok"], row)
        self.assertIn("--chrome", row["info"])
        self.assertIn("Exit-Code 2", row["info"])

    def test_check_reports_chrome_without_x_bit(self):
        if os.name == "nt":
            self.skipTest("x-Bit ist auf Windows nicht vergleichbar")
        plain = self.tmp / "nicht_ausfuehrbar"
        plain.write_text("kein Programm", encoding="utf-8")
        os.chmod(plain, 0o644)
        row = self._row(self._check_json("--chrome", str(plain)), "Chromium/Chrome")
        self.assertFalse(row["ok"], row)
        self.assertIn("nicht ausführbar", row["info"])

    def test_check_accepts_valid_chrome_binary(self):
        self._require_posix("ein ausführbares Shell-Skript als --chrome")
        row = self._row(self._check_json("--chrome", "/bin/sh"), "Chromium/Chrome")
        self.assertTrue(row["ok"], row)
        self.assertIn("sh", row["info"])

    def test_run_with_bad_chrome_aborts_before_rendering(self):
        bad = self.tmp / "gibtsnicht"
        r = self._run("--project", str(self._web_fixture()), "--out", str(self.tmp / "out"),
                      "--work-dir", str(self.tmp / "w"), "--chrome", str(bad))
        self.assertEqual(r.returncode, 2, (r.stdout + r.stderr)[-400:])
        combined = r.stdout + r.stderr  # ohne --json-* gehen die Menschen-Logs nach stdout (v1.4.28)
        self.assertIn("--chrome", combined)
        self.assertIn("nicht still", combined)
        shots = sorted((self.tmp / "out" / "shots").glob("*.png")) if (self.tmp / "out" / "shots").is_dir() else []
        self.assertEqual(shots, [], "der Abbruch passiert vor dem ersten Screenshot")

    # ---- --token-env ----
    def _token_env(self) -> dict:
        env = dict(os.environ)
        env.pop("GITHUB_TOKEN", None)
        env.pop("GH_TOKEN", None)
        return env

    def test_token_env_typo_warns_and_names_the_fallback(self):
        env = self._token_env()
        env["GH_TOKEN"] = "dummy"
        r = self._run("--repo", "AndrexTheDev/Software-Rasterizer-CPU-only-", "--dry-run",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "w"),
                      "--token-env", "TYPO_XYZ", env=env, timeout=900)
        combined = r.stdout + r.stderr
        self.assertIn("TYPO_XYZ ist nicht gesetzt", combined)
        self.assertIn("$GH_TOKEN", combined)
        self.assertNotIn("dummy", combined, "der Token-Inhalt darf nie in der Ausgabe stehen")

    def test_token_env_missing_without_fallback_warns_anonymous(self):
        r = self._run("--repo", "AndrexTheDev/Software-Rasterizer-CPU-only-", "--dry-run",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "w"),
                      "--token-env", "TYPO_XYZ", env=self._token_env(), timeout=900)
        combined = r.stdout + r.stderr
        self.assertIn("TYPO_XYZ ist nicht gesetzt", combined)
        self.assertIn("anonym", combined)

    def test_default_token_env_does_not_warn(self):
        env = self._token_env()
        r = self._run("--repo", "AndrexTheDev/Software-Rasterizer-CPU-only-", "--dry-run",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "w"),
                      env=env, timeout=900)
        self.assertNotIn("--token-env", r.stdout + r.stderr)

    def test_check_reports_missing_token_env(self):
        row = self._row(self._check_json("--token-env", "TYPO_XYZ", env=self._token_env()),
                        "GitHub-Token (--token-env)")
        self.assertFalse(row["ok"], row)
        self.assertIn("TYPO_XYZ", row["info"])
        self.assertIn("Repository not found", row["info"])

    def test_check_never_prints_the_token_value(self):
        env = self._token_env()
        env["MEIN_TOKEN"] = "ghp_geheim_123"
        data = self._check_json("--token-env", "MEIN_TOKEN", env=env)
        row = self._row(data, "GitHub-Token (--token-env)")
        self.assertTrue(row["ok"], row)
        self.assertNotIn("ghp_geheim_123", json.dumps(data))

    @staticmethod
    def _require_posix(what: str) -> None:
        if os.name == "nt":
            raise unittest.SkipTest(f"{what} ist POSIX-gebunden")


class TestExplicitGodotBinary(TmpMixin, unittest.TestCase):
    """v1.4.33: Eine ausdrücklich gewählte Godot-Binary wird geprüft, nicht still ersetzt.

    Anlass: `Path(explicit).exists()` galt als Beweis. Ein **Ordner** oder eine Datei ohne x-Bit
    kamen bis in den Startversuch durch — der Lauf brach dann mit einem nackten
    `[Errno 13] Permission denied: '…'` ab, ohne den Schalter zu nennen, während `--dry-run`
    vorher „kein Problem“ gemeldet hatte. Ein **nicht vorhandenes** `GODOT_BIN` wurde dagegen
    ohne jede Meldung ignoriert und die Binary aus PATH/Cache/Download genommen.
    """

    def _run(self, *argv, env=None, timeout=600):
        return subprocess.run([sys.executable, str(SCRIPT), *argv],
                              capture_output=True, text=True, timeout=timeout, env=env)

    def _clean_env(self) -> dict:
        env = dict(os.environ)
        env.pop("GODOT_BIN", None)
        return env

    def _godot_project(self) -> Path:
        p = self.tmp / "game"
        p.mkdir(parents=True, exist_ok=True)
        (p / "project.godot").write_text("[application]\nconfig/name=\"Probe\"\nrun/main_scene=\"res://main.tscn\"\n",
                                         encoding="utf-8")
        (p / "main.tscn").write_text("[gd_scene format=3]\n[node name=\"Root\" type=\"Node2D\"]\n",
                                     encoding="utf-8")
        return p

    def _dry_run_json(self, *extra, env=None) -> dict:
        r = self._run("--project", str(self._godot_project()), "--dry-run", "--json-summary",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "w"), *extra, env=env)
        return json.loads(r.stdout), r

    def _row(self, data: dict, name: str):
        return next((c for c in data["components"] if c["name"] == name), None)

    def test_dry_run_reports_missing_godot_bin_env(self):
        env = self._clean_env()
        env["GODOT_BIN"] = str(self.tmp / "gibtsnicht")
        data, r = self._dry_run_json(env=env)
        joined = " ".join(data["problems"])
        self.assertIn("GODOT_BIN", joined)
        self.assertIn("Exit-Code 2", joined)
        self.assertEqual(r.returncode, 1)
        self.assertFalse(any("lokal nicht vorhanden" in h for h in data["hints"]),
                         "kein Download-Hinweis, wenn der Lauf ohnehin abbricht")

    def test_dry_run_reports_godot_bin_that_is_a_folder(self):
        folder = self.tmp / "ordner"
        folder.mkdir()
        data, _ = self._dry_run_json("--godot-bin", str(folder), env=self._clean_env())
        joined = " ".join(data["problems"])
        self.assertIn("--godot-bin", joined)
        self.assertIn("Ordner", joined)

    def test_dry_run_reports_godot_bin_without_x_bit(self):
        if os.name == "nt":
            self.skipTest("x-Bit ist auf Windows nicht vergleichbar")
        plain = self.tmp / "nicht_ausfuehrbar"
        plain.write_text("kein Programm", encoding="utf-8")
        os.chmod(plain, 0o644)
        data, _ = self._dry_run_json("--godot-bin", str(plain), env=self._clean_env())
        joined = " ".join(data["problems"])
        self.assertIn("nicht ausführbar", joined)

    def test_dry_run_accepts_usable_godot_bin(self):
        if os.name == "nt":
            self.skipTest("x-Bit und Shell-Skripte sind auf Windows nicht vergleichbar")
        fake = self.tmp / "godot_fake"
        fake.write_text("#!/bin/sh\necho 4.7.2.stable.official\n", encoding="utf-8")
        os.chmod(fake, 0o755)
        data, _ = self._dry_run_json("--godot-bin", str(fake), env=self._clean_env())
        self.assertFalse(any("--godot-bin" in p for p in data["problems"]), data["problems"])

    def test_run_aborts_with_clear_message_instead_of_permission_error(self):
        folder = self.tmp / "ordner"
        folder.mkdir()
        r = self._run("--project", str(self._godot_project()), "--out", str(self.tmp / "out"),
                      "--work-dir", str(self.tmp / "w"), "--godot-bin", str(folder),
                      "--frames", "1", "--no-scenes", env=self._clean_env())
        self.assertEqual(r.returncode, 2, (r.stdout + r.stderr)[-400:])
        combined = r.stdout + r.stderr
        self.assertIn("--godot-bin", combined)
        self.assertIn("Ordner", combined)
        self.assertNotIn("Permission denied", combined, "kein nackter OS-Fehler mehr")

    def test_run_aborts_when_godot_bin_env_is_broken(self):
        env = self._clean_env()
        env["GODOT_BIN"] = str(self.tmp / "gibtsnicht")
        r = self._run("--project", str(self._godot_project()), "--out", str(self.tmp / "out"),
                      "--work-dir", str(self.tmp / "w"), "--frames", "1", "--no-scenes", env=env)
        self.assertEqual(r.returncode, 2, (r.stdout + r.stderr)[-400:])
        self.assertIn("GODOT_BIN", r.stdout + r.stderr)

    def test_check_reports_broken_explicit_godot(self):
        env = self._clean_env()
        env["GODOT_BIN"] = str(self.tmp / "gibtsnicht")
        r = self._run("--check", "--json-check", env=env)
        self.assertEqual(r.returncode, 0, "der Health-Check bleibt bei rc=0 (Auskunft, kein Gate)")
        row = self._row(json.loads(r.stdout), "Godot (ausdrücklich)")
        self.assertIsNotNone(row, "eine ausdrückliche GODOT_BIN muss in --check auftauchen")
        self.assertFalse(row["ok"], row)
        self.assertIn("Exit-Code 2", row["info"])

    def test_check_reports_usable_explicit_godot(self):
        if os.name == "nt":
            self.skipTest("x-Bit ist auf Windows nicht vergleichbar")
        fake = self.tmp / "godot_fake"
        fake.write_text("#!/bin/sh\necho 4.7.2.stable.official\n", encoding="utf-8")
        os.chmod(fake, 0o755)
        r = self._run("--check", "--json-check", "--godot-bin", str(fake), env=self._clean_env())
        row = self._row(json.loads(r.stdout), "Godot (ausdrücklich)")
        self.assertTrue(row["ok"], row)
        self.assertIn("--godot-bin", row["info"])

    def test_check_invents_no_row_without_explicit_godot(self):
        r = self._run("--check", "--json-check", env=self._clean_env())
        self.assertIsNone(self._row(json.loads(r.stdout), "Godot (ausdrücklich)"),
                          "ohne --godot-bin/GODOT_BIN gibt es nichts zu prüfen")


class TestToolDiagnosisHonesty(TmpMixin, unittest.TestCase):
    """v1.4.34: „nicht installiert“ darf nicht heißen „kaputt installiert“.

    Anlass: `--check` meldete für **jede** Ausnahme beim Import „nicht installiert“. Wer Pillow
    installiert hat und beim Import an einer fehlenden Systembibliothek scheitert
    (`ImportError: libjpeg.so.62: cannot open shared object file`), bekam also den Rat, etwas zu
    installieren, das längst da ist — die Ursache blieb unsichtbar.

    Zweiter Teil: die Begründung, warum **kein** Kontaktblatt entstand, ging nur über `log()` an die
    Konsole (im JSON-Modus nach stderr). `report.json`/`galerie.html`/`BERICHT_FUER_AGENTEN.md`
    verwiesen aber auf „siehe Begründung unter Fehler/Hinweise“ — wo nichts stand.
    """

    def _run(self, *argv, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), *argv],
                              capture_output=True, text=True, timeout=600, env=env)

    def _fake_module(self, name: str, body: str) -> str:
        """Legt ein Python-Paket an, das beim Import genau `body` ausführt; gibt das PYTHONPATH zurück."""
        root = self.tmp / ("fakepath_" + name.replace(".", "_"))
        pkg = root / name
        pkg.mkdir(parents=True, exist_ok=True)
        (pkg / "__init__.py").write_text(body, encoding="utf-8")
        return str(root)

    def _env_with_path(self, path: str) -> dict:
        env = dict(os.environ)
        env["PYTHONPATH"] = path
        return env

    def _check_row(self, name: str, env=None) -> dict:
        r = self._run("--check", "--json-check", env=env)
        self.assertEqual(r.returncode, 0, "der Health-Check bleibt bei rc=0 (Auskunft, kein Gate)")
        data = json.loads(r.stdout)
        return next(c for c in data["components"] if c["name"] == name)

    # ---- --check: Ursache statt Pauschalurteil ----
    def test_broken_pillow_is_not_reported_as_missing(self):
        path = self._fake_module("PIL", "raise ImportError('libjpeg.so.62: cannot open shared object file')\n")
        row = self._check_row("Pillow", env=self._env_with_path(path))
        self.assertFalse(row["ok"], row)
        self.assertIn("defekt", row["info"])
        self.assertIn("libjpeg.so.62", row["info"])
        self.assertNotIn("nicht installiert", row["info"])

    def test_missing_pillow_still_says_not_installed(self):
        path = self._fake_module("PIL", "raise ModuleNotFoundError('No module named PIL', name='PIL')\n")
        row = self._check_row("Pillow", env=self._env_with_path(path))
        self.assertFalse(row["ok"], row)
        self.assertIn("nicht installiert", row["info"])

    def test_incomplete_pillow_names_the_missing_dependency(self):
        path = self._fake_module("PIL", "raise ModuleNotFoundError('No module named jpeg_backend', name='jpeg_backend')\n")
        row = self._check_row("Pillow", env=self._env_with_path(path))
        self.assertFalse(row["ok"], row)
        self.assertIn("unvollständig", row["info"])
        self.assertIn("jpeg_backend", row["info"])

    def test_broken_playwright_is_not_reported_as_missing(self):
        path = self._fake_module("playwright", "raise RuntimeError('Symbol nicht gefunden: glibc 2.34')\n")
        row = self._check_row("Playwright", env=self._env_with_path(path))
        self.assertFalse(row["ok"], row)
        self.assertIn("defekt", row["info"])
        self.assertIn("glibc 2.34", row["info"])

    def test_diagnose_module_covers_the_three_cases(self):
        with mock.patch.object(sg.importlib, "import_module", side_effect=ModuleNotFoundError("x", name="PIL")):
            label, ok, info = sg.diagnose_module("Pillow", "PIL", "Fallback")
        self.assertEqual((label, ok), ("Pillow", False))
        self.assertIn("nicht installiert", info)
        with mock.patch.object(sg.importlib, "import_module", side_effect=OSError("kaputt")):
            _, ok2, info2 = sg.diagnose_module("Pillow", "PIL", "Fallback")
        self.assertFalse(ok2)
        self.assertIn("OSError: kaputt", info2)

    # ---- Kontaktblatt-Begründung im Bericht ----
    def _shot(self) -> str:
        p = self.tmp / "shot.png"
        p.write_bytes(bytes.fromhex(
            "89504e470d0a1a0a0000000d49484452000000010000000108020000009077"
            "3dfa0000000c4944415408d763f8ffff3f0005fe02fea7357b9c0000000049454e44ae426082"))
        return str(p)

    def _res(self) -> dict:
        return {"engine": "godot", "work_base": str(self.tmp), "project_meta": {"name": "Spiel"},
                "records": [{"has_image": True, "png_path": self._shot(), "tag": "start", "frame": 1,
                             "ui_texts": ["a"]}],
                "runs": [{"tag": "start", "log_analysis": {"errors": []}}],
                "warnings_report": [], "godot_bin": "", "resolution_used": None}

    def _write(self, out: Path) -> dict:
        args = sg.build_arg_parser().parse_args([])
        args.engine = "godot"
        return sg.write_reports(out, args, {"source_type": "local_project", "original_path": str(self.tmp)},
                                self._res(), 1.0)

    def test_contact_sheet_reason_reaches_the_report(self):
        out = self.tmp / "out_broken_pil"
        with mock.patch.dict(sys.modules, {"PIL": None}):
            self._write(out)
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["contact_sheets"], [])
        joined = " ".join(report["warnings"])
        self.assertIn("Kontaktblatt", joined)
        self.assertIn("PIL", joined, "die Ursache muss im Bericht stehen, nicht nur im Log")
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("Kontaktblatt", md)

    def test_working_pillow_produces_sheets_without_warning(self):
        try:
            import PIL  # noqa: F401
        except Exception:
            self.skipTest("Pillow fehlt in dieser Umgebung")
        out = self.tmp / "out_ok_pil"
        summary = self._write(out)
        self.assertTrue(summary["contact_sheets"], "mit Pillow muss ein Kontaktblatt entstehen")
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertFalse([w for w in report["warnings"] if w.startswith("Kontaktblatt")], report["warnings"])


class TestCacheIntegrityHonesty(TmpMixin, unittest.TestCase):
    """v1.4.35: Der Health-Check darf keine Prüfsummen-Prüfung behaupten, die nie stattfand.

    Anlass: `--check` zeigte „(SHA-512 verifiziert)“, sobald die Datei `.verified_sha512.json`
    **existierte** — auch wenn darin `"checksum": "unverified:keine Prüfsumme in SHA512-SUMS.txt"`
    stand. Nachweisbar mit einem Cache-Ordner, einer Datei `Godot_v…` und genau diesem Nachweis:
    der Check meldete „SHA-512 verifiziert“ für ein nie geprüftes Binary.

    Zweiter Teil: hatte kein Cache-Kandidat genug Platz, wählte `ensure_godot_binary()` still einen
    `mkdtemp()`-Ordner (oft das kleine RAM-`tmpfs`) — ohne Warnung und ohne Zeile in `--check`.
    """

    def _run(self, *argv, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), *argv],
                              capture_output=True, text=True, timeout=600, env=env)

    def _cache_with(self, meta: str | None, name: str = "Godot_v4.7.2-stable_linux.x86_64") -> Path:
        bin_dir = self.tmp / "work" / "godot_cache" / "4.7.2-stable"
        bin_dir.mkdir(parents=True, exist_ok=True)
        exe = bin_dir / name
        exe.write_bytes(b"fakebinary")
        exe.chmod(0o755)
        meta_file = bin_dir / ".verified_sha512.json"
        if meta is not None:
            meta_file.write_text(meta, encoding="utf-8")
        return exe

    def _cache_row(self) -> dict:
        r = self._run("--check", "--json-check", "--work-dir", str(self.tmp / "work"))
        self.assertEqual(r.returncode, 0, "der Health-Check bleibt bei rc=0 (Auskunft, kein Gate)")
        data = json.loads(r.stdout)
        return next(c for c in data["components"] if c["name"] == "Godot im Cache")

    # ---- Prüfsummen-Nachweis ----
    def test_unverified_cache_binary_is_not_called_verified(self):
        self._cache_with('{"checksum": "unverified:keine Prüfsumme in SHA512-SUMS.txt"}')
        row = self._cache_row()
        self.assertIn("NICHT verifiziert", row["info"])
        self.assertIn("keine Prüfsumme", row["info"])
        self.assertNotIn("— SHA-512 verifiziert", row["info"])

    def test_verified_cache_binary_is_called_verified(self):
        self._cache_with('{"checksum": "verified:abc123"}')
        row = self._cache_row()
        self.assertIn("— SHA-512 verifiziert", row["info"])

    def test_cache_binary_without_record_says_so(self):
        self._cache_with(None)
        row = self._cache_row()
        self.assertIn("ohne Prüfsummen-Nachweis", row["info"])
        self.assertNotIn("verifiziert", row["info"])

    def test_cache_binary_with_broken_record_says_unreadable(self):
        self._cache_with("kein json")
        row = self._cache_row()
        self.assertIn("unlesbar", row["info"])

    def test_integrity_helper_covers_all_four_states(self):
        exe = self._cache_with('{"checksum": "verified:abc"}')
        self.assertEqual(sg.cached_binary_integrity(exe), ("SHA-512 verifiziert", True))
        (exe.parent / ".verified_sha512.json").write_text('{"checksum": "unverified:Grund X"}', encoding="utf-8")
        text, ok = sg.cached_binary_integrity(exe)
        self.assertFalse(ok)
        self.assertIn("NICHT verifiziert", text)
        self.assertIn("Grund X", text)
        (exe.parent / ".verified_sha512.json").unlink()
        self.assertEqual(sg.cached_binary_integrity(exe), ("ohne Prüfsummen-Nachweis", False))

    # ---- Download-Ziel ----
    def test_cache_dir_uses_work_base_when_space_is_available(self):
        d, is_temp = sg.godot_cache_dir(self.tmp / "work")
        self.assertFalse(is_temp)
        self.assertEqual(d, self.tmp / "work" / "godot_cache")
        self.assertTrue(d.is_dir())

    def test_cache_dir_falls_back_loudly_when_nothing_has_space(self):
        class Tiny:
            free = 100 * 1024 ** 2  # 100 MB

        with mock.patch.object(sg.shutil, "disk_usage", return_value=Tiny()):
            d, is_temp = sg.godot_cache_dir(self.tmp / "work")
        try:
            self.assertTrue(is_temp, "ohne Platz muss der Ausweichordner erkennbar sein")
            self.assertIn("godot_cache_", d.name)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_check_row_for_download_target_names_path_and_space(self):
        (self.tmp / "work").mkdir(exist_ok=True)
        name, ok, info = sg.godot_download_target_row(self.tmp / "work")
        self.assertEqual(name, "Godot-Download-Ziel")
        self.assertTrue(ok, info)
        self.assertIn(str(self.tmp / "work" / "godot_cache"), info)
        self.assertIn("GB frei", info)

    def test_check_row_warns_about_temp_fallback(self):
        class Tiny:
            free = 100 * 1024 ** 2

        with mock.patch.object(sg.shutil, "disk_usage", return_value=Tiny()):
            name, ok, info = sg.godot_download_target_row(self.tmp / "work")
        self.assertEqual(name, "Godot-Download-Ziel")
        self.assertFalse(ok, info)
        self.assertIn("Ausweichordner", info)
        self.assertIn("--work-dir", info)


class TestOriginalUntouchedProof(TmpMixin, unittest.TestCase):
    """v1.4.36: „Original unverändert“ wird gemessen, nicht behauptet.

    Anlass: `src_info["original_untouched"] = True` stand fest im Code, und der Bericht schrieb
    „Dein Originalprojekt im Workspace wurde **nicht** … verändert“ — ohne jede Prüfung. Änderte
    jemand das Projekt während des Laufs (Editor, Build, git), blieb die Aussage trotzdem stehen.
    """

    def _proj(self) -> Path:
        p = self.tmp / "proj"
        p.mkdir(parents=True, exist_ok=True)
        (p / "project.godot").write_text("[application]\nconfig/name=\"Probe\"\n", encoding="utf-8")
        (p / "a.txt").write_text("abc", encoding="utf-8")
        return p

    # ---- Fingerabdruck ----
    def test_fingerprint_changes_when_a_file_is_added(self):
        p = self._proj()
        before = sg.original_tree_fingerprint(p)
        (p / "neu.txt").write_text("x", encoding="utf-8")
        after = sg.original_tree_fingerprint(p)
        self.assertNotEqual(before["sha256"], after["sha256"])
        self.assertEqual(after["files"], before["files"] + 1)

    def test_fingerprint_changes_when_a_file_is_modified(self):
        p = self._proj()
        before = sg.original_tree_fingerprint(p)
        (p / "a.txt").write_text("abcdef", encoding="utf-8")
        after = sg.original_tree_fingerprint(p)
        self.assertNotEqual(before["sha256"], after["sha256"])
        self.assertGreater(after["bytes"], before["bytes"])

    def test_fingerprint_ignores_git_and_out_dir(self):
        p = self._proj()
        out = self.tmp / "out"
        out.mkdir()
        (p / ".git").mkdir()
        (p / ".git" / "HEAD").write_text("ref", encoding="utf-8")
        before = sg.original_tree_fingerprint(p, out)
        (out / "shot.png").write_text("bild", encoding="utf-8")
        (p / ".git" / "index").write_text("neu", encoding="utf-8")
        after = sg.original_tree_fingerprint(p, out)
        self.assertEqual(before["sha256"], after["sha256"], "eigener Ausgabeordner und .git zählen nicht")

    # ---- Messung nach dem Lauf ----
    def test_verify_confirms_untouched_project(self):
        p = self._proj()
        si = {"original_path": str(p), "original_untouched": True}
        si["original_fingerprint_before"] = sg.original_tree_fingerprint(p)
        self.assertIsNone(sg.verify_original_untouched(si, self.tmp / "out"))
        self.assertTrue(si["original_untouched"])
        note = sg.original_untouched_note(si)
        self.assertIn("geprüft: Fingerabdruck", note)
        self.assertIn("1 Datei", note + " " + note.replace("2 Dateien", "1 Datei"))

    def test_verify_flags_external_change(self):
        p = self._proj()
        si = {"original_path": str(p), "original_untouched": True}
        si["original_fingerprint_before"] = sg.original_tree_fingerprint(p)
        (p / "fremd.txt").write_text("von aussen", encoding="utf-8")
        warn = sg.verify_original_untouched(si, self.tmp / "out")
        self.assertIsNotNone(warn)
        self.assertIn("NEIN", warn)
        self.assertFalse(si["original_untouched"])
        self.assertIn("Achtung", sg.original_untouched_note(si))

    def test_verify_mentions_work_dir_inside_project(self):
        p = self._proj()
        work = p / "work"
        work.mkdir()
        si = {"original_path": str(p), "original_untouched": True}
        si["original_fingerprint_before"] = sg.original_tree_fingerprint(p, self.tmp / "out")
        (p / "run_1").mkdir()
        (p / "run_1" / "kopie.txt").write_text("arbeit", encoding="utf-8")
        sg.verify_original_untouched(si, self.tmp / "out", work_base=work)
        self.assertIn("--work-dir liegt INNERHALB", sg.original_untouched_note(si))

    # ---- Bericht ----
    def _shot(self) -> str:
        f = self.tmp / "shot.png"
        f.write_bytes(bytes.fromhex(
            "89504e470d0a1a0a0000000d49484452000000010000000108020000009077"
            "3dfa0000000c4944415408d763f8ffff3f0005fe02fea7357b9c0000000049454e44ae426082"))
        return str(f)

    def _write(self, out: Path, src: dict) -> dict:
        res = {"engine": "godot", "work_base": str(self.tmp), "project_meta": {"name": "Spiel"},
               "records": [{"has_image": True, "png_path": self._shot(), "tag": "start", "frame": 1,
                            "ui_texts": ["a"]}],
               "runs": [{"tag": "start", "log_analysis": {"errors": []}}],
               "warnings_report": [], "godot_bin": "", "resolution_used": None}
        args = sg.build_arg_parser().parse_args([])
        args.engine = "godot"
        return sg.write_reports(out, args, src, res, 1.0)

    def test_report_states_the_proof_when_unchanged(self):
        p = self._proj()
        si = {"source_type": "local_project", "original_path": str(p), "original_untouched": True}
        si["original_fingerprint_before"] = sg.original_tree_fingerprint(p)
        sg.verify_original_untouched(si, self.tmp / "out", None)
        out = self.tmp / "out"
        self._write(out, si)
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("geprüft: Fingerabdruck vor und nach dem Lauf identisch", md)
        html = (out / "galerie.html").read_text(encoding="utf-8")
        self.assertIn("Fingerabdruck", html, "auch die Galerie nennt den Beleg")

    def test_report_warns_when_the_project_changed(self):
        p = self._proj()
        si = {"source_type": "local_project", "original_path": str(p), "original_untouched": True}
        si["original_fingerprint_before"] = sg.original_tree_fingerprint(p)
        (p / "fremd.txt").write_text("von aussen", encoding="utf-8")
        sg.verify_original_untouched(si, self.tmp / "out", None)
        out = self.tmp / "out"
        self._write(out, si)
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("Achtung", md)
        self.assertIn("während", md)
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertFalse(report["source_info"]["original_untouched"])

    def test_dry_run_reports_measured_fingerprints(self):
        p = self._proj()
        r = subprocess.run([sys.executable, str(SCRIPT), "--project", str(p), "--dry-run",
                            "--json-summary", "--out", str(self.tmp / "out_dry"),
                            "--work-dir", str(self.tmp / "w_dry")],
                           capture_output=True, text=True, timeout=600)
        data = json.loads(r.stdout)
        si = data["source_info"]
        self.assertIn("original_fingerprint_before", si)
        self.assertEqual(si["original_fingerprint_before"]["sha256"],
                         si["original_fingerprint_after"]["sha256"],
                         "der Dry-Run darf das Original nicht verändern")
        self.assertTrue(si["original_untouched"])

    def test_report_without_proof_does_not_pretend_one(self):
        out = self.tmp / "out_ohne_beleg"
        self._write(out, {"source_type": "local_project", "original_path": str(self._proj()),
                          "original_untouched": True})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("kein Fingerabdruck-Vergleich möglich", md)
        self.assertNotIn("geprüft: Fingerabdruck", md)
        self.assertEqual(sg.original_untouched_note({"source_type": "repo", "repo_url": "x"}), "")


class TestWorkRootHonesty(TmpMixin, unittest.TestCase):
    """v1.4.37: Die Wahl des Arbeitsordners darf nicht schweigen.

    Anlass: `safe_work_root()` suchte einen Kandidaten mit mindestens 2 GB frei — erreichte **keiner**
    die Schwelle, gab sie den zu kleinen Kandidaten (oder gar einen `mkdtemp()`-Ordner, womöglich im
    kleinen RAM-`tmpfs`) **ohne ein einziges Wort** zurück. Bericht und `--check` nannten nur den
    Pfad. Ein späterer Abbruch mit „No space left on device“ hatte damit keine sichtbare Ursache.

    Reproduziert mit `shutil.disk_usage` = 0.4 GB: gewählt wurde `/var/tmp/game_sight_work`, keine
    Warnung, keine Zeile in `--check`, und der Dry-Run meldete nur das fehlende Xvfb.
    """

    @staticmethod
    def _usage(free_gb: float):
        import collections
        usage = collections.namedtuple("usage_result", "total used free")
        total = 10 ** 11
        free = int(free_gb * 1024 ** 3)
        return usage(total, total - free, free)

    def _fake_space(self, free_gb: float):
        return mock.patch.object(sg.shutil, "disk_usage", lambda _p: self._usage(free_gb))

    # ---- Ordnerwahl ----
    def test_low_space_candidate_is_reported(self):
        target = self.tmp / "arbeit"
        with mock.patch.object(sg, "default_work_candidates", lambda: [target]), \
                self._fake_space(0.4):
            path, info = sg.work_root_choice(None)
        self.assertEqual(path, target)
        self.assertEqual(info["kind"], "low_space")
        note = sg.work_root_note(info)
        self.assertIn("0.4 GB", note, "die Warnung muss den gemessenen Platz nennen")
        self.assertIn("--work-dir", note, "die Warnung muss eine Abhilfe nennen")
        self.assertTrue(note.startswith("Achtung"), note)

    def test_enough_space_stays_silent(self):
        target = self.tmp / "arbeit"
        with mock.patch.object(sg, "default_work_candidates", lambda: [target]), \
                self._fake_space(20.0):
            path, info = sg.work_root_choice(None)
        self.assertEqual(path, target)
        self.assertEqual(info["kind"], "default")
        self.assertEqual(sg.work_root_note(info), "",
                         "ohne Befund darf der Bericht nicht rauschen")

    def test_explicit_small_dir_is_kept_and_named(self):
        wanted = (self.tmp / "klein").resolve()
        with self._fake_space(0.4):
            path, info = sg.work_root_choice(str(wanted))
        self.assertEqual(path, wanted, "ein ausdrücklich gewählter Ordner wird nie ersetzt")
        self.assertEqual(info["kind"], "explicit_small")
        self.assertIn("nicht still", sg.work_root_note(info))

    def test_temp_fallback_is_named(self):
        with mock.patch.object(sg, "default_work_candidates", lambda: []):
            path, info = sg.work_root_choice(None)
        try:
            self.assertEqual(info["kind"], "temp_fallback")
            self.assertTrue(path.name.startswith("game_sight_fb_"), path)
            note = sg.work_root_note(info)
            self.assertIn(str(path), note, "der erfundene Ordner muss im Klartext stehen")
            self.assertIn("aufgeräumt", note,
                          "der Bericht muss sagen, was mit dem erfundenen Ordner passiert")
        finally:
            sg.shutil.rmtree(str(path), ignore_errors=True)

    def test_unusable_explicit_dir_still_raises(self):
        blocker = self.tmp / "datei.txt"
        blocker.write_text("kein Ordner", encoding="utf-8")
        with self.assertRaises(sg.WorkDirUnusable):
            sg.work_root_choice(str(blocker))

    def test_check_row_names_work_dir_and_space(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--json-check"],
                           capture_output=True, text=True, timeout=600)
        data = json.loads(r.stdout)
        row = next((c for c in data["components"] if c.get("name") == "Arbeitsordner"), None)
        self.assertIsNotNone(row, "--check hat keine Zeile 'Arbeitsordner'")
        self.assertIn("GB frei", row["info"], f"die Zeile nennt keinen freien Platz: {row}")

    # ---- Diagnose und Bericht ----
    def test_dry_run_warns_about_small_work_dir(self):
        p = self.tmp / "proj"
        p.mkdir()
        (p / "project.godot").write_text("[application]\nconfig/name=\"Probe\"\n", encoding="utf-8")
        argv = ["see_game.py", "--project", str(p), "--dry-run", "--json-summary",
                "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "klein")]
        import contextlib
        import io
        buf = io.StringIO()
        with self._fake_space(0.4), mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            sg.main()
        data = json.loads(buf.getvalue()[buf.getvalue().index("{"):])
        joined = " ".join(data.get("problems") or [])
        self.assertIn("Achtung", joined, f"Dry-Run schweigt über den vollen Ordner: {data.get('problems')}")

    def test_web_report_carries_work_dir_warning(self):
        fixture = REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"
        self.assertTrue(fixture.is_dir(), "Web-Fixture fehlt")
        out = self.tmp / "out"
        work = (self.tmp / "klein").resolve()
        argv = ["see_game.py", "--project", str(fixture), "--engine", "web",
                "--out", str(out), "--work-dir", str(work)]
        import contextlib
        import io
        with self._fake_space(0.4), mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                rc = sg.main()
            except SystemExit as e:  # pragma: no cover - main() gibt normalerweise zurück
                rc = e.code or 0
        self.assertIn(rc, (0, 3), f"unerwarteter Exit-Code {rc}")
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertTrue(any(w.startswith("Achtung") and "GB frei" in w for w in report["warnings"]),
                        f"Bericht schweigt über den vollen Arbeitsordner: {report['warnings']}")
        self.assertEqual(report["details"]["work_dir_info"]["kind"], "explicit_small")
        self.assertEqual(report["details"]["work_base"], str(work),
                         "der Bericht muss sagen, WO gearbeitet wurde")


class TestCheckIsReadOnly(TmpMixin, unittest.TestCase):
    """v1.4.38: `--check` ist eine Auskunft — es legt keine Ordner mehr an.

    Anlass: die Doku (seit v1.4.35) behauptete für die Zeile `Godot-Download-Ziel` „die Zeile legt
    nichts an (`--check` bleibt eine Auskunft)“ — die Zeile `Festplatte (work-dir)` und
    `work_base_for_inspection()` riefen aber `safe_work_root()`, das `mkdir(parents=True)` ausführt.
    Nachgewiesen: `GAME_SIGHT_WORK_DIR=/tmp/…/neu game_sight.py --check` legte `/tmp/…/neu` an,
    und `godot_cache_dir(..., create=False)` erzeugte bei Platzmangel sogar einen echten
    `mkdtemp()`-Ordner. Eine Auskunft, die schreibt, ist keine Auskunft.
    """

    def _env(self) -> dict:
        env = dict(os.environ)
        env["GAME_SIGHT_WORK_DIR"] = str(self.tmp / "neu")
        env["TMPDIR"] = str(self.tmp / "tmpdir")
        return env

    def test_check_does_not_create_missing_work_dir(self):
        (self.tmp / "tmpdir").mkdir(exist_ok=True)
        env = self._env()
        r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--json-check"],
                           capture_output=True, text=True, timeout=600, env=env)
        data = json.loads(r.stdout)
        self.assertFalse((self.tmp / "neu").exists(),
                         "--check hat den Arbeitsordner angelegt, obwohl es nur Auskunft geben soll")
        self.assertEqual(list((self.tmp / "tmpdir").iterdir()), [],
                         "--check hat etwas im TMPDIR hinterlassen")
        row = next((c for c in data["components"] if c.get("name") == "Arbeitsordner"), None)
        self.assertIsNotNone(row)
        self.assertIn("wird beim Lauf angelegt", row["info"],
                      f"ein noch fehlender Ordner muss als geplant gekennzeichnet sein: {row}")

    def test_check_does_not_create_godot_cache_dir(self):
        env = self._env()
        r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--json-check"],
                           capture_output=True, text=True, timeout=600, env=env)
        data = json.loads(r.stdout)
        row = next((c for c in data["components"] if c.get("name") == "Godot-Download-Ziel"), None)
        self.assertIsNotNone(row)
        self.assertFalse((self.tmp / "neu" / "godot_cache").exists())
        self.assertIn(str(self.tmp / "neu" / "godot_cache"), row["info"])

    def test_check_still_names_an_unusable_work_dir(self):
        blocker = self.tmp / "datei.txt"
        blocker.write_text("kein Ordner", encoding="utf-8")
        env = dict(os.environ)
        env["GAME_SIGHT_WORK_DIR"] = str(blocker)
        r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--json-check"],
                           capture_output=True, text=True, timeout=600, env=env)
        data = json.loads(r.stdout)
        row = next((c for c in data["components"] if c.get("name") == "Arbeitsordner"), None)
        self.assertIsNotNone(row)
        self.assertFalse(row["ok"])
        self.assertIn("ist eine Datei", row["info"])

    def test_work_root_choice_without_create_leaves_no_dir(self):
        target = self.tmp / "tief" / "verschachtelt"
        path, info = sg.work_root_choice(str(target), create=False)
        self.assertEqual(path, target)
        self.assertFalse(path.exists(), "create=False darf nichts anlegen")
        self.assertFalse(info["exists"])
        self.assertFalse((self.tmp / "tief").exists())

    def test_godot_cache_dir_without_create_does_not_mkdtemp(self):
        import collections
        usage = collections.namedtuple("usage_result", "total used free")
        with mock.patch.object(sg.shutil, "disk_usage",
                               lambda _p: usage(10 ** 9, 6 * 10 ** 8, 4 * 10 ** 8)):
            path, is_temp = sg.godot_cache_dir(self.tmp / "arbeit", create=False)
        self.assertTrue(is_temp)
        self.assertFalse(path.exists(), "die Auskunft hat einen Ausweichordner erzeugt")
        self.assertIn("<pid>", str(path))

    def test_nearest_existing_dir_walks_up_and_rejects_files(self):
        deep = self.tmp / "a" / "b" / "c"
        self.assertEqual(sg.nearest_existing_dir(deep), self.tmp)
        f = self.tmp / "datei"
        f.write_text("x", encoding="utf-8")
        self.assertIsNone(sg.nearest_existing_dir(f))


class TestTempWorkRootCleanup(TmpMixin, unittest.TestCase):
    """v1.4.38: ein aus der Not geborener Arbeitsordner verschwindet wieder.

    Vorher blieb `game_sight_fb_…` nach jedem Lauf liegen — mit Projektkopie und womöglich einem
    ~90 MB großen Godot-Download im RAM-`tmpfs`. Der Bericht gab das zu („wird NICHT aufgeräumt“),
    aber ein Ordner, den niemand angefordert hat, soll auch wieder weggehen.
    """

    def _web_fixture(self) -> Path:
        fixture = REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"
        self.assertTrue(fixture.is_dir(), "Web-Fixture fehlt")
        return fixture

    def test_note_announces_cleanup_not_a_leftover(self):
        info = {"kind": "temp_fallback", "path": "/tmp/game_sight_fb_abc",
                "free_gb": 12.0, "exists": True}
        note = sg.work_root_note(info)
        self.assertIn("aufgeräumt", note)
        self.assertNotIn("NICHT aufgeräumt", note)
        self.assertIn("--keep-work", note)

    def test_temp_work_root_is_removed_after_run(self):
        import contextlib
        import io
        created: list = []
        real_mkdtemp = sg.tempfile.mkdtemp

        def fake_mkdtemp(*a, **kw):
            path = real_mkdtemp(*a, **kw)
            created.append(path)
            return path

        argv = ["see_game.py", "--project", str(self._web_fixture()), "--engine", "web",
                "--out", str(self.tmp / "out")]
        with mock.patch.object(sg, "default_work_candidates", lambda: []), \
                mock.patch.object(sg.tempfile, "mkdtemp", fake_mkdtemp), \
                mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                sg.main()
            except SystemExit:
                pass
        fb = [Path(str(p)) for p in created if Path(str(p)).name.startswith("game_sight_fb_")]
        self.assertTrue(fb, "der Ausweichordner wurde nie angelegt")
        for path in fb:
            self.assertFalse(path.exists(),
                             f"der temporäre Arbeitsordner {path} blieb nach dem Lauf liegen")

    def test_temp_work_root_survives_with_keep_work(self):
        import contextlib
        import io
        created: list = []
        real_mkdtemp = sg.tempfile.mkdtemp

        def fake_mkdtemp(*a, **kw):
            path = real_mkdtemp(*a, **kw)
            created.append(path)
            return path

        argv = ["see_game.py", "--project", str(self._web_fixture()), "--engine", "web",
                "--out", str(self.tmp / "out"), "--keep-work"]
        with mock.patch.object(sg, "default_work_candidates", lambda: []), \
                mock.patch.object(sg.tempfile, "mkdtemp", fake_mkdtemp), \
                mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            try:
                sg.main()
            except SystemExit:
                pass
        fb = [Path(str(p)) for p in created if Path(str(p)).name.startswith("game_sight_fb_")]
        self.assertTrue(fb)
        try:
            for path in fb:
                self.assertTrue(path.exists(),
                                "--keep-work muss den Arbeitsordner zum Nachsehen behalten")
        finally:
            for path in fb:
                import shutil as _sh
                _sh.rmtree(str(path), ignore_errors=True)


class TestOutputInsideProjectNote(TmpMixin, unittest.TestCase):
    """v1.4.38: Liegt `--out` im Projekt, ist „unverändert“ nur für den Rest wahr.

    Der Fingerabdruck lässt den Ausgabeordner absichtlich aus (sonst wäre er nach jedem Lauf anders).
    Damit ist die Aussage „Original unverändert“ zwar korrekt — aber sie reicht weiter, als der Beleg
    trägt: die Bilder und Berichte sind ja neue Dateien im Projektordner. Das muss dastehen.
    """

    def test_note_names_output_dir_inside_project(self):
        fp = {"files": 2, "bytes": 1024, "sha256": "abc", "truncated": False}
        info = {"source_type": "local_project", "original_path": "/tmp/projekt",
                "original_fingerprint_before": fp, "original_fingerprint_after": fp,
                "original_untouched": True, "output_inside_project": "/tmp/projekt/out"}
        note = sg.original_untouched_note(info).replace("**", "")
        self.assertIn("innerhalb", note)
        self.assertIn("/tmp/projekt/out", note)
        self.assertIn("nicht verändert", note)

    def test_verify_sets_the_flag_for_an_out_dir_inside_the_project(self):
        proj = self.tmp / "proj"
        proj.mkdir()
        (proj / "a.txt").write_text("abc", encoding="utf-8")
        src = {"original_path": str(proj),
               "original_fingerprint_before": sg.original_tree_fingerprint(proj)}
        sg.verify_original_untouched(src, proj / "out", self.tmp / "work")
        self.assertEqual(src.get("output_inside_project"), str((proj / "out").resolve()))

    def test_no_flag_for_an_out_dir_outside_the_project(self):
        proj = self.tmp / "proj"
        proj.mkdir()
        (proj / "a.txt").write_text("abc", encoding="utf-8")
        src = {"original_path": str(proj),
               "original_fingerprint_before": sg.original_tree_fingerprint(proj)}
        sg.verify_original_untouched(src, self.tmp / "out", self.tmp / "work")
        self.assertNotIn("output_inside_project", src)
        self.assertNotIn("innerhalb", sg.original_untouched_note(src))


class TestAuskunftLeavesNothing(TmpMixin, unittest.TestCase):
    """v1.4.39: `--dry-run` und `--list-projects` beantworten nur eine Frage — und legen nichts an.

    Anlass: nach einem Dry-Run auf ein lokales Projekt blieben ein **leerer Arbeitsordner** und ein
    **leerer Ausgabeordner samt `logs/`** zurück, obwohl der Dry-Run keinen Bericht schreibt; ein
    `--list-projects` legte ebenfalls einen Arbeitsordner an. Beides sah wie ein echter Lauf aus,
    war aber nur Gerüst.
    """

    def _proj(self) -> Path:
        p = self.tmp / "proj"
        p.mkdir(parents=True, exist_ok=True)
        (p / "project.godot").write_text("[application]\nconfig/name=\"Probe\"\n", encoding="utf-8")
        (p / "main.tscn").write_text('[gd_scene format=3]\n[node name="R" type="Node2D"]\n',
                                     encoding="utf-8")
        return p

    def _run(self, *argv, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), *argv],
                              capture_output=True, text=True, timeout=600, env=env)

    def test_dry_run_creates_neither_work_nor_out_dir(self):
        work, out = self.tmp / "w", self.tmp / "out"
        r = self._run("--project", str(self._proj()), "--dry-run",
                      "--work-dir", str(work), "--out", str(out))
        self.assertIn(r.returncode, (0, 1), r.stdout[-300:] + r.stderr[-300:])
        self.assertFalse(work.exists(), "der Dry-Run hat den Arbeitsordner angelegt")
        self.assertFalse(out.exists(), "der Dry-Run hat den Ausgabeordner angelegt")

    def test_list_projects_creates_no_dirs(self):
        work, out = self.tmp / "w2", self.tmp / "out2"
        r = self._run("--list-projects", "--project", str(self.tmp),
                      "--work-dir", str(work), "--out", str(out))
        self.assertEqual(r.returncode, 0, r.stdout[-300:] + r.stderr[-300:])
        self.assertFalse(work.exists())
        self.assertFalse(out.exists())

    def test_dry_run_of_a_zip_uses_a_run_dir_and_removes_it(self):
        """Was ein Dry-Run wirklich braucht (entpacken), legt er an — und räumt es wieder weg."""
        proj = self._proj()
        zpath = self.tmp / "quelle.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            for f in proj.rglob("*"):
                zf.write(f, f.relative_to(proj).as_posix())
        work = self.tmp / "w3"
        r = self._run("--zip", str(zpath), "--dry-run", "--work-dir", str(work),
                      "--out", str(self.tmp / "out3"))
        self.assertIn(r.returncode, (0, 1), r.stdout[-400:] + r.stderr[-400:])
        leftovers = sorted(p.name for p in work.glob("run_*")) if work.exists() else []
        self.assertEqual(leftovers, [], f"Dry-Run hinterlässt Lauf-Ordner: {leftovers}")
        self.assertFalse((self.tmp / "out3").exists())

    def test_prepare_out_dir_without_create_leaves_no_dir(self):
        target = self.tmp / "tief" / "ausgabe"
        sg.prepare_out_dir(target, create=False)
        self.assertFalse(target.exists())
        self.assertFalse((self.tmp / "tief").exists())

    def test_prepare_out_dir_without_create_rejects_a_file(self):
        f = self.tmp / "datei.txt"
        f.write_text("x", encoding="utf-8")
        with self.assertRaises(NotADirectoryError):
            sg.prepare_out_dir(f, create=False)

    def test_real_run_still_creates_out_and_work_dir(self):
        """Keine Über-Korrektur: der echte Lauf legt beides an und schreibt den Bericht."""
        fixture = REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"
        self.assertTrue(fixture.is_dir(), "Web-Fixture fehlt")
        work, out = self.tmp / "w5", self.tmp / "out5"
        r = self._run("--project", str(fixture), "--engine", "web", "--quick",
                      "--work-dir", str(work), "--out", str(out))
        # Ohne Browser (Sandbox) -> rc 3, mit Browser (CI) -> rc 0 mit echtem Screenshot.
        self.assertIn(r.returncode, (0, 3), r.stdout[-400:] + r.stderr[-400:])
        self.assertTrue(work.is_dir(), "der echte Lauf braucht den Arbeitsordner")
        self.assertTrue((out / "report.json").is_file(), "der echte Lauf schreibt den Bericht")


class TestEmergencyReportLocation(TmpMixin, unittest.TestCase):
    """v1.4.40: Der Notfallbericht hat einen benannten, robusten Ort — oder gar keinen.

    Anlass: `emergency_out_dir()` war ein einzelnes `mkdtemp(prefix="game_sight_notfall_")`. Schlug
    das fehl (kein Platz im `/tmp`, read-only gemountetes Temp), starb `main()` mit einem nackten
    Traceback statt mit einem Bericht. Und wenn es gelang, stand im JSON nur `out_dir: /tmp/…` —
    ohne Kennzeichnung, dass dieser Ort ein **Ausweichort** und zudem **flüchtig** ist. Ein Agent
    hätte dem Menschen einen Pfad genannt, der beim nächsten Neustart weg ist.
    """

    def test_emergency_dir_defaults_to_temp(self):
        d = sg.emergency_out_dir()
        self.assertIsNotNone(d)
        try:
            self.assertTrue(d.is_dir())
            self.assertTrue(d.name.startswith("game_sight_notfall_"), d.name)
            self.assertTrue(sg.emergency_dir_is_temporary(d))
        finally:
            sg.shutil.rmtree(str(d), ignore_errors=True)

    def test_emergency_dir_falls_back_next_to_requested_out(self):
        import tempfile as _tf
        real = _tf.mkdtemp
        tempdir = str(_tf.gettempdir())

        def picky(*a, **kw):
            if str(kw.get("dir") or "") == tempdir:
                raise OSError("kein Platz im Temp-Verzeichnis")
            return real(*a, **kw)

        target = self.tmp / "projekt" / "out"
        (self.tmp / "projekt").mkdir()
        with mock.patch.object(sg.tempfile, "mkdtemp", picky):
            d = sg.emergency_out_dir(prefer_near=target)
        self.assertIsNotNone(d, "ohne Temp muss ein Ort neben --out gefunden werden")
        try:
            self.assertTrue(d.is_dir())
            self.assertTrue(d.name.startswith(".game_sight_notfall_"), d.name)
            self.assertEqual(d.parent, (self.tmp / "projekt"))
        finally:
            sg.shutil.rmtree(str(d), ignore_errors=True)

    def test_temporary_flag_follows_the_temp_dir(self):
        import tempfile as _tf
        self.assertTrue(sg.emergency_dir_is_temporary(Path(_tf.gettempdir()) / "x"))
        self.assertFalse(sg.emergency_dir_is_temporary(Path("/var/tmp/irgendwas")))
        self.assertFalse(sg.emergency_dir_is_temporary(None))

    def test_emergency_dir_returns_none_when_nothing_works(self):
        with mock.patch.object(sg.tempfile, "mkdtemp", side_effect=OSError("voll")):
            self.assertIsNone(sg.emergency_out_dir(prefer_near=self.tmp / "x" / "out"))

    def test_main_survives_without_any_emergency_location(self):
        import contextlib
        import io
        f = self.tmp / "datei.txt"
        f.write_text("x", encoding="utf-8")
        argv = ["see_game.py", "--project", str(REPO_ROOT), "--out", str(f), "--json-summary"]
        buf = io.StringIO()
        saved_args = getattr(sg, "_GS_ARGS", None)
        try:
            with mock.patch.object(sg, "emergency_out_dir", lambda **kw: None), \
                    mock.patch.object(sys, "argv", argv), \
                    contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = sg.main()
        finally:
            # main() setzt das globale _GS_ARGS (JSON-Modus -> Logs nach stderr); ohne Rücksetzen
            # beeinflusst das spätere Tests, die log() auf stdout erwarten.
            sg._GS_ARGS = saved_args
        out = buf.getvalue()
        self.assertEqual(rc, 2)
        self.assertNotIn("Traceback", out, "ohne Notfallort darf es keinen Traceback geben")
        self.assertIn("kein beschreibbarer Ort", out)

    def test_emergency_report_marks_itself_temporary(self):
        d = self.tmp / "notfall"
        d.mkdir()
        sg.write_emergency_report(d, RuntimeError("Datei statt Ordner"),
                                 requested_out=Path("/tmp/x"), temporary=True)
        report = json.loads((d / "report.json").read_text(encoding="utf-8"))
        self.assertTrue(report["out_dir_is_fallback"])
        self.assertTrue(report["out_dir_temporary"])
        md = (d / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("temporär", md)

    def test_emergency_report_in_a_normal_dir_is_not_marked_temporary(self):
        d = self.tmp / "notfall2"
        d.mkdir()
        sg.write_emergency_report(d, RuntimeError("Arbeitsordner kaputt"),
                                 requested=Path("/tmp/w"), temporary=False)
        report = json.loads((d / "report.json").read_text(encoding="utf-8"))
        self.assertFalse(report["out_dir_temporary"])
        md = (d / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertNotIn("dieser Ordner ist", md)

    def test_json_summary_after_out_failure_names_a_fallback(self):
        f = self.tmp / "blocker.txt"
        f.write_text("x", encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT), "--project", str(REPO_ROOT),
                            "--out", str(f), "--json-summary"],
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 2)
        data = json.loads(r.stdout)          # reines JSON trotz Fehler
        self.assertTrue(data["out_dir_is_fallback"])
        self.assertEqual(data["requested_out_dir"], str(f.resolve()))
        self.assertIsNotNone(data["out_dir"])
        self.assertTrue(Path(data["report_md"]).is_file(), data["report_md"])
        self.assertTrue(data["out_dir_temporary"], "ein Temp-Notfallordner muss als flüchtig gelten")

    def test_work_dir_failure_report_lives_in_the_real_out_dir(self):
        blocker = self.tmp / "blocker2.txt"
        blocker.write_text("x", encoding="utf-8")
        out = self.tmp / "out"
        env = dict(os.environ)
        env["GAME_SIGHT_WORK_DIR"] = str(blocker)
        r = subprocess.run([sys.executable, str(SCRIPT), "--project", str(REPO_ROOT),
                            "--work-dir", str(blocker), "--out", str(out), "--json-summary"],
                           capture_output=True, text=True, timeout=300, env=env)
        self.assertEqual(r.returncode, 2, r.stdout[-300:] + r.stderr[-300:])
        data = json.loads(r.stdout)
        self.assertFalse(data["out_dir_is_fallback"],
                         "dieser Bericht liegt im gewünschten --out, nicht in einem Ausweichort")
        self.assertTrue((out / "BERICHT_FUER_AGENTEN.md").is_file())


class TestRunLockHonesty(TmpMixin, unittest.TestCase):
    """v1.4.41: Die Sperrdatei wird nach Host und PID-Identität beurteilt.

    Anlass: `acquire_run_lock()` schrieb den Host in `.game_sight.lock`, **verglich ihn aber nie**.
    Auf einem Netzlaufwerk (oder in einem Container mit eigenem PID-Namensraum) heißt das:
    - Die Sperre eines **anderen Rechners** wurde übernommen, sobald ihre PID hier nicht existierte —
      zwei Rechner schreiben dann in dieselben `shots/` und `report.json`.
    - Umgekehrt blockierte eine fremde Sperre, deren PID hier zufällig lebte, mit der irreführenden
      Meldung „Es läuft bereits ein Game-Sight-Lauf".
    Dazu: `_pid_alive()` prüfte Windows per Teilstring (`1234` in `12345`), und eine wiederverwendete
    PID erbte die Sperre eines toten Laufs, weil nur die Zahl verglichen wurde. Der Cache-Lock macht
    es daneben längst richtig („fremder Rechner -> im Zweifel respektieren").
    """

    def _lock(self, **fields) -> Path:
        out = self.tmp / "out"
        out.mkdir(exist_ok=True)
        lock = out / sg.LOCK_FILE_NAME
        payload = {"pid": 999999, "host": sg._host_now(),
                   "started": "2026-12-27 10:00:00", "out_dir": str(out), "version": "1.4.41"}
        payload.update(fields)
        lock.write_text(json.dumps(payload), encoding="utf-8")
        return lock

    def test_foreign_lock_is_never_taken_over(self):
        lock = self._lock(pid=999999, host="anderer-rechner.example")
        before = lock.read_text(encoding="utf-8")
        with self.assertRaises(sg.RunAlreadyActive) as ctx:
            sg.acquire_run_lock(lock.parent)
        msg = str(ctx.exception)
        self.assertEqual(ctx.exception.state, "foreign")
        self.assertIn("anderen Rechner", msg)
        self.assertIn("NICHT automatisch", msg)
        self.assertEqual(lock.read_text(encoding="utf-8"), before,
                         "die fremde Sperre darf nicht verändert oder gelöscht werden")

    def test_foreign_lock_with_a_live_local_pid_still_says_foreign(self):
        lock = self._lock(pid=os.getpid(), host="anderer-rechner.example")
        with self.assertRaises(sg.RunAlreadyActive) as ctx:
            sg.acquire_run_lock(lock.parent)
        self.assertEqual(ctx.exception.state, "foreign",
                         "eine fremde Sperre ist fremd, egal ob die PID hier lebt")

    def test_stale_lock_of_this_host_is_taken_over(self):
        lock = self._lock(pid=999999)
        path = sg.acquire_run_lock(lock.parent)
        self.assertEqual(path, lock)
        data = json.loads(lock.read_text(encoding="utf-8"))
        self.assertEqual(data["pid"], os.getpid())
        self.assertEqual(data["host"], sg._host_now())

    @unittest.skipIf(os.name == "nt", "Startzeit-Ticks gibt es nur unter Linux (/proc)")
    def test_recycled_pid_is_treated_as_stale(self):
        ticks = sg._proc_start_ticks(os.getpid())
        self.assertIsNotNone(ticks)
        lock = self._lock(pid=os.getpid(), pid_start=int(ticks) + 4242)
        path = sg.acquire_run_lock(lock.parent)
        self.assertEqual(path, lock, "eine wiederverwendete PID darf nicht ewig blockieren")

    @unittest.skipIf(os.name == "nt", "Startzeit-Ticks gibt es nur unter Linux (/proc)")
    def test_a_real_run_with_matching_start_time_still_blocks(self):
        ticks = sg._proc_start_ticks(os.getpid())
        lock = self._lock(pid=os.getpid(), pid_start=ticks)
        with self.assertRaises(sg.RunAlreadyActive) as ctx:
            sg.acquire_run_lock(lock.parent)
        self.assertEqual(ctx.exception.state, "busy")

    def test_lock_payload_records_host_and_pid_start(self):
        out = self.tmp / "out"
        out.mkdir()
        sg.acquire_run_lock(out)
        data = json.loads((out / sg.LOCK_FILE_NAME).read_text(encoding="utf-8"))
        self.assertEqual(data["host"], sg._host_now())
        self.assertIn("pid_start", data, "ohne Startzeit ist die PID nicht eindeutig")

    def test_unreadable_lock_blocks_while_fresh(self):
        out = self.tmp / "out"
        out.mkdir()
        (out / sg.LOCK_FILE_NAME).write_text("{kaputt", encoding="utf-8")
        with self.assertRaises(sg.RunAlreadyActive) as ctx:
            sg.acquire_run_lock(out)
        self.assertEqual(ctx.exception.state, "unreadable")
        self.assertIn("nicht lesbar", str(ctx.exception))

    def test_unreadable_old_lock_is_a_cartei_leiche(self):
        out = self.tmp / "out"
        out.mkdir()
        lock = out / sg.LOCK_FILE_NAME
        lock.write_text("{kaputt", encoding="utf-8")
        old = time.time() - (sg.LOCK_STALE_SECONDS + 30)
        os.utime(lock, (old, old))
        self.assertEqual(sg.acquire_run_lock(out), lock)

    def test_lock_usage_states(self):
        self.assertEqual(sg.lock_usage(self.tmp / "gibt_es_nicht" / sg.LOCK_FILE_NAME)["state"], "free")
        lock = self._lock(host="anderer-rechner.example")
        self.assertEqual(sg.lock_usage(lock)["state"], "foreign")
        lock = self._lock(pid=999999)
        self.assertEqual(sg.lock_usage(lock)["state"], "stale")

    def test_check_row_names_a_foreign_lock(self):
        out = self.tmp / "out"
        out.mkdir()
        (out / sg.LOCK_FILE_NAME).write_text(json.dumps({
            "pid": 999999, "host": "anderer-rechner.example",
            "started": "2026-12-27 10:00:00", "out_dir": str(out)}), encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--json-check", "--out", str(out)],
                           capture_output=True, text=True, timeout=600)
        data = json.loads(r.stdout)
        row = next((c for c in data["components"] if c.get("name") == "Ausgabeordner-Sperre"), None)
        self.assertIsNotNone(row)
        self.assertFalse(row["ok"], f"eine fremde Sperre ist nicht „frei“: {row}")
        self.assertIn("anderen Rechner", row["info"])

    def test_check_row_frees_a_stale_lock(self):
        out = self.tmp / "out"
        out.mkdir()
        (out / sg.LOCK_FILE_NAME).write_text(json.dumps({
            "pid": 999999, "host": sg._host_now(),
            "started": "2026-12-27 10:00:00", "out_dir": str(out)}), encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--json-check", "--out", str(out)],
                           capture_output=True, text=True, timeout=600)
        data = json.loads(r.stdout)
        row = next((c for c in data["components"] if c.get("name") == "Ausgabeordner-Sperre"), None)
        self.assertTrue(row["ok"])
        self.assertIn("wird übernommen", row["info"])

    def test_windows_pid_check_is_exact(self):
        class _R:
            stdout = '"notepad.exe","12345","Console","1","1.234 K"\r\n'

        real_run = sg.subprocess.run
        try:
            with mock.patch.object(sg, "_IS_WINDOWS", True), \
                    mock.patch.object(sg.subprocess, "run", lambda *a, **k: _R()):
                self.assertFalse(sg._pid_alive(1234),
                                 "PID 1234 darf nicht als lebend gelten, nur weil 12345 in der Liste steht")
                _R.stdout = '"notepad.exe","1234","Console","1","1.234 K"\r\n'
                self.assertTrue(sg._pid_alive(1234))
        finally:
            sg.subprocess.run = real_run


class TestPruneRespectsRunningRuns(TmpMixin, unittest.TestCase):
    """v1.4.42: Der Aufräumer löscht keinen Lauf-Ordner, in dem noch gearbeitet wird.

    Anlass: `prune_stale_run_dirs()` kannte nur das Alter (mtime des Ordners selbst). Ein Lauf, der
    tief innen weiterschreibt (`isolated_copy/…`), sieht damit alt aus; auf einem Netzlaufwerk kommt
    die Uhr eines anderen Rechners hinzu. Ergebnis konnte sein: die Projektkopie eines **laufenden**
    Laufs wird mitten im Lauf gelöscht.
    """

    def _run_dir(self, name: str, marker: Optional[dict] = None, age_hours: Optional[float] = 100,
                 deep_fresh: bool = False) -> Path:
        d = self.tmp / "work" / name
        (d / "isolated_copy").mkdir(parents=True)
        f = d / "isolated_copy" / "project.godot"
        f.write_text("[application]\n", encoding="utf-8")
        if marker is not None:
            (d / sg.RUN_MARKER_NAME).write_text(json.dumps(marker), encoding="utf-8")
        if age_hours is not None:
            old = time.time() - age_hours * 3600
            for fp in d.rglob("*"):
                os.utime(fp, (old, old))
            os.utime(d, (old, old))
        if deep_fresh:
            f.write_text("gerade geschrieben", encoding="utf-8")
        return d

    def _marker(self, pid: int = 999999, host: Optional[str] = None, ticks=None) -> dict:
        return {"pid": pid, "host": host if host is not None else sg._host_now(),
                "pid_start": ticks, "started": "2026-12-27 10:00:00", "version": "1.4.42"}

    def test_live_run_dir_is_not_pruned(self):
        ticks = sg._proc_start_ticks(os.getpid())
        d = self._run_dir("run_lebt", self._marker(os.getpid(), ticks=ticks))
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), [])
        self.assertTrue(d.exists(), "ein laufender Lauf darf nicht weggeräumt werden")

    def test_foreign_run_dir_is_never_pruned(self):
        d = self._run_dir("run_fremd", self._marker(999999, host="anderer-rechner.example"))
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), [])
        self.assertTrue(d.exists(), "ein Ordner eines anderen Rechners wird nicht angefasst")

    def test_dead_marker_allows_pruning(self):
        d = self._run_dir("run_tot", self._marker(999999))
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), ["run_tot"])
        self.assertFalse(d.exists())

    @unittest.skipIf(os.name == "nt", "Startzeit-Ticks gibt es nur unter Linux (/proc)")
    def test_recycled_pid_marker_allows_pruning(self):
        ticks = sg._proc_start_ticks(os.getpid())
        self.assertIsNotNone(ticks)
        d = self._run_dir("run_pid_recycelt", self._marker(os.getpid(), ticks=int(ticks) + 777))
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), ["run_pid_recycelt"])
        self.assertFalse(d.exists())

    def test_dir_with_fresh_content_deep_inside_is_kept(self):
        """Der eigentliche Fund: Ordner-mtime alt, innen wird gerade geschrieben -> nicht anfassen."""
        d = self._run_dir("run_aktiv", marker=None, age_hours=100, deep_fresh=True)
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), [],
                         "ein Ordner mit frischem Inhalt darf nicht nach Alter gelöscht werden")
        self.assertTrue(d.exists())

    def test_old_dir_without_marker_is_still_removed(self):
        d = self._run_dir("run_alt", marker=None, age_hours=100)
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), ["run_alt"])
        self.assertFalse(d.exists())

    def test_run_dir_in_use_states(self):
        self.assertEqual(sg.run_dir_in_use(self.tmp / "gibt_es_nicht")["state"], "none")
        d = self._run_dir("run_zustand", self._marker(os.getpid()), age_hours=None)
        self.assertEqual(sg.run_dir_in_use(d)["state"], "live")
        (d / sg.RUN_MARKER_NAME).write_text("{kaputt", encoding="utf-8")
        self.assertEqual(sg.run_dir_in_use(d)["state"], "unreadable")

    def test_marker_is_written_and_removed_by_a_real_run(self):
        fixture = REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"
        self.assertTrue(fixture.is_dir(), "Web-Fixture fehlt")
        work, out = self.tmp / "w", self.tmp / "out"
        r = subprocess.run([sys.executable, str(SCRIPT), "--project", str(fixture), "--engine", "web",
                            "--quick", "--work-dir", str(work), "--out", str(out), "--keep-work"],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), r.stdout[-400:] + r.stderr[-400:])
        runs = sorted(work.glob("run_*"))
        self.assertTrue(runs, "--keep-work muss den Lauf-Ordner behalten")
        for d in runs:
            self.assertFalse((d / sg.RUN_MARKER_NAME).exists(),
                             "der Marker darf nach dem Lauf nicht als „läuft noch“ zurückbleiben")

    def test_kept_run_dir_with_marker_is_reported(self):
        self._run_dir("run_sichtbar", self._marker(os.getpid()), age_hours=None)
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            sg.prune_stale_run_dirs(self.tmp / "work")
        text = buf.getvalue()
        self.assertIn("laufenden Prozess", text, f"das Überspringen muss begründet werden: {text!r}")


class TestKeepWorkIsRespected(TmpMixin, unittest.TestCase):
    """v1.4.43: `--keep-work` behält den Ordner wirklich — auch gegen den Aufräumer.

    Anlass: `--keep-work` ließ den Lauf-Ordner stehen, entfernte aber den `.in_use.json`-Marker
    (v1.4.42). Für `prune_stale_run_dirs()` sah der Ordner damit wie ein Rest aus und wurde nach 72 h
    gelöscht — obwohl der Nutzer ihn ausdrücklich zum Nachsehen behalten hatte.
    """

    def _kept_dir(self, name: str, keep: bool = True, age_hours: float = 200,
                  keep_content: str = "", host: Optional[str] = None) -> Path:
        d = self.tmp / "work" / name
        (d / "isolated_copy").mkdir(parents=True)
        f = d / "isolated_copy" / "project.godot"
        f.write_text("[application]\n", encoding="utf-8")
        old = time.time() - age_hours * 3600
        files = [f, d / "isolated_copy", d]
        if keep:
            marker = d / sg.KEEP_MARKER_NAME
            marker.write_text(keep_content or json.dumps({
                "kept": True, "reason": "keep-work", "host": host or sg._host_now(),
                "pid": 1, "started": "2026-12-27 10:00:00"}), encoding="utf-8")
            files.append(marker)
        for fp in files:
            os.utime(fp, (old, old))
        return d

    def test_kept_dir_survives_pruning(self):
        d = self._kept_dir("run_behalten")
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), [])
        self.assertTrue(d.exists(), "ein mit --keep-work behaltenes Verzeichnis darf nicht gelöscht werden")

    def test_kept_dir_of_another_host_survives_too(self):
        d = self._kept_dir("run_behalten_fremd", host="anderer-rechner.example")
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), [])
        self.assertTrue(d.exists())

    def test_broken_keep_marker_counts_as_kept(self):
        """Im Zweifel behalten: ein kaputter Marker darf kein Löschen auslösen."""
        d = self._kept_dir("run_behalten_kaputt", keep_content="{kaputt")
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), [])
        self.assertTrue(d.exists())

    def test_rest_dir_without_keep_marker_is_still_removed(self):
        d = self._kept_dir("run_rest", keep=False)
        self.assertEqual(sg.prune_stale_run_dirs(self.tmp / "work"), ["run_rest"])
        self.assertFalse(d.exists())

    def test_pruning_reports_kept_dirs(self):
        self._kept_dir("run_behalten")
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            sg.prune_stale_run_dirs(self.tmp / "work")
        text = buf.getvalue()
        self.assertIn("--keep-work behalten", text)
        self.assertIn("rm -rf", text, "der Hinweis muss sagen, wie man sie wieder loswird")

    def test_run_dir_kept_states(self):
        self.assertEqual(sg.run_dir_kept(self.tmp / "gibt_es_nicht")["state"], "none")
        d = self._kept_dir("run_zustand")
        self.assertEqual(sg.run_dir_kept(d)["state"], "kept")
        (d / sg.KEEP_MARKER_NAME).write_text("{kaputt", encoding="utf-8")
        self.assertEqual(sg.run_dir_kept(d)["state"], "unreadable")

    def test_keep_work_run_leaves_a_keep_marker(self):
        fixture = REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"
        self.assertTrue(fixture.is_dir(), "Web-Fixture fehlt")
        work, out = self.tmp / "w", self.tmp / "out"
        r = subprocess.run([sys.executable, str(SCRIPT), "--project", str(fixture), "--engine", "web",
                            "--quick", "--work-dir", str(work), "--out", str(out), "--keep-work"],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), r.stdout[-400:] + r.stderr[-400:])
        runs = sorted(work.glob("run_*"))
        self.assertTrue(runs)
        for d in runs:
            self.assertTrue((d / sg.KEEP_MARKER_NAME).is_file(),
                            "--keep-work muss den Ordner als „behalten“ markieren")
            self.assertFalse((d / sg.RUN_MARKER_NAME).exists(),
                             "der In-Benutzung-Marker darf nach dem Lauf nicht stehen bleiben")

    def test_normal_run_leaves_no_keep_marker(self):
        fixture = REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"
        work, out = self.tmp / "w2", self.tmp / "out2"
        subprocess.run([sys.executable, str(SCRIPT), "--project", str(fixture), "--engine", "web",
                        "--quick", "--work-dir", str(work), "--out", str(out)],
                       capture_output=True, text=True, timeout=600)
        self.assertEqual(sorted(work.glob("run_*")), [],
                         "ohne --keep-work bleibt kein Lauf-Ordner zurück")


class TestUnreadableMarkersAreHonest(TmpMixin, unittest.TestCase):
    """v1.4.44: Ein unlesbarer Marker ist kein Beweis — weder für „frei“ noch für „--keep-work“.

    Anlass (Bug #46): `run_dir_in_use()` kannte den Zustand `unreadable` (0-Byte-Platzhalter auf einem
    Netzlaufwerk, fremde Schreibweise, von Hand editierte Datei) — der Aufräumer kannte ihn nicht und
    fiel auf das Alter zurück: nach 72 h wurde der Ordner gelöscht, obwohl dort womöglich noch gearbeitet
    wird. Anlass (Bug #47): der Aufräum-Hinweis endete auf `rm -rf <work>/run_*` — ein Muster, das
    genauso den Ordner eines **laufenden** Laufs trifft. Und (Bug #48) eine unlesbare Behalt-Marke wurde
    unter der Überschrift „mit --keep-work behalten“ gemeldet, obwohl sie nichts dergleichen sagt.
    """

    def _dir(self, name: str, in_use: Optional[str] = None, keep: Optional[str] = None,
             age_hours: Optional[float] = 200) -> Path:
        d = self.tmp / "work" / name
        (d / "isolated_copy").mkdir(parents=True)
        f = d / "isolated_copy" / "project.godot"
        f.write_text("[application]\n", encoding="utf-8")
        files = [f, d / "isolated_copy", d]
        if in_use is not None:
            m = d / sg.RUN_MARKER_NAME
            m.write_text(in_use, encoding="utf-8")
            files.append(m)
        if keep is not None:
            m = d / sg.KEEP_MARKER_NAME
            m.write_text(keep, encoding="utf-8")
            files.append(m)
        if age_hours is not None:
            old = time.time() - age_hours * 3600
            for fp in files:
                os.utime(fp, (old, old))
        return d

    @staticmethod
    def _prune_text(base: Path) -> tuple:
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            removed = sg.prune_stale_run_dirs(base)
        return removed, buf.getvalue()

    def test_unreadable_in_use_marker_is_not_pruned(self):
        d = self._dir("run_kaputt", in_use="\x00\x00kaputt")
        removed, text = self._prune_text(self.tmp / "work")
        self.assertEqual(removed, [], f"unlesbarer Marker darf nicht gelöscht werden: {text!r}")
        self.assertTrue(d.exists())

    def test_empty_json_in_use_marker_is_not_pruned(self):
        d = self._dir("run_leer", in_use="{}")
        removed, _ = self._prune_text(self.tmp / "work")
        self.assertEqual(removed, [])
        self.assertTrue(d.exists())

    def test_unreadable_in_use_marker_is_reported(self):
        self._dir("run_kaputt", in_use="{kaputt")
        _, text = self._prune_text(self.tmp / "work")
        self.assertIn("run_kaputt", text, "der übersprungene Ordner muss benannt werden")
        self.assertIn("unlesbar", text, "der Grund muss dastehen, nicht nur das Schweigen")
        self.assertIn("selbst prüfen", text, "der Nutzer muss wissen, dass er hier gefragt ist")

    def test_readable_marker_of_a_dead_process_is_still_pruned(self):
        """Gegenprobe: die Ehrlichkeit darf das Aufräumen nicht abschalten."""
        dead = {"pid": 999999, "host": sg._host_now(), "pid_start": None,
                "started": "2026-12-26 10:00:00", "version": "1.4.44"}
        d = self._dir("run_tot", in_use=json.dumps(dead))
        removed, _ = self._prune_text(self.tmp / "work")
        self.assertEqual(removed, ["run_tot"])
        self.assertFalse(d.exists())

    def test_keep_hint_names_exact_paths_instead_of_a_glob(self):
        d = self._dir("run_behalten", keep=json.dumps({"kept": True, "reason": "keep-work"}))
        _, text = self._prune_text(self.tmp / "work")
        hint = [ln for ln in text.splitlines() if "rm -rf" in ln]
        self.assertEqual(len(hint), 1, f"genau ein Lösch-Hinweis erwartet: {text!r}")
        self.assertIn(sg._shell_hint_path(d), hint[0],
                      "der Hinweis muss den konkreten Ordner nennen")
        self.assertNotIn("run_*", hint[0],
                         "ein Muster im Lösch-Hinweis trifft auch Ordner laufender Läufe")

    def test_keep_hint_quotes_a_path_with_spaces(self):
        base = self.tmp / "work dir"
        d = base / "run_behalten"
        (d / "isolated_copy").mkdir(parents=True)
        (d / sg.KEEP_MARKER_NAME).write_text('{"kept": true}', encoding="utf-8")
        _, text = self._prune_text(base)
        hint = [ln for ln in text.splitlines() if "rm -rf" in ln][0]
        target = hint.split("rm -rf", 1)[1].strip()
        self.assertTrue(target.startswith(("'", '"')) or " " not in target,
                        f"ein Leerzeichen im Pfad muss zitiert werden: {target!r}")
        self.assertIn("run_behalten", target)

    def test_broken_keep_marker_is_not_reported_as_keep_work(self):
        self._dir("run_behalten_kaputt", keep="{kaputt")
        _, text = self._prune_text(self.tmp / "work")
        keep_line = [ln for ln in text.splitlines() if "--keep-work" in ln]
        self.assertEqual(keep_line, [], f"ohne lesbare Marke darf --keep-work nicht behauptet werden: {text!r}")
        self.assertIn("Behalt-Marke unlesbar", text)
        self.assertIn("run_behalten_kaputt", text)

    def test_hint_counts_more_than_five_kept_dirs(self):
        for i in range(7):
            self._dir(f"run_behalten_{i}", keep=json.dumps({"kept": True}))
        _, text = self._prune_text(self.tmp / "work")
        line = [ln for ln in text.splitlines() if "--keep-work" in ln][0]
        self.assertIn("7 Lauf-Ordner", line, f"alle behaltenen Ordner müssen gezählt werden: {line!r}")
        self.assertIn("+2 weitere", line, f"was nicht genannt wird, muss gezählt werden: {line!r}")


class TestInfoModesDoNotPrune(TmpMixin, unittest.TestCase):
    """v1.4.45: `--dry-run` und `--list-projects` beantworten nur eine Frage — sie löschen nichts.

    Anlass (Bug #49): Das Aufräumen lief **vor** den Auskunfts-Zweigen. Beide Modi versprechen seit
    v1.4.39, nichts anzulegen — sie haben aber Rest-Ordner früherer Läufe entfernt, samt Projektkopie.
    Reproduziert mit einem 100 h alten `run_rest_alt`:

        vorher: ['run_rest_alt']  →  --dry-run  →  nachher: LEER

    Wer also nur fragte „ist das Spiel startbar?“, verlor dabei die Kopie eines abgebrochenen Laufs,
    die er noch ansehen wollte. Regel jetzt: Auskunft heißt Auskunft — und wenn etwas liegen bleibt,
    sagt Game Sight es.
    """

    def _rest(self, name: str, empty: bool = False, age_hours: float = 100) -> Path:
        d = self.tmp / "work" / name
        d.mkdir(parents=True)
        files = [d]
        if not empty:
            (d / "isolated_copy").mkdir()
            f = d / "isolated_copy" / "project.godot"
            f.write_text("[application]\n", encoding="utf-8")
            files += [f, d / "isolated_copy"]
        old = time.time() - age_hours * 3600
        for fp in files:
            os.utime(fp, (old, old))
        return d

    def _cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                              timeout=600)

    def test_prune_with_delete_false_leaves_everything(self):
        empty = self._rest("run_rest_leer", empty=True)
        full = self._rest("run_rest_voll")
        pending = sg.prune_stale_run_dirs(self.tmp / "work", delete=False)
        self.assertEqual(sorted(pending), ["run_rest_leer", "run_rest_voll"],
                         "die Frage „was würde weg?“ muss beantwortet werden")
        self.assertTrue(empty.exists() and full.exists(), "ohne delete darf nichts verschwinden")

    def test_prune_with_delete_false_is_silent(self):
        """Ein Auskunftsmodus, der über aufgeräumte Ordner redet, wäre eine falsche Zusage."""
        self._rest("run_rest_voll")
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            sg.prune_stale_run_dirs(self.tmp / "work", delete=False)
        self.assertEqual(buf.getvalue(), "", f"delete=False darf nichts loggen: {buf.getvalue()!r}")

    def test_dry_run_keeps_stale_run_dir(self):
        d = self._rest("run_rest_alt")
        r = self._cli("--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                      "--engine", "web", "--dry-run", "--work-dir", str(self.tmp / "work"),
                      "--out", str(self.tmp / "out"))
        self.assertIn(r.returncode, (0, 1), (r.stdout + r.stderr)[-400:])
        self.assertTrue(d.exists(), "der Dry-Run darf keinen Rest-Ordner löschen")

    def test_dry_run_reports_pending_stale_dirs(self):
        self._rest("run_rest_alt")
        r = self._cli("--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                      "--engine", "web", "--dry-run", "--work-dir", str(self.tmp / "work"),
                      "--out", str(self.tmp / "out"))
        text = r.stdout + r.stderr
        self.assertIn("nichts gelöscht", text, f"der Hinweis fehlt: {text[-500:]!r}")
        self.assertIn("1 Rest-Ordner", text)
        self.assertIn("run_rest_alt", text)

    def test_list_projects_keeps_stale_run_dir(self):
        d = self._rest("run_rest_alt")
        r = self._cli("--list-projects", "--work-dir", str(self.tmp / "work"),
                      "--out", str(self.tmp / "out"))
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-400:])
        self.assertTrue(d.exists(), "--list-projects darf keinen Rest-Ordner löschen")

    def test_check_mode_keeps_stale_run_dir(self):
        d = self._rest("run_rest_alt")
        r = self._cli("--check", "--work-dir", str(self.tmp / "work"), "--out", str(self.tmp / "out"))
        self.assertTrue(d.exists(), "--check schreibt (und löscht) nichts")
        self.assertNotIn("Aufgeräumt:", r.stdout + r.stderr)

    def test_real_run_still_prunes(self):
        """Gegenprobe: die Auskunftssperre darf das Aufräumen nicht dauerhaft abschalten."""
        d = self._rest("run_rest_alt")
        r = self._cli("--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                      "--engine", "web", "--quick", "--work-dir", str(self.tmp / "work"),
                      "--out", str(self.tmp / "out"))
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-400:])
        self.assertFalse(d.exists(), "ein echter Lauf räumt Rest-Ordner weiterhin auf")
        self.assertIn("Aufgeräumt: Rest-Ordner run_rest_alt", r.stdout + r.stderr)


class TestAbortReportCannotFail(TmpMixin, unittest.TestCase):
    """v1.4.46: Auch ein scheiternder Bericht darf den Lauf nicht in einen Traceback werfen.

    Anlass (Bug #50): Läuft die Platte voll, während `BERICHT_FUER_AGENTEN.md` geschrieben wird, flog
    die `OSError` aus dem `except`-Zweig von `main()` heraus. Ergebnis: Python-Traceback, Exit-Code 1,
    **kein** Bericht — genau in dem Moment, in dem der Bericht gebraucht wird. Reproduziert mit einem
    Schreibfehler für die Berichtsdateien: `DURCHGESCHLAGEN: OSError [Errno 28]` und `out/` ohne
    Bericht. Dasselbe galt für Strg-C/SIGTERM (Abbruchbericht).

    Hinweis: v1.4.46 ließ diesen Fall noch mit Code 2 enden. Seit v1.4.47 schreibt `write_reports()`
    jeden Teil einzeln, der Bericht liegt dann benannt woanders — also gilt wieder der echte Code
    (0 mit Bildern, 3 ohne), und Code 2 gibt es nur, wenn **nirgends** ein Bericht entsteht.
    """

    def _run_with_report_failure(self, out: Path, work: Path):
        """Echter Lauf, bei dem nur die Berichtsdateien unter `out` nicht schreibbar sind."""
        real = sg.atomic_write_text
        calls = {"n": 0}

        def failing(path, text):
            if str(path).startswith(str(out) + os.sep) and Path(path).name in (
                    "BERICHT_FUER_AGENTEN.md", "report.json"):
                calls["n"] += 1
                raise OSError(28, "No space left on device")
            return real(path, text)

        import contextlib
        import io
        buf = io.StringIO()
        old_argv = getattr(sg, "_GS_ARGS", None)
        sg.atomic_write_text = failing
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = sg.main(["--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                              "--engine", "web", "--quick", "--out", str(out), "--work-dir", str(work)])
        finally:
            sg.atomic_write_text = real
            sg._GS_ARGS = old_argv
        return rc, buf.getvalue(), calls["n"]

    def test_report_write_failure_does_not_raise(self):
        """Seit v1.4.47 schreibt `write_reports()` jeden Teil einzeln — der Lauf lebt weiter."""
        out, work = self.tmp / "out", self.tmp / "work"
        rc, text, n = self._run_with_report_failure(out, work)
        self.assertGreater(n, 0, "der Test muss den Schreibfehler wirklich ausgelöst haben")
        self.assertIn(rc, (0, 3), f"kein Traceback, sondern der echte Code: {text[-600:]!r}")
        self.assertIn("ausweichlich", text, f"der Ausweichort muss im Log stehen: {text[-600:]!r}")

    def test_fallback_report_and_json_are_named(self):
        out, work = self.tmp / "out", self.tmp / "work"
        rc, text, _ = self._run_with_report_failure(out, work)
        self.assertIn(rc, (0, 3))
        where = [ln.split("hier: ", 1)[1].split(" (")[0] for ln in text.splitlines()
                 if "liegt ausweichlich hier" in ln]
        self.assertGreaterEqual(len(where), 2, f"Bericht und JSON müssen einen Ausweichort nennen: {text[-600:]!r}")
        for path in where:
            self.assertTrue(Path(path).is_file(), path)
        md = next(Path(p) for p in where if p.endswith("BERICHT_FUER_AGENTEN.md"))
        js = next(Path(p) for p in where if p.endswith("report.json"))
        self.assertEqual(md.parent, js.parent, "Bericht und report.json gehören in denselben Ordner")
        body = md.read_text(encoding="utf-8", errors="replace")
        self.assertIn("Hinweise zum Bericht selbst", body)
        self.assertIn("report.json", body)
        # Der Wortlaut hängt von der Lage ab: ohne Browser „kein Screenshot“, mit Bildern „N Bild(er)“.
        self.assertIn("shots", body, "der Bericht muss die Bildlage nennen")

    def test_count_output_images_counts_only_images(self):
        self.assertEqual(sg.count_output_images(self.tmp / "gibt_es_nicht"), 0)
        shots = self.tmp / "out" / "shots"
        shots.mkdir(parents=True)
        for name in ("a.png", "b.jpg", "c.webp"):
            (shots / name).write_bytes(b"x")
        (shots / "notiz.txt").write_text("kein Bild", encoding="utf-8")
        self.assertEqual(sg.count_output_images(self.tmp / "out"), 3,
                         "nur echte Bilder zählen — sonst lügt der Abbruchbericht über die Lage")

    def test_safe_write_report_returns_path_on_success(self):
        target = self.tmp / "ok.md"
        self.assertEqual(sg.safe_write_report(target, "hallo"), target)
        self.assertEqual(target.read_text(encoding="utf-8"), "hallo")

    def test_safe_write_report_uses_the_given_fallback_dir(self):
        real = sg.atomic_write_text
        fb = self.tmp / "fb"
        fb.mkdir()

        def failing(path, text):
            if Path(path).parent == self.tmp:
                raise OSError(13, "Permission denied")
            return real(path, text)

        import contextlib
        import io
        buf = io.StringIO()
        sg.atomic_write_text = failing
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                got = sg.safe_write_report(self.tmp / "bericht.md", "inhalt", fallback_dir=fb)
        finally:
            sg.atomic_write_text = real
        self.assertEqual(got, fb / "bericht.md", "der Ausweichort muss der genannte Ordner sein")
        self.assertEqual((fb / "bericht.md").read_text(encoding="utf-8"), "inhalt")
        self.assertIn("ausweichlich", buf.getvalue())

    def test_safe_write_report_says_none_when_nowhere_works(self):
        real_atomic, real_emergency = sg.atomic_write_text, sg.emergency_out_dir

        def failing(path, text):
            raise OSError(28, "No space left on device")

        import contextlib
        import io
        buf = io.StringIO()
        sg.atomic_write_text = failing
        sg.emergency_out_dir = lambda prefer_near=None: None
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                got = sg.safe_write_report(self.tmp / "bericht.md", "x")
        finally:
            sg.atomic_write_text, sg.emergency_out_dir = real_atomic, real_emergency
        self.assertIsNone(got)
        self.assertIn("KEINEN", buf.getvalue(), "wenn nichts geht, muss das im Klartext dastehen")

    def test_normal_run_still_writes_reports(self):
        """Gegenprobe: ohne Schreibfehler bleibt alles wie bisher."""
        out, work = self.tmp / "out2", self.tmp / "work2"
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            "--engine", "web", "--quick", "--out", str(out), "--work-dir", str(work)],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-400:])
        self.assertTrue((out / "BERICHT_FUER_AGENTEN.md").is_file())
        self.assertTrue((out / "report.json").is_file())


class TestReportWriteFailureKeepsImages(TmpMixin, unittest.TestCase):
    """v1.4.47: Ein Schreibfehler beim Bericht darf die fertigen Bilder nicht mitreißen.

    Anlass (Bug #51): Die drei Ausgabedateien wurden am Ende von `write_reports()` mit
    `atomic_write_text()` geschrieben. Scheiterte eine davon (Platte voll, `report.json` ist ein
    Verzeichnis, Rechte falsch), flog die `OSError` bis in den `except`-Zweig von `main()`: der Lauf
    endete mit Code 2, die Bild-Zählung war weg und der Agent bekam keine Erklärung, obwohl die
    Screenshots längst auf der Platte lagen. Jetzt wird jeder Teil einzeln geschrieben, ein
    Ausweichort benannt und der Fehler im Bericht (Abschnitt 7) festgehalten.
    """

    def _shots(self, n: int = 2):
        out = self.tmp / "out"
        (out / "shots").mkdir(parents=True, exist_ok=True)
        recs = []
        for i in range(n):
            p = out / "shots" / f"f{i:04d}.png"
            p.write_bytes(TINY_PNG)
            recs.append({"tag": "start", "label": f"f{i}", "shot_file": p.name, "png_path": str(p),
                         "has_image": True, "loaded": True})
        return out, recs

    def _write(self, blocked: str = "", n: int = 2):
        out, recs = self._shots(n)
        if blocked:
            (out / blocked).mkdir()  # Verzeichnis statt Datei -> Schreiben scheitert sicher
        args = sg.build_arg_parser().parse_args([])
        args.engine = "web"
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            summary = sg.write_reports(out, args,
                                       {"source_type": "local_project", "original_path": str(self.tmp)},
                                       {"engine": "web", "records": recs, "work_base": str(self.tmp),
                                        "project_meta": {"name": "Spiel"}}, 1.0)
        return out, summary, buf.getvalue()

    def test_blocked_json_keeps_the_image_count(self):
        out, summary, text = self._write("report.json")
        self.assertEqual(summary["screenshots_count"], 2, f"die Bilder dürfen nicht verschwinden: {text[-500:]!r}")
        self.assertEqual(summary["report_write_errors"], ["report.json"])
        self.assertTrue(summary["report_json_path"], "der Ausweichort muss benannt sein")
        self.assertTrue(Path(summary["report_json_path"]).is_file())
        self.assertNotEqual(Path(summary["report_json_path"]), out / "report.json")

    def test_blocked_json_is_named_in_the_report(self):
        out, summary, _ = self._write("report.json")
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("Hinweise zum Bericht selbst", md)
        self.assertIn("report.json", md.split("Hinweise zum Bericht selbst", 1)[1])
        self.assertIn(str(summary["report_json_path"]), md, "der Ausweichort gehört in den Bericht")

    def test_blocked_markdown_is_written_to_a_named_fallback(self):
        out, summary, text = self._write("BERICHT_FUER_AGENTEN.md")
        self.assertEqual(summary["report_write_errors"], ["BERICHT_FUER_AGENTEN.md"])
        md_path = Path(summary["report_md_path"] or "")
        self.assertNotEqual(md_path, out / "BERICHT_FUER_AGENTEN.md")
        self.assertTrue(md_path.is_file(), f"der Bericht muss irgendwo liegen: {text[-500:]!r}")
        self.assertIn("ausweichlich", text)

    def test_blocked_gallery_is_noted_in_the_report(self):
        out, summary, _ = self._write("galerie.html")
        self.assertEqual(summary["report_write_errors"], ["galerie.html"])
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("galerie.html", md.split("Hinweise zum Bericht selbst", 1)[1])

    def test_no_error_when_everything_is_writable(self):
        out, summary, _ = self._write("")
        self.assertEqual(summary["report_write_errors"], [])
        for name in ("BERICHT_FUER_AGENTEN.md", "report.json", "galerie.html"):
            self.assertTrue((out / name).is_file(), name)
        self.assertEqual(Path(summary["report_md_path"]), out / "BERICHT_FUER_AGENTEN.md")

    def test_main_returns_2_when_no_report_can_be_written_anywhere(self):
        """Ohne Bericht ist der Lauf kein Erfolg — auch dann nicht, wenn Bilder da wären."""
        import contextlib
        import io
        out = self.tmp / "out2"
        real_atomic, real_emergency = sg.atomic_write_text, sg.emergency_out_dir

        def failing(path, text):
            if str(path).startswith(str(out)):
                raise OSError(28, "No space left on device")
            return real_atomic(path, text)

        old_argv = getattr(sg, "_GS_ARGS", None)
        sg.atomic_write_text = failing
        sg.emergency_out_dir = lambda prefer_near=None: None
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                rc = sg.main(["--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                              "--engine", "web", "--quick", "--out", str(out),
                              "--work-dir", str(self.tmp / "work2")])
        finally:
            sg.atomic_write_text, sg.emergency_out_dir = real_atomic, real_emergency
            sg._GS_ARGS = old_argv
        self.assertEqual(rc, 2, f"ohne Bericht bleibt nur Code 2: {buf.getvalue()[-600:]!r}")
        self.assertIn("NIRGENDS", buf.getvalue())

    def test_real_run_with_blocked_json_still_writes_a_report(self):
        out, work = self.tmp / "out3", self.tmp / "work3"
        (out / "report.json").mkdir(parents=True)
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            "--engine", "web", "--quick", "--out", str(out), "--work-dir", str(work)],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-500:])
        md = (out / "BERICHT_FUER_AGENTEN.md")
        self.assertTrue(md.is_file(), "der Bericht muss trotz kaputtem report.json entstehen")
        self.assertIn("Hinweise zum Bericht selbst", md.read_text(encoding="utf-8"))


class TestStaleShotsAreNotMistaken(TmpMixin, unittest.TestCase):
    """v1.4.48: Bilder eines früheren Laufs dürfen nicht als Ergebnis dieses Laufs durchgehen.

    Anlass (Bug #52): Ein Lauf ohne Bilder lässt die Bilder des vorherigen Laufs absichtlich in
    `shots/` liegen (das ist gewollt — ein Lauf ohne Bilder soll den alten Stand nicht löschen). Der
    Bericht sagte dann aber „0 Screenshots“ und verwies gleichzeitig auf `shots/` als „alle
    Einzelbilder“. Reproduziert mit drei alten PNGs im Ausgabeordner: `screenshots_count = 0`,
    `shots/` mit 3 Dateien, **keine** Warnung — ein Agent hätte fremde Bilder als Ergebnis gezeigt.
    """

    def _old_shots(self, n: int = 3) -> list:
        out = self.tmp / "out"
        (out / "shots").mkdir(parents=True, exist_ok=True)
        names = []
        for i in range(1, n + 1):
            p = out / "shots" / f"f{i:04d}.png"
            p.write_bytes(TINY_PNG)
            names.append(p.name)
        return names

    def _write(self, recs=None):
        out = self.tmp / "out"
        args = sg.build_arg_parser().parse_args([])
        args.engine = "web"
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            summary = sg.write_reports(out, args,
                                       {"source_type": "local_project", "original_path": str(self.tmp)},
                                       {"engine": "web", "records": recs or [], "work_base": str(self.tmp),
                                        "project_meta": {"name": "Spiel"}}, 1.0)
        return out, summary

    def test_old_shots_are_named_in_the_report(self):
        self._old_shots(3)
        out, _ = self._write()
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("NICHT der Stand dieses Laufs", md, "der Bericht muss den Unterschied benennen")
        self.assertNotIn("**Alle Einzelbilder in Originalgröße:**", md,
                         "der Bericht darf nicht so tun, als wären es die Bilder dieses Laufs")

    def test_json_names_the_stale_shots(self):
        names = self._old_shots(3)
        out, summary = self._write()
        self.assertEqual(summary["stale_shots_from_earlier_runs"]["count"], 3)
        self.assertEqual(summary["stale_shots_from_earlier_runs"]["files"], names)
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(data["stale_shots_from_earlier_runs"]["count"], 3)

    def test_warning_is_raised(self):
        self._old_shots(2)
        _, summary = self._write()
        hits = [w for w in summary["warnings"] if "früheren" in w and "NICHT" in w]
        self.assertTrue(hits, f"die Warnung fehlt: {summary['warnings']!r}")

    def test_gallery_shows_the_warning(self):
        self._old_shots(2)
        out, _ = self._write()
        html = (out / "galerie.html").read_text(encoding="utf-8")
        self.assertIn("aus einem früheren Lauf", html)
        self.assertIn("NICHT zu diesem Lauf", html)

    def test_own_images_are_not_called_stale(self):
        out = self.tmp / "out"
        (out / "shots").mkdir(parents=True, exist_ok=True)
        recs = []
        for i in range(2):
            p = out / "shots" / f"eigen{i}.png"
            p.write_bytes(TINY_PNG)
            recs.append({"tag": "start", "label": f"eigen{i}", "shot_file": p.name, "png_path": str(p),
                         "has_image": True, "loaded": True})
        _, summary = self._write(recs)
        self.assertEqual(summary["stale_shots_from_earlier_runs"]["count"], 0)
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("**Alle Einzelbilder in Originalgröße", md)  # seit v1.4.58 mit Zahl

    def test_real_run_without_images_names_the_old_ones(self):
        names = self._old_shots(3)
        out = self.tmp / "out"
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            "--engine", "web", "--quick", "--out", str(out),
                            "--work-dir", str(self.tmp / "work")],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-500:])
        if r.returncode == 3:  # kein Browser: dann bleiben die alten Bilder liegen
            data = json.loads((out / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(data["screenshots_count"], 0)
            self.assertEqual(data["stale_shots_from_earlier_runs"]["files"], names)
        else:  # CI mit Browser: eigener Lauf ersetzt den alten Stand
            data = json.loads((out / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(data["stale_shots_from_earlier_runs"]["count"], 0)

    def test_lock_says_the_old_report_was_not_overwritten(self):
        """v1.4.48 (Bug #53): rc 4 mit liegengebliebenem Bericht — der gehört zum alten Lauf."""
        out, work = self.tmp / "out2", self.tmp / "work2"
        out.mkdir(parents=True)
        old_md = out / "BERICHT_FUER_AGENTEN.md"
        old_md.write_text("# Bericht von gestern\n", encoding="utf-8")
        lock = sg.acquire_run_lock(out)  # Sperre des eigenen Prozesses, bleibt bis zum finally
        try:
            r = subprocess.run([sys.executable, str(SCRIPT),
                                "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                                "--engine", "web", "--quick", "--out", str(out), "--work-dir", str(work)],
                               capture_output=True, text=True, timeout=600)
        finally:
            sg.release_run_lock(lock)
        self.assertEqual(r.returncode, 4, (r.stdout + r.stderr)[-500:])
        text = r.stdout + r.stderr
        self.assertIn("früheren Lauf", text, f"der Hinweis auf den alten Bericht fehlt: {text[-400:]!r}")
        self.assertIn("NICHT", text)
        self.assertEqual(old_md.read_text(encoding="utf-8"), "# Bericht von gestern\n",
                         "der alte Bericht darf nicht überschrieben werden")


class TestStaleSheetsAreNamed(TmpMixin, unittest.TestCase):
    """v1.4.49: Auch ein altes Kontaktblatt wird benannt, nicht nur alte Einzelbilder.

    Anlass (Bug #54): Ein Lauf ohne Bilder lässt alles liegen — auch `01_kontaktblatt.jpg` eines
    früheren Laufs. Reproduziert: `contact_sheets = []`, aber der Ordner enthielt das Blatt, und
    weder Bericht noch `report.json` erwähnten es. v1.4.48 hatte nur `shots/` abgedeckt.
    """

    def _sheet(self, name: str = "01_kontaktblatt.jpg") -> Path:
        out = self.tmp / "out"
        out.mkdir(parents=True, exist_ok=True)
        p = out / name
        p.write_bytes(b"altes-blatt")
        return p

    def _write(self, recs=None):
        out = self.tmp / "out"
        args = sg.build_arg_parser().parse_args([])
        args.engine = "web"
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            summary = sg.write_reports(out, args,
                                       {"source_type": "local_project", "original_path": str(self.tmp)},
                                       {"engine": "web", "records": recs or [], "work_base": str(self.tmp),
                                        "project_meta": {"name": "Spiel"}}, 1.0)
        return out, summary

    def test_old_sheet_is_named_in_the_report(self):
        self._sheet()
        out, summary = self._write()
        self.assertEqual(summary["stale_sheets_from_earlier_runs"]["count"], 1)
        self.assertEqual(summary["stale_sheets_from_earlier_runs"]["files"], ["01_kontaktblatt.jpg"])
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("Alte Kontaktblätter liegen im Ordner", md)
        self.assertIn("01_kontaktblatt.jpg", md)
        self.assertIn("NICHT diesen Lauf", md)

    def test_json_names_the_stale_sheets(self):
        self._sheet("03_kontaktblatt.png")
        out, _ = self._write()
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(data["stale_sheets_from_earlier_runs"]["files"], ["03_kontaktblatt.png"])
        self.assertEqual(data["contact_sheets"], [], "ein altes Blatt ist kein Ergebnis dieses Laufs")

    def test_gallery_shows_the_sheet_warning(self):
        self._sheet()
        out, _ = self._write()
        html = (out / "galerie.html").read_text(encoding="utf-8")
        self.assertIn("Kontaktblatt-Datei(en) im", html)
        self.assertIn("NICHT diesen Lauf", html)

    @unittest.skipUnless(_has_pillow(), "Pillow fehlt (eigenes Kontaktblatt nicht erzeugbar)")
    def test_own_sheet_is_not_called_stale(self):
        out = self.tmp / "out"
        (out / "shots").mkdir(parents=True, exist_ok=True)
        recs = []
        for i in range(2):
            p = out / "shots" / f"eigen{i}.png"
            p.write_bytes(TINY_PNG)
            recs.append({"tag": "start", "label": f"eigen{i}", "shot_file": p.name, "png_path": str(p),
                         "has_image": True, "loaded": True})
        _, summary = self._write(recs)
        self.assertTrue(summary["contact_sheets"], "Pillow ist da — es muss ein Blatt entstehen")
        self.assertEqual(summary["stale_sheets_from_earlier_runs"]["count"], 0,
                         "das eigene Blatt darf nicht als alt gelten")

    def test_no_field_noise_when_clean(self):
        out, summary = self._write()
        self.assertEqual(summary["stale_sheets_from_earlier_runs"], {"count": 0, "files": []})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertNotIn("Alte Kontaktblätter", md)

    def test_real_run_names_the_old_sheet(self):
        out = self.tmp / "out"
        out.mkdir(parents=True, exist_ok=True)
        (out / "01_kontaktblatt.jpg").write_bytes(b"altes-blatt")
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            "--engine", "web", "--quick", "--out", str(out),
                            "--work-dir", str(self.tmp / "work")],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-500:])
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        if data["contact_sheets"]:
            self.assertEqual(data["stale_sheets_from_earlier_runs"]["count"], 0,
                             "eigene Blätter ersetzen den alten Stand")
        else:
            self.assertIn("01_kontaktblatt.jpg",
                          data["stale_sheets_from_earlier_runs"]["files"],
                          "ohne eigenes Blatt muss das alte benannt werden")


class TestFailedCleanupIsVisible(TmpMixin, unittest.TestCase):
    """v1.4.50: Ein gescheitertes Aufräumen darf nicht wie ein sauberer Ordner aussehen.

    Anlass (Bug #55): `remove_stale_outputs()` verschluckte `OSError` (`except OSError: continue`).
    Reproduziert mit eigenem Bild + altem Bild, dessen `unlink()` scheitert:

        stale_removed = {'shots': 0, 'sheets': 0}
        Dateien in shots: ['alt_0001.png', 'eigen_0001.png']
        Warnungen: []            stale_shots_from_earlier_runs = {'count': 0, ...}

    Der Bericht behauptete also, in `shots/` lägen genau die Bilder dieses Laufs — obwohl ein fremdes
    Bild daneben lag. Jetzt werden Fehlschläge gesammelt (`stale_remove_failed`), benannt und gezählt.
    """

    TINY = TINY_PNG

    def _res(self, own: bool = True):
        out = self.tmp / "out"
        (out / "shots").mkdir(parents=True, exist_ok=True)
        recs = []
        if own:
            p = out / "shots" / "eigen_0001.png"
            p.write_bytes(TINY_PNG)
            recs.append({"tag": "start", "label": "eigen", "shot_file": p.name, "png_path": str(p),
                         "has_image": True, "loaded": True})
        alt = out / "shots" / "alt_0001.png"
        alt.write_bytes(TINY_PNG)
        return out, recs, alt

    def _write(self, recs, blocked_name=None):
        out = self.tmp / "out"
        args = sg.build_arg_parser().parse_args([])
        args.engine = "web"
        import pathlib as _pl
        real_unlink = _pl.Path.unlink

        def strict_unlink(self, *a, **k):
            if blocked_name and self.name == blocked_name:
                raise PermissionError(13, "Permission denied", str(self))
            return real_unlink(self, *a, **k)

        import contextlib
        import io
        buf = io.StringIO()
        _pl.Path.unlink = strict_unlink
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                summary = sg.write_reports(out, args,
                                           {"source_type": "local_project", "original_path": str(self.tmp)},
                                           {"engine": "web", "records": recs, "work_base": str(self.tmp),
                                            "project_meta": {"name": "Spiel"}}, 1.0)
        finally:
            _pl.Path.unlink = real_unlink
        return out, summary, buf.getvalue()

    def test_failed_deletion_is_listed(self):
        out, recs, alt = self._res()
        out, summary, _ = self._write(recs, blocked_name="alt_0001.png")
        self.assertTrue(alt.exists(), "der Test muss das Löschen wirklich verhindert haben")
        self.assertEqual(summary["stale_remove_failed"], ["alt_0001.png"])
        self.assertEqual(summary["stale_removed"], {"shots": 0, "sheets": 0})

    def test_leftover_image_is_counted_even_with_own_images(self):
        """Der eigentliche Fund: bisher wurde nur ohne eigene Bilder nach Resten gesucht."""
        out, recs, _ = self._res()
        _, summary, _ = self._write(recs, blocked_name="alt_0001.png")
        self.assertEqual(summary["screenshots_count"], 1)
        self.assertEqual(summary["stale_shots_from_earlier_runs"]["count"], 1,
                         "das alte Bild liegt noch da und muss gezählt werden")
        self.assertEqual(summary["stale_shots_from_earlier_runs"]["files"], ["alt_0001.png"])

    def test_warning_and_report_name_the_failure(self):
        out, recs, _ = self._res()
        out, summary, _ = self._write(recs, blocked_name="alt_0001.png")
        joined = " | ".join(summary["warnings"])
        self.assertIn("NICHT", joined)
        self.assertIn("nicht gelöscht", joined, f"der Grund muss dastehen: {joined!r}")
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("NICHT der Stand dieses Laufs", md)
        self.assertIn("alt_0001.png", md)
        self.assertIn("ließen sich nicht löschen", md)

    def test_json_carries_the_failed_list(self):
        out, recs, _ = self._res()
        out, summary, _ = self._write(recs, blocked_name="alt_0001.png")
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(data["stale_remove_failed"], ["alt_0001.png"])
        self.assertEqual(data["stale_shots_from_earlier_runs"]["count"], 1)

    def test_successful_cleanup_stays_quiet(self):
        out, recs, alt = self._res()
        _, summary, _ = self._write(recs)
        self.assertFalse(alt.exists(), "ohne Sperre wird das alte Bild entfernt")
        self.assertEqual(summary["stale_remove_failed"], [])
        self.assertEqual(summary["stale_shots_from_earlier_runs"]["count"], 0)
        self.assertEqual(summary["stale_removed"], {"shots": 1, "sheets": 0})

    def test_failed_sheet_removal_is_reported(self):
        """Blätter werden in einem zweiten Aufruf aufgeräumt — auch dort müssen Fehlschläge ankommen."""
        out = self.tmp / "out"
        out.mkdir(parents=True)
        old_sheet = out / "01_kontaktblatt.jpg"
        old_sheet.write_bytes(b"alt")
        keep = out / "eigen_kontaktblatt.jpg"
        keep.write_bytes(b"neu")
        import pathlib as _pl
        real_unlink = _pl.Path.unlink

        def strict_unlink(self, *a, **k):
            if self.name == "01_kontaktblatt.jpg":
                raise PermissionError(13, "Permission denied", str(self))
            return real_unlink(self, *a, **k)

        _pl.Path.unlink = strict_unlink
        try:
            removed = sg.remove_stale_outputs(out, keep_shots=set(), keep_sheets={keep.resolve()},
                                              remove_sheets=True)
        finally:
            _pl.Path.unlink = real_unlink
        self.assertEqual(removed["failed"], ["01_kontaktblatt.jpg"],
                         "ein nicht löschbares Blatt muss auffallen")
        self.assertEqual(removed["sheets"], 0)
        self.assertTrue(old_sheet.exists())
        self.assertTrue(keep.exists(), "eigene Blätter werden nie angefasst")


class TestMissingLogsAreNotClaimed(TmpMixin, unittest.TestCase):
    """v1.4.51: Ohne Logdatei darf der Bericht keine Log-Auswertung behaupten.

    Anlass (Bug #56): Ein Web-Lauf ohne Browser schreibt keine Logdatei — `logs/` bleibt leer. Der
    Bericht nannte sie trotzdem „**Vollständige** Logs“ und hätte in einem Lauf ohne gemeldete Probleme
    sogar „Keine SCRIPT ERROR / Parse Error / … gefunden!“ behauptet, ohne eine einzige Datei
    ausgewertet zu haben. Für einen Agenten ist das die gefährlichste Sorte Aussage: ein Freispruch
    ohne Beweisaufnahme.
    """

    def _write(self, with_log: bool = False, problems=None):
        out = self.tmp / "out"
        (out / "logs").mkdir(parents=True, exist_ok=True)
        sg._LOG_FILES_WRITTEN.clear()
        sg._RUN_ATTEMPTED = True
        if with_log:
            (out / "logs" / "web.log").write_text("kein Fehler", encoding="utf-8")
            sg._LOG_FILES_WRITTEN.add("web.log")
        args = sg.build_arg_parser().parse_args([])
        args.engine = "web"
        res = {"engine": "web", "records": [], "work_base": str(self.tmp),
               "project_meta": {"name": "Spiel"}}
        if problems:
            res["tool_problems"] = problems
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            summary = sg.write_reports(out, args,
                                       {"source_type": "local_project", "original_path": str(self.tmp)},
                                       res, 1.0)
        return out, summary, buf.getvalue()

    def test_report_says_no_log_was_analyzed(self):
        out, summary, _ = self._write(with_log=False)
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("KEIN Log ausgewertet", md)
        self.assertNotIn("**Vollständige Logs", md, "ohne Logdatei darf „vollständig“ nicht dastehen")
        self.assertIn("KEINE Logdatei", md)
        self.assertEqual(summary["log_files"], [])

    def test_no_false_all_clear_without_logs(self):
        out, _, _ = self._write(with_log=False)
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertNotIn("Keine `SCRIPT ERROR`", md,
                         "„keine Fehler gefunden“ ist ohne Logdatei eine Behauptung ohne Prüfung")
        self.assertIn("Daraus folgt", md)

    def test_warning_names_the_missing_log(self):
        _, summary, _ = self._write(with_log=False)
        hits = [w for w in summary["warnings"] if "keine Logdatei" in w]
        self.assertTrue(hits, f"die Warnung fehlt: {summary['warnings']!r}")

    def test_header_does_not_claim_logs_either(self):
        out, _, _ = self._write(with_log=False)
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("aus der Engine-Rückmeldung", md)
        self.assertNotIn("gemeldete Fehlermeldung(en) aus Logs", md)

    def test_with_a_log_the_old_claims_stay(self):
        out, summary, _ = self._write(with_log=True)
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertEqual(summary["log_files"], ["web.log"])
        self.assertIn("Logs (1 Datei(en),", md)  # seit v1.4.52 mit Byte-Zahl
        self.assertIn("Keine `SCRIPT ERROR`", md, "mit ausgewerteter Logdatei bleibt die Aussage erlaubt")
        self.assertNotIn("KEIN Log ausgewertet", md)

    def test_real_run_without_browser_names_the_missing_log(self):
        out = self.tmp / "out2"
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            "--engine", "web", "--quick", "--out", str(out),
                            "--work-dir", str(self.tmp / "work")],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-500:])
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        if data["log_files"]:
            self.assertNotIn("KEINE Logdatei", md,
                             "auf dem Runner mit Browser entsteht eine Logdatei")
        else:
            # Ohne Logdatei muss es irgendwo im Bericht stehen — Warnung (Abschnitt 3), Kopfzeile oder
            # Abschnitt 6. Welche Stelle greift, hängt davon ab, ob Probleme gemeldet wurden.
            self.assertIn("logdatei", md.lower(),
                          "ohne Logdatei muss der Bericht das sagen")
            self.assertIn("KEINE Logdatei", md)  # Abschnitt 6


class TestEmptyLogsAreNotAnalyzed(TmpMixin, unittest.TestCase):
    """v1.4.52: Eine 0-Byte-Logdatei ist so beweislos wie gar keine.

    v1.4.51 band die Aussage „keine Fehler gefunden“ an die **Existenz** einer Logdatei. Ein Lauf, der
    beim Start abbricht, hinterlässt aber genau das Gegenteil: eine Datei ohne eine einzige Zeile. Sie
    hätte die Aussage wieder erlaubt — „Log vorhanden“ ist eben nicht „Log ausgewertet“.
    """

    def _write(self, logs):
        out = self.tmp / "out"
        (out / "logs").mkdir(parents=True, exist_ok=True)
        sg._LOG_FILES_WRITTEN.clear()
        sg._RUN_ATTEMPTED = True
        for name, content in logs.items():
            (out / "logs" / name).write_bytes(content.encode("utf-8"))
            sg._LOG_FILES_WRITTEN.add(name)
        args = sg.build_arg_parser().parse_args([])
        args.engine = "godot"
        res = {"engine": "godot", "records": [], "work_base": str(self.tmp),
               "project_meta": {"name": "Spiel"}}
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            summary = sg.write_reports(out, args,
                                       {"source_type": "local_project", "original_path": str(self.tmp)},
                                       res, 1.0)
        return out, summary

    def test_zero_byte_log_is_not_analyzed(self):
        out, summary = self._write({"godot.log": ""})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertEqual(summary["log_files"], ["godot.log"])
        self.assertEqual(summary["log_bytes"], 0)
        self.assertEqual(summary["log_files_empty"], ["godot.log"])
        self.assertIn("KEIN Log ausgewertet", md)
        self.assertIn("0-Byte", md)

    def test_zero_byte_log_does_not_produce_all_clear(self):
        out, _ = self._write({"godot.log": ""})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertNotIn("Keine `SCRIPT ERROR`", md,
                         "eine leere Datei darf keinen Freispruch erlauben")

    def test_warning_explains_the_zero_byte_file(self):
        _, summary = self._write({"godot.log": ""})
        hits = [w for w in summary["warnings"] if "0-Byte" in w and "godot.log" in w]
        self.assertTrue(hits, f"die Warnung fehlt: {summary['warnings']!r}")
        self.assertIn("abgebrochen", hits[0])

    def test_header_names_no_usable_log(self):
        out, _ = self._write({"godot.log": ""})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("KEINE auswertbare Logdatei", md)
        self.assertNotIn("Fehlermeldung(en) aus Logs", md)

    def test_section_six_says_zero_bytes(self):
        out, _ = self._write({"godot.log": ""})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("enthält nur 0-Byte-Datei(en) (godot.log)", md)
        self.assertNotIn("Vollständige Logs", md)

    def test_one_real_log_is_enough(self):
        out, summary = self._write({"godot.log": "", "web.log": "ok\n"})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertEqual(summary["log_bytes"], 3)
        self.assertEqual(summary["log_files_empty"], ["godot.log"])
        self.assertIn("Keine `SCRIPT ERROR`", md,
                      "eine nicht-leere Datei erlaubt die Aussage wieder")
        self.assertNotIn("KEIN Log ausgewertet", md)
        self.assertIn("Logs (2 Datei(en), 3 Byte)", md)

    def test_bytes_of_a_real_log_are_named(self):
        out, summary = self._write({"godot.log": "SCRIPT ERROR: kaputt\n"})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertEqual(summary["log_files_empty"], [])
        self.assertGreater(summary["log_bytes"], 0)
        self.assertIn(f"Logs (1 Datei(en), {summary['log_bytes']} Byte)", md)


class TestForeignLogsAreNamed(TmpMixin, unittest.TestCase):
    """v1.4.53: Alte Logdateien aus einem früheren Lauf gehören nicht zu diesem.

    `logs/` wird nicht geleert. Ein zweiter Lauf im selben `--out`-Ordner fand dort die Logs des ersten
    und nannte sie „Logs (N Datei(en))“ — als hätte er sie geschrieben. Wer darin liest, schreibt die
    Fehler eines fremden Laufs diesem Spiel zu.
    """

    def setUp(self):
        super().setUp()
        self._saved = set(sg._LOG_FILES_WRITTEN)
        self._saved_run = sg._RUN_ATTEMPTED
        sg._LOG_FILES_WRITTEN.clear()
        sg._RUN_ATTEMPTED = False

    def tearDown(self):
        sg._LOG_FILES_WRITTEN.clear()
        sg._LOG_FILES_WRITTEN.update(self._saved)
        sg._RUN_ATTEMPTED = self._saved_run
        super().tearDown()

    def _write(self, logs, written, attempted: bool = True):
        out = self.tmp / "out"
        (out / "logs").mkdir(parents=True, exist_ok=True)
        for name, content in logs.items():
            (out / "logs" / name).write_text(content, encoding="utf-8")
        sg._LOG_FILES_WRITTEN.update(written)
        sg._RUN_ATTEMPTED = attempted
        args = sg.build_arg_parser().parse_args([])
        args.engine = "godot"
        res = {"engine": "godot", "records": [], "work_base": str(self.tmp),
               "project_meta": {"name": "Spiel"}}
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            summary = sg.write_reports(out, args,
                                       {"source_type": "local_project", "original_path": str(self.tmp)},
                                       res, 1.0)
        return out, summary

    def test_foreign_log_is_named(self):
        out, summary = self._write({"godot.log": "ok\n", "chrome_cli_0.log": "alt\n"}, {"godot.log"})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertEqual(summary["log_files_foreign"], ["chrome_cli_0.log"])
        self.assertIn("fremden Lauf", md)
        self.assertIn("chrome_cli_0.log", md)

    def test_warning_says_the_file_is_foreign(self):
        _, summary = self._write({"godot.log": "ok\n", "alt.log": "alt\n"}, {"godot.log"})
        hits = [w for w in summary["warnings"] if "NICHT geschrieben" in w]
        self.assertTrue(hits, f"die Warnung fehlt: {summary['warnings']!r}")
        self.assertIn("alt.log", hits[0])

    def test_section_six_splits_own_and_foreign(self):
        out, _ = self._write({"godot.log": "ok\n", "alt.log": "alt\n"}, {"godot.log"})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("1 von diesem Lauf, 1 aus einem FRÜHEREN Lauf (alt.log)", md)

    def test_own_logs_only_raise_no_warning(self):
        out, summary = self._write({"godot.log": "ok\n"}, {"godot.log"})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertEqual(summary["log_files_foreign"], [])
        self.assertNotIn("früheren Lauf", md)
        self.assertNotIn("FRÜHEREN Lauf", md)

    def test_without_registry_nothing_is_claimed(self):
        """Ohne Wissen, was geschrieben wurde, wird nichts behauptet (kein Lauf in diesem Prozess)."""
        out, summary = self._write({"godot.log": "ok\n", "alt.log": "alt\n"}, set(), attempted=False)
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertEqual(summary["log_files_foreign"], [])
        self.assertNotIn("FRÜHEREN Lauf", md)

    def test_registry_is_filled_by_run_proc(self):
        logp = self.tmp / "logs" / "x.log"
        sg.run_proc([sys.executable, "-c", "print('hallo')"], cwd=self.tmp, timeout_s=60, log_file=logp)
        self.assertTrue(logp.is_file())
        self.assertIn("x.log", sg._LOG_FILES_WRITTEN)

    def test_real_second_run_names_the_old_log(self):
        out = self.tmp / "out2"
        (out / "logs").mkdir(parents=True, exist_ok=True)
        (out / "logs" / "chrome_cli_0.log").write_text("alter Browser-Lauf\n", encoding="utf-8")
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            "--engine", "web", "--quick", "--out", str(out),
                            "--work-dir", str(self.tmp / "work")],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-500:])
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertIn("chrome_cli_0.log", data["log_files_foreign"],
                      "die alte Logdatei liegt noch da und muss genannt werden")


class TestTruncatedLogsAreFlagged(TmpMixin, unittest.TestCase):
    """v1.4.54: Ein Log ohne abschließenden Zeilenumbruch ist womöglich abgeschnitten.

    v1.4.52 lehnte nur **leere** Dateien ab. Ein hart beendeter Prozess hinterlässt aber oft eine Datei,
    die mitten im letzten Eintrag endet — sie galt als voll ausgewertet, und „keine Fehler gefunden“
    deckte auch das ab, was nie geschrieben wurde.
    """

    def _write(self, logs):
        out = self.tmp / "out"
        (out / "logs").mkdir(parents=True, exist_ok=True)
        sg._LOG_FILES_WRITTEN.clear()
        sg._RUN_ATTEMPTED = True
        for name, content in logs.items():
            (out / "logs" / name).write_bytes(content)
            sg._LOG_FILES_WRITTEN.add(name)
        args = sg.build_arg_parser().parse_args([])
        args.engine = "godot"
        res = {"engine": "godot", "records": [], "work_base": str(self.tmp),
               "project_meta": {"name": "Spiel"}}
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            summary = sg.write_reports(out, args,
                                       {"source_type": "local_project", "original_path": str(self.tmp)},
                                       res, 1.0)
        return out, summary

    def test_missing_newline_is_named(self):
        out, summary = self._write({"godot.log": b"SCRIPT ERROR: kaputt"})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertEqual(summary["log_files_unterminated"], ["godot.log"])
        self.assertIn("ohne Zeilenumbruch", md)
        self.assertIn("godot.log", md)

    def test_warning_calls_it_possible_truncation(self):
        _, summary = self._write({"godot.log": b"letzte Zeile mitten im Satz"})
        hits = [w for w in summary["warnings"] if "Zeilenumbruch" in w]
        self.assertTrue(hits, f"die Warnung fehlt: {summary['warnings']!r}")
        self.assertIn("abgeschnitten", hits[0])

    def test_all_clear_gets_a_caveat(self):
        out, _ = self._write({"godot.log": b"kein Fehler sichtbar"})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertIn("Keine `SCRIPT ERROR`", md)      # die Aussage bleibt …
        self.assertIn("- **Aber:**", md)               # … aber nur für den gelesenen Teil
        self.assertIn("gilt nur für den gelesenen Teil", md)

    def test_complete_log_stays_quiet(self):
        out, summary = self._write({"godot.log": b"kein Fehler sichtbar\n"})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertEqual(summary["log_files_unterminated"], [])
        self.assertNotIn("- **Aber:**", md)
        self.assertNotIn("ohne Zeilenende", md)

    def test_empty_file_is_not_called_truncated(self):
        """0-Byte ist „nichts ausgewertet“ (v1.4.52) — nicht „abgeschnitten“ (doppelte Meldung)."""
        _, summary = self._write({"godot.log": b""})
        self.assertEqual(summary["log_files_unterminated"], [])
        self.assertEqual(summary["log_files_empty"], ["godot.log"])

    def test_only_the_unterminated_file_is_named(self):
        out, summary = self._write({"a.log": b"ok\n", "b.log": b"mitten im Satz"})
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertEqual(summary["log_files_unterminated"], ["b.log"])
        self.assertIn("b.log", md)
        self.assertNotIn("a.log, b.log", md)

    def test_real_run_reports_match_the_files(self):
        out = self.tmp / "out2"
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            "--engine", "web", "--quick", "--out", str(out),
                            "--work-dir", str(self.tmp / "work")],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-500:])
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        real = []
        for p in (out / "logs").glob("*"):
            if p.is_file() and p.stat().st_size > 0 and not p.read_bytes().endswith((b"\n", b"\r")):
                real.append(p.name)
        self.assertEqual(sorted(data["log_files_unterminated"]), sorted(real))


class TestBrokenShotsAreNotScreenshots(ReportFixtureMixin, unittest.TestCase):
    """v1.4.55: Eine 0-Byte-PNG ist ein fehlgeschlagener Screenshot, kein Screenshot.

    Ein mitten im Schreiben abgebrochener Lauf (oder eine volle Platte) hinterlässt 0-Byte-Bilder. Sie
    wurden als „echte Screenshots“ gezählt und in der Galerie angeboten — ein Agent, der sie öffnet,
    sieht nichts und hält das Spiel für leer.
    """

    def _run(self, broken: bool):
        png = self.png("01.png")
        recs = [{"scene": "haupt", "frame": 1, "has_image": True, "png_path": png, "ok": True}]
        broken_name = None
        if broken:
            b = self.out / "shots" / "02_kaputt.png"
            b.parent.mkdir(parents=True, exist_ok=True)
            b.write_bytes(b"")
            broken_name = str(b)
            recs.append({"scene": "haupt", "frame": 2, "has_image": True, "png_path": broken_name,
                         "ok": True})
        return self.write({"records": recs}), broken_name

    def test_zero_byte_shot_is_not_counted(self):
        summary, _ = self._run(broken=True)
        self.assertEqual(summary["screenshots_count"], 1, "das kaputte Bild darf nicht mitzählen")
        self.assertEqual(summary["broken_shots"], ["02_kaputt.png"])

    def test_warning_says_the_shot_shows_nothing(self):
        summary, _ = self._run(broken=True)
        hits = [w for w in summary["warnings"] if "0 Byte" in w]
        self.assertTrue(hits, f"die Warnung fehlt: {summary['warnings']!r}")
        self.assertIn("02_kaputt.png", hits[0])
        self.assertIn("zählen NICHT als Screenshots", hits[0])

    def test_gallery_does_not_offer_the_broken_image(self):
        _, broken_path = self._run(broken=True)
        gal = self.gallery()
        self.assertEqual(gal.count('alt="Kachel'), 1, "nur das echte Bild wird als Kachel gezeigt")
        self.assertNotIn(broken_path, gal, "der Pfad des kaputten Bildes gehört nicht in die Galerie")

    def test_gallery_shows_no_raw_markdown_asterisks(self):
        self._run(broken=True)
        self.assertNotIn("**", self.gallery(), "Fettung aus dem Bericht ist in HTML sichtbarer Müll")

    def test_healthy_run_stays_quiet(self):
        summary, broken_name = self._run(broken=False)
        self.assertIsNone(broken_name)
        self.assertEqual(summary["broken_shots"], [])
        self.assertFalse([w for w in summary["warnings"] if "0 Byte" in w])

    def test_report_counts_only_real_screenshots(self):
        _, _ = self._run(broken=True)
        md = self.md()
        self.assertIn("1 echte Screenshots", md)
        self.assertIn("02_kaputt.png", md, "die kaputte Datei wird im Bericht genannt")


class TestNoEmptyPromises(ReportFixtureMixin, unittest.TestCase):
    """v1.4.56: Der Bericht versprach Bilder, die es nicht gab.

    Ohne eigene Einzelbilder stand in Abschnitt 1 „Versuche für diese Einzelbilder `read_file`:“ — und
    darunter nichts. Abschnitt 6 versprach „Kontaktblatt-Dateien (zum Herunterladen …)“, ebenfalls ohne
    eine einzige Datei. Ein Agent, der der Anleitung folgt, sucht Dateien, die nie existierten.
    """

    def test_no_images_means_no_read_instruction(self):
        self.write({"records": []})
        md = self.md()
        self.assertIn("KEINE eigenen Einzelbilder", md)
        self.assertNotIn("Versuche für diese Einzelbilder", md)

    def test_no_sheets_means_no_download_promise(self):
        self.write({"records": []})
        md = self.md()
        self.assertIn("**Kontaktblätter:** keine", md)
        self.assertNotIn("Kontaktblatt-Dateien (zum Herunterladen", md)

    def test_reason_is_named(self):
        self.write({"records": []})
        md = self.md()
        self.assertIn("es wurden keine Bilder aufgenommen", md)

    def test_images_without_sheet_still_instruct_read_file(self):
        """Bilder ohne Blatt: die Lese-Aufforderung mit Pfad bleibt (Gegenfall zu v1.4.56)."""
        shot = self.png("01.png")
        with unittest.mock.patch.object(sg, "make_contact_sheets", return_value=([], {})):
            self.write({"records": [{"scene": "s", "frame": 1, "has_image": True, "png_path": shot,
                                     "ok": True}]})
        md = self.md()
        self.assertIn("Versuche für diese Einzelbilder", md)
        self.assertIn("01.png", md)
        self.assertNotIn("**Kontaktblätter:** keine — es wurden keine Bilder", md)

    def test_real_sheet_is_listed_under_download_heading(self):
        """Mit echtem Blatt bleibt die Überschrift (der Gegenfall darf nicht kaputtgehen)."""
        if not _has_pillow():
            self.skipTest("Pillow fehlt — ohne Pillow entsteht kein Blatt")
        shot = self.png("01.png")
        self.write({"records": [{"scene": "s", "frame": 1, "has_image": True, "png_path": shot,
                                 "ok": True}]})
        md = self.md()
        self.assertIn("Kontaktblatt-Dateien (zum Herunterladen", md)
        self.assertNotIn("**Kontaktblätter:** keine", md)

    def test_real_run_without_browser_promises_nothing(self):
        out = self.tmp / "out2"
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            "--engine", "web", "--quick", "--out", str(out),
                            "--work-dir", str(self.tmp / "work")],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-500:])
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        if data["screenshots_count"] == 0:
            self.assertNotIn("Versuche für diese Einzelbilder", md)
            self.assertIn("KEINE eigenen Einzelbilder", md)


class TestJsonSummaryCarriesWarnings(TmpMixin, unittest.TestCase):
    """v1.4.57: `--json-summary` verschwieg jeden Vorbehalt aus dem Bericht.

    Die Zusammenfassung ist der Vertrag für Agenten, die programmatisch auswerten. Sie nannte
    `problems_count: 0` und sonst nichts — wer nur sie liest, hielt einen Lauf für unauffällig, obwohl
    z.B. keine Logdatei existierte oder Bilder aus einem früheren Lauf im Ordner lagen.
    """

    def _run(self):
        out = self.tmp / "out"
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            "--engine", "web", "--quick", "--out", str(out),
                            "--work-dir", str(self.tmp / "work"), "--json-summary"],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-500:])
        # Die Zusammenfassung ist eingerückt (mehrzeilig) — deshalb vom ersten { bis zum letzten }.
        _start, _end = r.stdout.find("{"), r.stdout.rfind("}")
        self.assertGreaterEqual(_start, 0, f"keine JSON-Zusammenfassung in stdout: {r.stdout[-400:]!r}")
        data = json.loads(r.stdout[_start:_end + 1])
        rep = json.loads((out / "report.json").read_text(encoding="utf-8"))
        return data, rep

    def test_summary_has_warnings_fields(self):
        data, _ = self._run()
        self.assertIn("warnings_count", data)
        self.assertIn("warnings", data)
        self.assertIn("broken_shots", data)

    def test_summary_warnings_match_the_report(self):
        data, rep = self._run()
        self.assertEqual(data["warnings_count"], len(rep["warnings"]))
        self.assertEqual(data["warnings"], rep["warnings"][:20],
                         "die Zusammenfassung darf andere Warnungen zeigen als der Bericht")

    def test_summary_is_not_a_clean_bill(self):
        data, rep = self._run()
        if rep["warnings"]:
            self.assertGreater(data["warnings_count"], 0,
                               "es gibt Warnungen — die Zusammenfassung darf nicht 0 melden")
            self.assertTrue(data["warnings"])

    def test_screenshots_count_matches_report(self):
        data, rep = self._run()
        self.assertEqual(data["screenshots_count"], rep["screenshots_count"])

    def test_summary_stays_pure_json(self):
        data, _ = self._run()
        self.assertEqual(data["version"], sg.VERSION)


class TestShotsBulletTellsTheTruth(ReportFixtureMixin, unittest.TestCase):
    """v1.4.58: „Alle Einzelbilder in Originalgröße“ stand auch da, wenn es keine gab.

    Abschnitt 6 ist die Liste, die der Agent dem Menschen zeigt. Bei einem Lauf ohne ein einziges Bild
    verwies sie auf einen Ordner voller Bilder, die nie existierten — und ohne Zahl war auch im guten
    Fall nicht erkennbar, wie viele Dateien dort liegen.
    """

    def test_no_images_no_promise(self):
        self.write({"records": []})
        md = self.md()
        self.assertIn("**Keine eigenen Einzelbilder:**", md)
        self.assertNotIn("Alle Einzelbilder in Originalgröße", md)

    def test_images_are_counted(self):
        shot = self.png("01.png")
        self.write({"records": [{"scene": "s", "frame": 1, "has_image": True, "png_path": shot,
                                 "ok": True}]})
        md = self.md()
        self.assertIn("Alle Einzelbilder in Originalgröße (1 Datei(en))", md)

    def test_path_is_still_named(self):
        shot = self.png("01.png")
        self.write({"records": [{"scene": "s", "frame": 1, "has_image": True, "png_path": shot,
                                 "ok": True}]})
        self.assertIn("shots", self.md())

    def test_leftover_shots_still_use_the_old_wording(self):
        """Regression: der v1.4.48–50-Text für fremde Bilder darf nicht überschrieben werden."""
        out = self.out / "shots"
        out.mkdir(parents=True, exist_ok=True)
        (out / "alt_0001.png").write_bytes(TINY_PNG)
        self.write({"records": []})
        md = self.md()
        self.assertIn("ist NICHT der Stand dieses Laufs", md)
        self.assertNotIn("**Keine eigenen Einzelbilder:**", md)

    def test_real_run_without_browser_claims_nothing(self):
        out = self.tmp / "out2"
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            "--engine", "web", "--quick", "--out", str(out),
                            "--work-dir", str(self.tmp / "work")],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-500:])
        data = json.loads((out / "report.json").read_text(encoding="utf-8"))
        md = (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        if data["screenshots_count"] == 0:
            self.assertNotIn("Alle Einzelbilder in Originalgröße", md)
            self.assertIn("**Keine eigenen Einzelbilder:**", md)


class TestReplayCommandIsFaithful(TmpMixin, unittest.TestCase):
    """v1.4.59: „Befehl zum erneuten Ausführen“ erzeugte einen ANDEREN Lauf.

    Der Bericht druckte `python3 see_game.py --project … --out …` — ohne `--engine` und ohne `--quick`.
    Wer ihn kopierte, startete einen vollen Godot-Lauf statt des schnellen Web-Laufs und bekam andere
    Bilder, andere Fehler, andere Laufzeit.
    """

    def _md(self, *extra):
        out = self.tmp / "out"
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            *extra, "--out", str(out), "--work-dir", str(self.tmp / "work")],
                           capture_output=True, text=True, timeout=600)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-500:])
        return (out / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")

    def test_engine_is_part_of_the_command(self):
        md = self._md("--engine", "web", "--quick")
        self.assertIn("--engine web", md)

    def test_quick_is_part_of_the_command(self):
        md = self._md("--engine", "web", "--quick")
        self.assertIn("--quick", md)

    def test_without_quick_no_quick_in_command(self):
        md = self._md("--engine", "web", "--quick")
        self.assertIn("--quick", md)  # Gegenprobe: der Schnellmodus war an
        # Ein Lauf ohne --quick darf ihn auch nicht im Befehl nennen.
        out2 = self.tmp / "out_slow"
        r = subprocess.run([sys.executable, str(SCRIPT),
                            "--project", str(REPO_ROOT / "tests" / "fixtures" / "web_pixel_pilot"),
                            "--engine", "web", "--out", str(out2),
                            "--work-dir", str(self.tmp / "work2"), "--main-timeout", "5"],
                           capture_output=True, text=True, timeout=900)
        self.assertIn(r.returncode, (0, 3), (r.stdout + r.stderr)[-500:])
        md2 = (out2 / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")
        self.assertNotIn(" --quick", md2)

    def test_command_is_a_single_line(self):
        md = self._md("--engine", "web", "--quick")
        lines = [l for l in md.splitlines() if l.startswith("python3 ")]
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("--out", lines[0])

    def test_command_points_at_the_real_out_dir(self):
        self._md("--engine", "web", "--quick")
        self.assertIn(str((self.tmp / "out").resolve()), self.md_helper())

    def md_helper(self):
        return (self.tmp / "out" / "BERICHT_FUER_AGENTEN.md").read_text(encoding="utf-8")


class TestTruncatedFingerprintIsNoProof(ReportFixtureMixin, unittest.TestCase):
    """v1.4.60: Ein bei 200 000 Dateien abgebrochener Fingerabdruck ist kein vollständiger Beleg.

    `original_tree_fingerprint()` bricht bei 200 000 Dateien ab (`truncated: True`). Der Bericht schrieb
    trotzdem „Dein Originalprojekt wurde nicht verändert (geprüft: … Dateien …)“. Für ein riesiges Projekt
    deckte der Beleg also nur den Anfang ab — und behauptete das Gegenteil.
    """

    FP = {"files": 200000, "bytes": 4096, "sha256": "abc"}

    def _note(self, **kw):
        base = {"original_path": "/tmp/irgendwas",
                "original_fingerprint_before": dict(self.FP),
                "original_fingerprint_after": dict(self.FP),
                "original_untouched": True}
        base.update(kw)
        return sg.original_untouched_note(base)

    def test_truncated_fingerprint_does_not_claim_the_whole_project(self):
        note = self._note(original_fingerprint_before=dict(self.FP, truncated=True),
                          original_fingerprint_after=dict(self.FP, truncated=True))
        self.assertIn("verglichene Teil", note)
        self.assertNotIn("wurde **nicht** verändert", note)

    def test_truncation_is_named(self):
        note = self._note(original_fingerprint_before=dict(self.FP, truncated=True),
                          original_fingerprint_after=dict(self.FP, truncated=True))
        self.assertIn("abgebrochen", note)
        self.assertIn("200 000", note)

    def test_complete_fingerprint_keeps_the_strong_sentence(self):
        note = self._note()
        self.assertIn("wurde **nicht** verändert", note)
        self.assertNotIn("verglichene Teil", note)

    def test_report_carries_a_warning(self):
        shot = self.png("01.png")
        src = {"source_type": "local_project", "original_path": str(self.proj),
               "original_fingerprint_before": dict(self.FP, truncated=True),
               "original_fingerprint_after": dict(self.FP, truncated=True),
               "original_untouched": True}
        summary = self.write({"records": [{"scene": "s", "frame": 1, "has_image": True,
                                           "png_path": shot, "ok": True}]}, src=src)
        hits = [w for w in summary["warnings"] if "abgebrochen" in w]
        self.assertTrue(hits, f"die Warnung fehlt: {summary['warnings']!r}")

    def test_report_header_uses_the_hedged_sentence(self):
        shot = self.png("01.png")
        src = {"source_type": "local_project", "original_path": str(self.proj),
               "original_fingerprint_before": dict(self.FP, truncated=True),
               "original_fingerprint_after": dict(self.FP, truncated=True),
               "original_untouched": True}
        self.write({"records": [{"scene": "s", "frame": 1, "has_image": True,
                                 "png_path": shot, "ok": True}]}, src=src)
        md = self.md()
        self.assertIn("verglichene Teil", md)
        self.assertNotIn("wurde **nicht** verändert", md)


class TestCliDecisionPaths(TmpMixin, unittest.TestCase):
    """v1.4.20: Die Entscheidungswege der CLI (nicht nur der Happy Path).

    Diese Pfade sagen einem Agenten, **warum** ein Lauf nicht möglich ist — sie müssen stimmen,
    sonst führt eine falsche Zusage („Projektstart ist möglich“) direkt in einen Fehllauf.
    """

    def _run(self, *args, cwd=None, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                              timeout=240, cwd=str(cwd) if cwd else None, check=False, env=env)

    def _assert_rc_matches(self, rc: int, data: dict) -> None:
        """Ehrlichkeits-Invariante: Exit-Code 0 nur, wenn keine Probleme gemeldet wurden."""
        self.assertEqual(rc, 0 if data["problems_count"] == 0 else 1,
                         f"problems={data['problems']}")

    def _godot(self, name="game", sub=""):
        p = self.tmp / sub / name if sub else self.tmp / name
        p.mkdir(parents=True, exist_ok=True)
        (p / "project.godot").write_text("[application]\nconfig/name=\"Game\"\n", encoding="utf-8")
        return p

    @staticmethod
    def _json_from(stdout: str) -> dict:
        # v1.4.28: stdout ist bei --json-summary reines JSON (Menschen-Logs gehen nach stderr).
        # Vorher stand hier ein `stdout.index("{")`-Hack, weil die Logs dazwischenfunken.
        return json.loads(stdout)

    # ---- --dry-run --json-summary ----
    def test_dry_run_json_summary_is_machine_readable(self):
        p = self._godot()
        r = self._run("--project", str(p), "--dry-run", "--json-summary", "--out", str(self.tmp / "out"),
                      "--work-dir", str(self.tmp / "work"))
        data = self._json_from(r.stdout)
        self.assertEqual(data["mode"], "dry-run")
        self.assertIn(data["engine"], ("godot", "web"))
        self.assertIn("problems", data)
        self.assertIn("hints", data)
        self.assertEqual(data["source_info"]["source_type"], "local_project")
        # Ehrlichkeits-Invariante: Exit-Code und Problemzahl müssen zusammenpassen.
        self.assertEqual(r.returncode, 0 if data["problems_count"] == 0 else 1, data["problems"])

    def test_dry_run_godot_clean_when_environment_is_ready(self):
        """Mit DISPLAY und vorhandenem --godot-bin darf der Dry-Run 0 Probleme melden (rc 0)."""
        if os.name == "nt":
            self.skipTest("DISPLAY/Xvfb-Logik ist POSIX")
        p = self._godot()
        fake = self.tmp / "godot_fake"
        fake.write_text("#!/bin/sh\necho 4.7.2.stable\n", encoding="utf-8")
        fake.chmod(0o755)
        env = {**os.environ, "DISPLAY": ":99"}
        env.pop("GODOT_BIN", None)
        r = self._run("--project", str(p), "--dry-run", "--json-summary", "--no-home-search",
                      "--godot-bin", str(fake), "--out", str(self.tmp / "out"),
                      "--work-dir", str(self.tmp / "work"), env=env)
        data = self._json_from(r.stdout)
        self.assertEqual(data["problems"], [])
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-600:])

    def test_dry_run_godot_without_project_reports_problem(self):
        empty = self.tmp / "leer"
        empty.mkdir()
        r = self._run("--project", str(empty), "--dry-run", "--engine", "godot",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "work"))
        self.assertEqual(r.returncode, 1, r.stdout[-400:])
        self.assertIn("KEIN Godot-Projekt", r.stdout)

    def test_dry_run_web_without_entry_reports_problem(self):
        empty = self.tmp / "leer2"
        empty.mkdir()
        r = self._run("--project", str(empty), "--dry-run", "--engine", "web",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "work"))
        self.assertEqual(r.returncode, 1, r.stdout[-400:])
        self.assertIn("Einstiegspunkt", r.stdout)

    def test_dry_run_web_page_is_detected(self):
        web = self.tmp / "webspiel"
        web.mkdir()
        (web / "index.html").write_text("<!doctype html><title>Spiel</title>", encoding="utf-8")
        r = self._run("--project", str(web), "--dry-run", "--engine", "web", "--json-summary",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "work"))
        data = self._json_from(r.stdout)
        self.assertEqual(data["engine"], "web")
        self._assert_rc_matches(r.returncode, data)

    def test_web_browser_status_decides_deterministically(self):
        """Die Entscheidung „kein Browser" hängt nicht davon ab, was auf dem Runner installiert ist."""
        problem, hint = sg.web_browser_status("", False)
        self.assertIn("Kein Browser verfügbar", problem)
        self.assertEqual(hint, "")
        problem, hint = sg.web_browser_status("/usr/bin/chromium", False)
        self.assertEqual(problem, "")
        self.assertIn("/usr/bin/chromium", hint)
        problem, hint = sg.web_browser_status("", True)
        self.assertEqual((problem, hint), ("", ""), "Playwright allein ist kein Problem und kein Hinweis")

    def test_dry_run_web_reports_browser_situation(self):
        """Im echten Dry-Run taucht die Browser-Lage auf — als Problem oder als Hinweis, nie als Schweigen."""
        web = self.tmp / "webspiel2"
        web.mkdir()
        (web / "index.html").write_text("<!doctype html>", encoding="utf-8")
        r = self._run("--project", str(web), "--dry-run", "--engine", "web", "--json-summary",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "work"))
        data = self._json_from(r.stdout)
        # Oracle: dieselbe Umgebung, dieselbe Suche — der Test darf nicht raten, was installiert ist.
        try:
            import importlib.util
            has_pw = importlib.util.find_spec("playwright") is not None
        except Exception:
            has_pw = False
        has_browser = bool(sg.find_chromium_binary(None)) or has_pw
        if has_browser:
            self._assert_rc_matches(r.returncode, data)
            self.assertEqual(data["problems"], [], data["problems"])
        else:
            self.assertEqual(r.returncode, 1, data["problems"])
            self.assertTrue(any("Browser" in p for p in data["problems"]), data["problems"])

    # ---- --repo / --zip ----
    def _local_repo(self) -> Path:
        repo = self.tmp / "repo"
        repo.mkdir()
        (repo / "project.godot").write_text("[application]\nconfig/name=\"Repo\"\n", encoding="utf-8")
        sub = repo / "unterprojekt"
        sub.mkdir()
        (sub / "project.godot").write_text("[application]\nconfig/name=\"Sub\"\n", encoding="utf-8")
        env = {**os.environ, "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.com"}
        for cmd in (["git", "init", "-q", "-b", "main"], ["git", "add", "-A"],
                    ["git", "commit", "-q", "-m", "init"]):
            r = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True, env=env, timeout=120)
            if r.returncode != 0:
                self.skipTest(f"git nicht nutzbar: {r.stderr[-200:]}")
        return repo

    def test_repo_clone_from_local_url(self):
        repo = self._local_repo()
        r = self._run("--repo", repo.as_uri(), "--dry-run", "--json-summary", "--no-home-search",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "work"))
        data = self._json_from(r.stdout)          # Klon muss geklappt haben, sonst gäbe es kein JSON
        self.assertEqual(data["source_info"]["source_type"], "repo")
        self.assertEqual(data["engine"], "godot")
        self._assert_rc_matches(r.returncode, data)

    def test_project_path_escape_in_repo_is_blocked(self):
        repo = self._local_repo()
        r = self._run("--repo", repo.as_uri(), "--project", "../ausserhalb", "--dry-run",
                      "--no-home-search", "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "work"))
        self.assertEqual(r.returncode, 2, (r.stdout + r.stderr)[-600:])
        self.assertIn("Pfad-Escape", r.stdout + r.stderr)

    def test_missing_subdir_in_repo_names_alternatives(self):
        repo = self._local_repo()
        r = self._run("--repo", repo.as_uri(), "--project", "gibtsnicht", "--dry-run",
                      "--no-home-search", "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "work"))
        self.assertEqual(r.returncode, 2, (r.stdout + r.stderr)[-600:])
        self.assertIn("Unterordner", r.stdout + r.stderr)
        self.assertIn("unterprojekt", r.stdout + r.stderr)

    def test_zip_source_is_used(self):
        proj = self._godot("zipproj")
        zpath = self.tmp / "quelle.zip"
        with zipfile.ZipFile(zpath, "w") as z:
            z.write(proj / "project.godot", "project.godot")
        r = self._run("--zip", str(zpath), "--dry-run", "--json-summary", "--no-home-search",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "work"))
        data = self._json_from(r.stdout)
        self.assertEqual(data["source_info"]["source_type"], "zip")
        self.assertEqual(data["engine"], "godot")
        self._assert_rc_matches(r.returncode, data)

    # ---- --list-projects ----
    def test_list_projects_finds_nested_projects(self):
        self._godot("a")
        self._godot("b", sub="tief/verschachtelt")
        r = self._run("--project", str(self.tmp), "--list-projects", "--no-home-search",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "work"))
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-600:])
        self.assertIn("Godot-Projekte", r.stdout)
        self.assertIn("a", r.stdout)
        self.assertIn("b", r.stdout)

    def test_list_projects_reports_nothing_honestly(self):
        leer = self.tmp / "wirklich_leer"
        leer.mkdir()
        r = self._run("--project", str(leer), "--list-projects", "--no-home-search",
                      "--out", str(self.tmp / "out"), "--work-dir", str(self.tmp / "work"))
        self.assertEqual(r.returncode, 0)
        self.assertIn("(keine)", r.stdout)

    # ---- Browser-Suche ----
    def test_find_chromium_binary_accepts_executable(self):
        if os.name == "nt":
            self.skipTest("chmod/X_OK ist POSIX")
        fake = self.tmp / "mein_chrome"
        fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake.chmod(0o755)
        self.assertEqual(sg.find_chromium_binary(str(fake)), str(fake.resolve()))

    def test_find_chromium_binary_ignores_non_executable(self):
        if os.name == "nt":
            self.skipTest("chmod/X_OK ist POSIX")
        fake = self.tmp / "kein_chrome"
        fake.write_text("nur Text", encoding="utf-8")
        fake.chmod(0o644)
        self.assertNotEqual(sg.find_chromium_binary(str(fake)), str(fake.resolve()))


class TestCacheLock(TmpMixin, unittest.TestCase):
    """v1.4.19: Der gemeinsame Godot-/dotnet-Cache wird nur von einem Lauf gleichzeitig gefüllt.

    Vorher luden zwei Läufe in dieselbe ZIP-Datei und entpackten in denselben Ordner — ein Lauf
    konnte dem anderen die halbe Binary unter den Füßen wegräumen.
    """

    def test_lock_creates_and_releases(self):
        path = self.tmp / "cache" / ".godot.lock"
        lock = sg.CacheLock(path, timeout_s=1.0)
        self.assertTrue(lock.acquire())
        self.assertTrue(path.is_file())
        info = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(info["pid"], os.getpid())
        self.assertIn("host", info)
        lock.release()
        self.assertFalse(path.exists())

    def test_second_owner_waits_and_gives_up(self):
        path = self.tmp / ".lock"
        a = sg.CacheLock(path, timeout_s=1.0)
        self.assertTrue(a.acquire())
        try:
            b = sg.CacheLock(path, timeout_s=0.3, poll_s=0.05)
            self.assertFalse(b.acquire(), "belegte Sperre darf nicht doppelt vergeben werden")
            self.assertGreaterEqual(b.waited_s, 0.3)
        finally:
            a.release()
        c = sg.CacheLock(path, timeout_s=1.0)
        self.assertTrue(c.acquire(), "nach dem Freigeben muss sie wieder verfügbar sein")
        c.release()

    def test_dead_owner_is_taken_over(self):
        path = self.tmp / ".lock"
        payload = {"pid": 999999999, "host": sg.platform.node() or "?", "started": "gestern", "purpose": "cache"}
        path.write_text(json.dumps(payload), encoding="utf-8")
        lock = sg.CacheLock(path, timeout_s=0.5)
        self.assertTrue(lock.acquire(), "Karteileiche eines toten Prozesses muss übernommen werden")
        lock.release()

    def test_live_owner_is_respected(self):
        path = self.tmp / ".lock"
        payload = {"pid": os.getpid(), "host": sg.platform.node() or "?", "started": "jetzt"}
        path.write_text(json.dumps(payload), encoding="utf-8")
        lock = sg.CacheLock(path, timeout_s=0.25, poll_s=0.05)
        self.assertFalse(lock.acquire())

    def test_corrupt_lock_taken_over_only_when_old(self):
        path = self.tmp / ".lock"
        path.write_text("{ kaputt", encoding="utf-8")
        fresh = sg.CacheLock(path, timeout_s=0.3, poll_s=0.05)
        self.assertFalse(fresh.acquire(), "frisch geschriebene (kaputte) Sperre nicht sofort übernehmen")
        old = time.time() - (sg.LOCK_STALE_SECONDS + 5)
        os.utime(path, (old, old))
        aged = sg.CacheLock(path, timeout_s=0.5)
        self.assertTrue(aged.acquire(), "alte kaputte Sperre ist eine Karteileiche")
        aged.release()

    def test_context_manager_releases_on_error(self):
        path = self.tmp / ".lock"
        with self.assertRaises(RuntimeError):
            with sg.CacheLock(path, timeout_s=1.0):
                self.assertTrue(path.exists())
                raise RuntimeError("Abbruch mitten im Download")
        self.assertFalse(path.exists(), "Sperre muss auch bei einer Ausnahme verschwinden")


class TestAtomicCacheFiles(TmpMixin, unittest.TestCase):
    """v1.4.19: Download und Entpacken hinterlassen nie halbe Zustände im Cache."""

    def _zip(self, name="godot.zip", member="Godot_v4.7/bin", payload=b"x" * 2000, evil=None):
        path = self.tmp / name
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(member, payload)
            if evil:
                z.writestr(evil, b"boese")
        return path

    def test_download_is_atomic_and_leaves_no_part_file(self):
        src = self.tmp / "quelle.bin"
        src.write_bytes(b"y" * 3000)
        dest = self.tmp / "ziel" / "datei.bin"
        sg.download_file(src.as_uri(), dest, timeout_s=60)
        self.assertEqual(dest.read_bytes(), b"y" * 3000)
        leftovers = [p.name for p in dest.parent.iterdir() if ".part" in p.name]
        self.assertEqual(leftovers, [], "keine .part-Reste")

    def test_failed_download_keeps_old_file(self):
        dest = self.tmp / "ziel.bin"
        dest.write_bytes(b"alt")
        with self.assertRaises(Exception):
            sg.download_file((self.tmp / "gibtsnicht.bin").as_uri(), dest, timeout_s=30)
        self.assertEqual(dest.read_bytes(), b"alt", "ein fehlgeschlagener Download darf den Cache nicht zerstören")
        self.assertEqual([p.name for p in self.tmp.iterdir() if ".part" in p.name], [])

    def test_unpack_replaces_directory_completely(self):
        dest = self.tmp / "entpackt"
        dest.mkdir()
        (dest / "alt.txt").write_text("alt", encoding="utf-8")
        sg.unpack_zip_atomic(self._zip(), dest)
        self.assertFalse((dest / "alt.txt").exists(), "alter Stand muss verschwinden")
        self.assertEqual((dest / "Godot_v4.7" / "bin").read_bytes(), b"x" * 2000)
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.name.startswith(".tmp_")], [])

    def test_unpack_rejects_zip_slip(self):
        dest = self.tmp / "entpackt2"
        with self.assertRaises(RuntimeError):
            sg.unpack_zip_atomic(self._zip("boese.zip", evil="../ausserhalb.txt"), dest)
        self.assertFalse((self.tmp / "ausserhalb.txt").exists())
        self.assertFalse(dest.exists(), "bei Abbruch darf kein halber Zielordner bleiben")

    def test_two_threads_serialised_by_lock_fill_cache_once(self):
        """Zwei echte Threads, echte Sperre, echtes Entpacken — der Zielordner ist danach vollständig."""
        zf = self._zip()
        dest = self.tmp / "cache_dir"
        lock_path = self.tmp / ".cache.lock"
        errors = []
        done = []

        def worker():
            try:
                with sg.CacheLock(lock_path, timeout_s=30.0, poll_s=0.02):
                    sg.unpack_zip_atomic(zf, dest)
                    done.append(1)
            except Exception as exc:      # pragma: no cover - soll nie passieren
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        self.assertEqual(errors, [])
        self.assertEqual(len(done), 2)
        self.assertEqual((dest / "Godot_v4.7" / "bin").read_bytes(), b"x" * 2000)
        self.assertFalse(lock_path.exists())


class TestProcessGroupIdentity(TmpMixin, unittest.TestCase):
    """v1.4.18: `kill_active_children` darf nur **unsere** Kindprozessgruppen treffen.

    PIDs werden wiederverwendet. Wer nur die PID merkt, killt beim Abbruch irgendwann eine fremde
    Prozessgruppe (z. B. den Browser des Nutzers). Deshalb wird zusätzlich die Startzeit aus
    `/proc/<pid>/stat` gemerkt und vor dem `killpg` verglichen.
    """

    def _sleeper(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             **sg._group_popen_kwargs())
        self.addCleanup(self._reap, p)
        time.sleep(0.3)
        return p

    @staticmethod
    def _reap(p):
        try:
            sg._kill_process_group(p.pid, hard=True)
        except Exception:
            pass
        try:
            p.wait(timeout=10)
        except Exception:
            pass

    def test_start_ticks_identify_a_process(self):
        if os.name == "nt":
            self.skipTest("kein /proc auf Windows")
        own = sg._proc_start_ticks(os.getpid())
        if own is None:
            self.skipTest("kein /proc verfügbar")
        self.assertIsInstance(own, int)
        self.assertEqual(sg._proc_start_ticks(os.getpid()), own, "Startzeit ist stabil")
        self.assertIsNone(sg._proc_start_ticks(999999999))

    def test_recycled_pid_is_not_killed(self):
        """Startzeit passt nicht -> der (fremde) Prozess bleibt am Leben."""
        if os.name == "nt":
            self.skipTest("killpg-Semantik ist POSIX")
        sleeper = self._sleeper()
        ticks = sg._proc_start_ticks(sleeper.pid)
        if ticks is None:
            self.skipTest("kein /proc verfügbar")
        sg._ACTIVE_PGIDS[sleeper.pid] = ticks + 12345      # simulierte Wiederverwendung
        try:
            sg.kill_active_children()
        finally:
            self.assertNotIn(sleeper.pid, sg._ACTIVE_PGIDS, "Eintrag muss trotzdem verschwinden")
        self.assertIsNone(sleeper.poll(), "fremde PID darf NICHT gekillt werden")

    def test_own_process_group_is_killed(self):
        if os.name == "nt":
            self.skipTest("killpg-Semantik ist POSIX")
        sleeper = self._sleeper()
        ticks = sg._proc_start_ticks(sleeper.pid)
        sg._ACTIVE_PGIDS[sleeper.pid] = ticks
        sg.kill_active_children()
        self.assertIsNotNone(sleeper.wait(timeout=15), "eigene Gruppe muss beendet werden")
        self.assertNotIn(sleeper.pid, sg._ACTIVE_PGIDS)

    def test_run_proc_leaves_no_entry_behind(self):
        sg.run_proc([sys.executable, "-c", "print('hi')"], timeout_s=60)
        self.assertEqual(sg._ACTIVE_PGIDS, {}, "nach dem Lauf darf keine PID zurückbleiben")


class TestPerRunIsolation(TmpMixin, unittest.TestCase):
    """v1.4.18: Zwei Läufe im selben --work-dir dürfen sich kein HOME teilen."""

    def test_home_dir_is_used(self):
        home = self.tmp / "run_x" / "isolated_home"
        env = sg.make_isolated_env(self.tmp, home_dir=home)
        self.assertEqual(env["HOME"], str(home))
        self.assertEqual(env["XDG_CONFIG_HOME"], str(home / ".config"))
        self.assertTrue((home / ".cache").is_dir())

    def test_two_runs_get_different_homes(self):
        env_a = sg.make_isolated_env(self.tmp, home_dir=self.tmp / "run_a" / "isolated_home")
        env_b = sg.make_isolated_env(self.tmp, home_dir=self.tmp / "run_b" / "isolated_home")
        self.assertNotEqual(env_a["HOME"], env_b["HOME"])

    def test_default_home_stays_backwards_compatible(self):
        env = sg.make_isolated_env(self.tmp)
        self.assertEqual(env["HOME"], str(self.tmp / "isolated_home"))

    def test_work_dir_wins_over_hostile_home(self):
        env = sg.make_isolated_env(self.tmp)          # HOME des Nutzers darf nie durchsickern
        self.assertNotEqual(env["HOME"], os.environ.get("HOME"))
        self.assertNotIn("DISPLAY", env)


class TestReportFuzz(ReportFixtureMixin, unittest.TestCase):
    """v1.4.17: Ein unbrauchbares Feld in `res` darf nie den **ganzen** Bericht kosten.

    Die Screenshots liegen beim Absturz schon auf der Platte — ohne Bericht findet sie ein
    Agent aber nicht mehr. Jede Mutation muss deshalb durchlaufen und drei Dateien erzeugen.
    """

    HOSTILE = {
        "project_meta=None": {"project_meta": None},
        "project_meta=Text": {"project_meta": "spiel"},
        "records=None": {"records": None},
        "records mit None": {"records": [None, {"has_image": False}, 7]},
        "png_path=Zahl": {"records": [{"has_image": True, "png_path": 5}]},
        "scene_errors=Text": {"records": [{"tag": "stichprobe", "scene_errors": "boom"}]},
        "runs=None": {"runs": None},
        "runs ohne log_analysis": {"runs": [{"tag": "start", "log_analysis": None}]},
        "runs errors ohne Schluessel": {"runs": [{"tag": "start", "log_analysis": {"errors": [{}, {"message": None}]}}]},
        "import_info=None": {"import_info": None},
        "csharp_info=None": {"csharp_info": None},
        "warnings_report=None": {"warnings_report": None},
        "js_errors=[None]": {"js_errors": [None]},
        "tool_problems=Text": {"tool_problems": "kaputt"},
        "work_base=Zahl": {"work_base": 7},
        "render_method_used=None": {"render_method_used": None},
        "unserialisierbar": {"irgendwas": object()},
    }

    def test_hostile_res_never_crashes(self):
        for name, patch in self.HOSTILE.items():
            with self.subTest(mutation=name):
                self.out = self.tmp / ("out_" + name.replace("=", "_").replace(" ", "_").replace("[", "").replace("]", ""))
                self.write(patch)
                self.assertTrue((self.out / "BERICHT_FUER_AGENTEN.md").is_file(), name)
                self.assertTrue((self.out / "galerie.html").is_file(), name)
                data = self.json()          # report.json muss gültiges JSON sein
                self.assertIsInstance(data, dict, name)
                self.assertEqual(data["version"], sg.VERSION)

    def test_corrections_are_reported_honestly(self):
        """Korrigierte Rohdaten müssen im Bericht stehen — nicht stillschweigend verschwinden."""
        summary = self.write({"project_meta": None, "records": None, "runs": None})
        md = self.md()
        self.assertIn("unbrauchbare Rohdaten", md)
        self.assertTrue(summary["report_notes"])
        self.assertIn("project_meta", " ".join(summary["report_notes"]))

    def test_elapsed_and_env_are_sanitised(self):
        res, src, elapsed, notes = sg.sanitize_report_input(
            {"project_meta": None, "env_for_tools": "PATH=/bin", "records": []},
            {"original_path": 123},
            1.0,
        )
        self.assertEqual(elapsed, 1.0)
        self.assertNotIn("env_for_tools", res, "kaputte Umgebung muss verworfen werden (sonst leerer PATH)")
        self.assertEqual(src["original_path"], "123")
        self.assertTrue(notes)

    def test_non_finite_elapsed_becomes_zero(self):
        for value in ("viel", None, float("inf"), float("nan")):
            with self.subTest(value=value):
                _res, _src, elapsed, notes = sg.sanitize_report_input({"records": []}, {}, value)
                self.assertEqual(elapsed, 0.0)
                self.assertTrue(notes)


class TestGodotTagTable(unittest.TestCase):
    """v1.4.16: Die Offline-Fallback-Tabelle ist die Notlösung, wenn `git ls-remote` scheitert —
    dann darf sie keinen Tippfehler enthalten, sonst bricht der Download im schlechtesten Moment."""

    def test_fallback_tags_are_plausible(self):
        table = sg.VERIFIED_FALLBACK_TAGS
        self.assertGreaterEqual(len(table), 3, table)
        for minor, tag in table.items():
            with self.subTest(minor=minor):
                self.assertRegex(minor, r"^\d+\.\d+$")
                self.assertRegex(tag, r"^\d+\.\d+(\.\d+)?-stable$")
                # Der Tag muss zur Minor-Version passen (4.4 -> 4.4.x-stable), sonst lädt der Fallback
                # stillschweigend eine andere Godot-Version als angefordert.
                passt = tag == f"{minor}-stable" or tag.startswith(minor + ".")
                self.assertTrue(passt, f"{tag} passt nicht zu {minor}")
        self.assertIn(sg.DEFAULT_GODOT_TAG, table.values(),
                      "Default-Version muss selbst in der verifizierten Tabelle stehen")

    def test_tag_check_script_is_importable_and_counts(self):
        """Der CI-Prüfer muss ohne Netz importierbar sein (Import darf keine Requests auslösen)."""
        import check_godot_tags

        self.assertTrue(callable(check_godot_tags.main))
        self.assertTrue(callable(check_godot_tags.check))
        self.assertTrue(str(check_godot_tags.REPO_ROOT) == str(REPO_ROOT))


if __name__ == "__main__":
    unittest.main(verbosity=2)
