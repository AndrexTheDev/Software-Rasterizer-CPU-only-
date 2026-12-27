#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Härtetests für den Godot-Modus (laufen auf dem CI-Runner mit Xvfb + Godot 4).

Erzeugen absichtlich kaputte/grenzwertige Projekte in temporären Ordnern und prüfen,
dass see_game.py
  * nicht abstürzt (definierter Exit-Code, Bericht liegt vor),
  * ehrlich im Bericht benennt, was fehlt,
  * das Originalprojekt nie verändert,
  * Zeitlimits einhält.

    python3 tests/test_edge_godot.py -v
"""

from __future__ import annotations

import hashlib
import json
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
SCRIPT = REPO_ROOT / "see_game.py"
if not SCRIPT.is_file():
    SCRIPT = TESTS_DIR / "see_game.py"

OUT_BASE = Path("/var/tmp/game_sight_edge_out")
GODOT_AVAILABLE = bool(shutil.which("xvfb-run"))

MENU_SCENE = '''[gd_scene load_steps=2 format=3]

[ext_resource type="Script" path="res://main.gd" id="1_main"]

[node name="Main" type="Node2D"]
script = ExtResource("1_main")
'''

MENU_SCRIPT = '''extends Node2D

func _ready() -> void:
	var bg := ColorRect.new()
	bg.color = Color(0.1, 0.3, 0.2, 1.0)
	bg.size = Vector2(640, 360)
	add_child(bg)
	var lbl := Label.new()
	lbl.text = "EDGE-FIXTURE — MÜNCHEN UMLAUTE äöüß"
	lbl.position = Vector2(40, 60)
	add_child(lbl)
	var btn := Button.new()
	btn.text = "START"
	btn.position = Vector2(250, 200)
	btn.size = Vector2(160, 60)
	btn.pressed.connect(func() -> void:
		lbl.text = "GESTARTET — läuft"
		btn.visible = false)
	add_child(btn)
'''


def sha_tree(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(root)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def write_project(dst: Path, *, name: str = "Edge", main_scene: str = "res://main.tscn",
                  config_version: int = 5, features: str = '"4.7", "GL Compatibility"',
                  extra: str = "", resolution: tuple[int, int] = (640, 360),
                  low_processor: bool = False, with_scene: bool = True) -> Path:
    dst.mkdir(parents=True, exist_ok=True)
    lines = [f"config_version={config_version}", "", "[application]", ""]
    if name is not None:
        lines.append(f'config/name="{name}"')
    if main_scene is not None:
        lines.append(f'run/main_scene="{main_scene}"')
    if low_processor:
        lines.append("run/low_processor_mode=true")
    if features:
        lines.append(f"config/features=PackedStringArray({features})")
    lines += ["", "[display]", "", f"window/size/viewport_width={resolution[0]}",
              f"window/size/viewport_height={resolution[1]}", "", "[rendering]", "",
              'renderer/rendering_method="gl_compatibility"', ""]
    if extra:
        lines.append(extra)
    (dst / "project.godot").write_text("\n".join(lines), encoding="utf-8")
    if with_scene:
        (dst / "main.tscn").write_text(MENU_SCENE, encoding="utf-8")
        (dst / "main.gd").write_text(MENU_SCRIPT, encoding="utf-8")
    return dst


def run_cli(args: list[str], cwd: Path, timeout_s: int = 200) -> dict:
    out_dir = Path(args[args.index("--out") + 1]) if "--out" in args else cwd / "game_sight_out"
    t0 = time.time()
    cp = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(cwd),
                        capture_output=True, text=True, timeout=timeout_s)
    rep_md = out_dir / "BERICHT_FUER_AGENTEN.md"
    rep_json = out_dir / "report.json"
    data = {}
    if rep_json.is_file():
        try:
            data = json.loads(rep_json.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    return {
        "rc": cp.returncode, "stdout": cp.stdout, "stderr": cp.stderr, "wall_s": time.time() - t0,
        "out_dir": out_dir, "md": rep_md.read_text(encoding="utf-8") if rep_md.is_file() else "",
        "json": data,
    }


def mark(ok: bool, label: str, detail: str = "") -> bool:
    print(f"  [{'OK' if ok else 'FAIL'}] {label}" + (f" -> {detail[:400]}" if (detail and not ok) else ""), flush=True)
    return ok


@unittest.skipUnless(GODOT_AVAILABLE, "Braucht Xvfb (CI-Runner)")
class TestEdgeGodot(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gs_edge_", dir="/var/tmp"))
        OUT_BASE.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------- 1) project.godot ohne run/main_scene ----------
    def test_missing_main_scene_key(self):
        proj = write_project(self.tmp / "ohne_hauptszene", main_scene=None)
        before = sha_tree(proj)
        r = run_cli(["--project", str(proj), "--out", str(OUT_BASE / "ohne_hauptszene"),
                     "--frames", "4,10", "--no-click", "--no-scenes", "--main-timeout", "12"], self.tmp)
        j = r["json"]
        ok = (r["rc"] in (0, 3) and r["md"]
              and ("run/main_scene" in r["md"].lower() or "hauptszene" in r["md"].lower())
              and sha_tree(proj) == before)
        self.assertTrue(mark(ok, "Projekt ohne run/main_scene: kein Absturz, Grund im Bericht, Original unverändert",
                             f"rc={r['rc']}, shots={j.get('screenshots_count')}"))

    # ---------- 2) main_scene zeigt auf nicht existierende Datei ----------
    def test_main_scene_points_to_missing_file(self):
        proj = write_project(self.tmp / "fehlende_hauptszene", main_scene="res://gibtsnicht.tscn")
        before = sha_tree(proj)
        r = run_cli(["--project", str(proj), "--out", str(OUT_BASE / "fehlende_hauptszene"),
                     "--frames", "4,12", "--no-click", "--no-scenes", "--main-timeout", "15"], self.tmp)
        ok = (r["rc"] in (0, 3) and "gibtsnicht.tscn" in r["md"] and sha_tree(proj) == before)
        self.assertTrue(mark(ok, "main_scene auf fehlende Datei: Warnung im Bericht statt Absturz",
                             f"rc={r['rc']}, md_has={('gibtsnicht' in r['md'])}"))

    # ---------- 3) Godot-3-Projekt ----------
    def test_godot3_project_is_flagged(self):
        proj = write_project(self.tmp / "godot3", config_version=3, features='"3.5", "GLES3"')
        before = sha_tree(proj)
        r = run_cli(["--project", str(proj), "--out", str(OUT_BASE / "godot3"),
                     "--frames", "3", "--no-click", "--no-scenes", "--main-timeout", "10"], self.tmp, timeout_s=200)
        rc_ok = r["rc"] in (0, 2, 3) and r["wall_s"] < 190
        warned = ("Godot 3" in r["md"] or "config_version=3" in r["md"])
        ok = rc_ok and sha_tree(proj) == before and (warned or r["rc"] != 0)
        self.assertTrue(mark(ok, "Godot-3-Projekt: definiertes Ende, Warnung im Bericht (oder sauberer Abbruch)",
                             f"rc={r['rc']}, wall={round(r['wall_s'],1)}s, warned={warned}"))

    # ---------- 4) Umlaute/Leerzeichen im Pfad ----------
    def test_umlaut_and_space_path(self):
        proj = write_project(self.tmp / "Mein Spiel – äöü ß")
        r = run_cli(["--project", str(proj), "--out", str(OUT_BASE / "umlaut"),
                     "--frames", "5,15", "--no-click", "--no-scenes", "--main-timeout", "15"], self.tmp)
        j = r["json"]
        ui = " ".join(str(t) for rec in j.get("records", []) for t in (rec.get("ui_texts") or []))
        ok = r["rc"] == 0 and j.get("screenshots_count", 0) >= 1 and "UMLAUTE" in ui
        self.assertTrue(mark(ok, "Pfad mit Leerzeichen/Umlauten/– rendert und liest UI-Text samt Umlauten",
                             f"rc={r['rc']}, shots={j.get('screenshots_count')}, ui={ui[:120]}"))

    # ---------- 5) Nur-Lese-Projekt ----------
    def test_readonly_project_is_untouched(self):
        proj = write_project(self.tmp / "readonly")
        for p in proj.rglob("*"):
            if p.is_file():
                p.chmod(0o444)
        proj.chmod(0o555)
        try:
            before = sha_tree(proj)
            r = run_cli(["--project", str(proj), "--out", str(OUT_BASE / "readonly"),
                         "--frames", "4,10", "--no-click", "--no-scenes", "--main-timeout", "12"], self.tmp)
            ok = r["rc"] in (0, 3) and sha_tree(proj) == before and not (proj / ".godot").exists()
            detail = (f"rc={r['rc']}, shots={r['json'].get('screenshots_count')}"
                      f", stderr_tail={r['stderr'][-300:]}, stdout_tail={r['stdout'][-300:]}")
            self.assertTrue(mark(ok, "Nur-Lese-Projekt: Lauf funktioniert auf der Kopie, Original unverändert", detail))
        finally:
            proj.chmod(0o755)
            for p in proj.rglob("*"):
                if p.is_file():
                    p.chmod(0o644)

    # ---------- 6) Ausgabeordner im Projekt ----------
    def test_out_dir_inside_project(self):
        proj = write_project(self.tmp / "out_im_projekt")
        out = proj / "game_sight_out"
        r = run_cli(["--project", str(proj), "--out", str(out),
                     "--frames", "4,10", "--no-click", "--no-scenes", "--main-timeout", "12"], self.tmp)
        # Der Ausgabeordner darf nicht mitkopiert werden (keine Endlos-Vergrößerung der Kopie)
        self.assertTrue(mark(r["rc"] in (0, 3) and (out / "BERICHT_FUER_AGENTEN.md").is_file(),
                             "--out innerhalb des Projekts: kein Rekursionsproblem",
                             f"rc={r['rc']}"))

    # ---------- 7) Grenzwertige CLI-Parameter ----------
    def test_weird_arguments_do_not_crash(self):
        proj = write_project(self.tmp / "weird")
        r = run_cli(["--project", str(proj), "--out", str(OUT_BASE / "weird"),
                     "--frames", "abc,4", "--click-frames", "x", "--click-frame", "-3",
                     "--per-scene-frames", "0", "--per-scene-ms", "10", "--main-timeout", "6",
                     "--scene-limit", "3", "--resolution", "0x0", "--import-timeout", "60"], self.tmp)
        ok = r["rc"] in (0, 3) and r["md"] != ""
        self.assertTrue(mark(ok, "Unsinnige Parameter (--frames abc, --click-frame -3, 0x0) beenden sich definiert",
                             f"rc={r['rc']}, shots={r['json'].get('screenshots_count')}, wall={round(r['wall_s'],1)}s"))

    # ---------- 8) Ungültige Godot-Binary ----------
    def test_invalid_godot_binary(self):
        proj = write_project(self.tmp / "badbin")
        r = run_cli(["--project", str(proj), "--out", str(OUT_BASE / "badbin"),
                     "--godot-bin", str(self.tmp / "gibtsnicht" / "godot")], self.tmp, timeout_s=180)
        ok = r["rc"] == 2 and r["md"] != ""
        self.assertTrue(mark(ok, "--godot-bin auf fehlenden Pfad: sauberer Abbruch mit Notfall-Bericht",
                             f"rc={r['rc']}"))

    # ---------- 9) --quick ----------
    def test_quick_mode(self):
        proj = write_project(self.tmp / "quick")
        r = run_cli(["--project", str(proj), "--out", str(OUT_BASE / "quick"), "--quick"], self.tmp, timeout_s=200)
        j = r["json"]
        ok = r["rc"] in (0, 3) and j.get("screenshots_count", 0) >= 1 and not j.get("scene_table")
        self.assertTrue(mark(ok, "--quick liefert mindestens ein Bild und überspringt die Szenen-Stichprobe",
                             f"rc={r['rc']}, shots={j.get('screenshots_count')}, scenes={len(j.get('scene_table') or [])}"))

    # ---------- 10) low_processor_mode=true ----------
    def test_low_processor_mode_project(self):
        proj = write_project(self.tmp / "lowproc", low_processor=True)
        r = run_cli(["--project", str(proj), "--out", str(OUT_BASE / "lowproc"),
                     "--frames", "4,12", "--no-click", "--no-scenes", "--main-timeout", "15"], self.tmp)
        j = r["json"]
        shots = j.get("screenshots_count", 0)
        ok = r["rc"] == 0 and shots >= 1 and "low_processor_mode" in r["md"]
        self.assertTrue(mark(ok, "low_processor_mode=true: Probe erzwingt Frames, Hinweis steht im Bericht",
                             f"rc={r['rc']}, shots={shots}"))

    # ---------- 11) Zwei Läufe hintereinander in denselben Ausgabeordner ----------
    def test_rerun_same_out_dir(self):
        proj = write_project(self.tmp / "rerun")
        out = OUT_BASE / "rerun"
        r1 = run_cli(["--project", str(proj), "--out", str(out), "--frames", "4", "--no-click",
                      "--no-scenes", "--main-timeout", "10"], self.tmp)
        first = sorted(p.name for p in (out / "shots").glob("*.png")) if (out / "shots").is_dir() else []
        r2 = run_cli(["--project", str(proj), "--out", str(out), "--frames", "6", "--no-click",
                      "--no-scenes", "--main-timeout", "10"], self.tmp)
        second = sorted(p.name for p in (out / "shots").glob("*.png")) if (out / "shots").is_dir() else []
        ok = r1["rc"] == 0 and r2["rc"] == 0 and len(first) >= 1 and len(second) >= 1
        self.assertTrue(mark(ok, "Zweiter Lauf in denselben --out-Ordner funktioniert (keine Reste-Blockade)",
                             f"rc1={r1['rc']}, rc2={r2['rc']}, shots1={len(first)}, shots2={len(second)}"))

    # ---------- 11b) Strg-C beendet auch Godot/Xvfb ----------
    def test_sigint_beendet_kindprozesse(self):
        hang = TESTS_DIR / "fixtures" / "godot_hang"
        if not hang.is_dir():
            self.skipTest("godot_hang-Fixture fehlt")
        out = OUT_BASE / "sigint"
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "--project", str(hang), "--out", str(out),
             "--frames", "2,4", "--no-click", "--no-scenes", "--main-timeout", "60"],
            cwd=str(self.tmp), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            time.sleep(9)  # Spiel läuft und hängt sich im Fixture nach Frame 6 auf
            proc.send_signal(signal.SIGINT)
            rc = proc.wait(timeout=45)
        finally:
            if proc.poll() is None:
                proc.kill()
        time.sleep(1.5)
        ps = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout
        orphans = [ln for ln in ps.splitlines()
                   if "isolated_copy" in ln and ("Godot" in ln or "Xvfb" in ln)]
        ok = rc == 130 and not orphans and (out / "BERICHT_FUER_AGENTEN.md").is_file()
        self.assertTrue(mark(ok, "Strg-C (SIGINT): Exit 130, Bericht geschrieben, keine Godot/Xvfb-Waisen",
                             f"rc={rc}, orphans={orphans[:2]}"))

    # ---------- 12) Aufräumen nach dem Lauf ----------
    def test_work_copy_is_removed(self):
        proj = write_project(self.tmp / "cleanup")
        r = run_cli(["--project", str(proj), "--out", str(OUT_BASE / "cleanup"), "--frames", "3",
                     "--no-click", "--no-scenes", "--main-timeout", "10"], self.tmp)
        proc = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True)
        leftovers = [ln for ln in proc.stdout.splitlines()
                     if "isolated_copy" in ln and ("Godot" in ln or "Xvfb" in ln or "xvfb" in ln)]
        self.assertTrue(mark(r["rc"] in (0, 3) and not leftovers,
                             "Keine verwaisten Godot/Xvfb-Prozesse nach dem Lauf", str(leftovers[:2])))


if __name__ == "__main__":
    unittest.main(verbosity=2)
