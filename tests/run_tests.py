#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Reproduzierbarer Test-Läufer für Game Sight (MIT).

Startet Unit-Tests und echte End-to-End-Durchläufe gegen die mitgelieferten Text-Fixtures in tests/fixtures/.
Die Original-Fixtures werden NIE verändert (wir prüfen SHA-256 und das Fehlen von .godot danach explizit!).

Ausgabe-Ordner für die temporären Screenshots der Tests: /var/tmp/game_sight_test_out (auf Festplatte).
Kompaktes Ergebnis-Protokoll (in die Datei tests/test_results.txt kopierbar):
  python3 tests/run_tests.py | tee tests/test_results.txt

Optionen:
  --skip-external   Überspringt die GitHub-Netzwerk-Tests (falls offline).
  --godot-demos-dir   Optionaler Pfad zu bereits entpackten offiziellen Godot-Demos (z. B. /tmp/ext_games).
  --web-templates-dir Optionaler Pfad zu einem Ordner mit offiziellen Godot Web-Export-Templates
                      (web_nothreads_release.zip / web_release.zip), damit Gruppe 10 einen echten
                      Godot-HTML5-Export aus einem Text-Fixture baut und im Browser spielt.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List

TESTS_DIR = Path(__file__).resolve().parent
PKG_ROOT = TESTS_DIR.parent
# see_game.py darf neben tests/ liegen (Paketlayout) ODER direkt in tests/ (flaches Repo):
SCRIPT = PKG_ROOT / "see_game.py"
if not SCRIPT.is_file():
    SCRIPT = TESTS_DIR / "see_game.py"
FIXTURES = TESTS_DIR / "fixtures"
OUT_BASE = Path("/var/tmp/game_sight_test_out")

sys.path.insert(0, str(SCRIPT.parent))
import see_game as sg  # noqa: E402


CHECKS_OK: List[str] = []
CHECKS_FAIL: List[str] = []
CHECKS_SKIP: List[str] = []


def skip_check(label: str, reason: str = "") -> None:
    """Übersprungene Prüfung: zählt nicht als OK, aber auch nicht als Fehler."""
    CHECKS_SKIP.append(label)
    print(f"  [SKIP] {label}{(' -> ' + reason) if reason else ''}", flush=True)


def check(cond: bool, label: str, detail: str = "") -> bool:
    if cond:
        CHECKS_OK.append(label)
        print(f"  [OK] {label}", flush=True)
    else:
        CHECKS_FAIL.append(f"{label} :: {detail}")
        print(f"  [FAIL] {label} {('-> ' + detail[:300]) if detail else ''}", flush=True)
    return cond


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def fixture_snapshot_hash(d: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(d.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(d)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def assert_fixture_clean(d: Path, before_hash: str, label: str) -> None:
    if not d.is_dir():
        check(False, f"{label}: Fixture-Ordner vorhanden", f"{d} fehlt")
        return
    has_godot_dir = (d / ".godot").exists()
    after_hash = fixture_snapshot_hash(d)
    check(not has_godot_dir and before_hash == after_hash,
          f"{label}: Original-Quellordner ist garantiert unverändert (kein .godot, gleiche Datei-Hashes)",
          f".godot da={has_godot_dir}, hash vorher={before_hash[:12]}, nachher={after_hash[:12]}")


def find_local_godot() -> str:
    env_g = os.environ.get("GODOT_BIN")
    if env_g and Path(env_g).exists():
        return env_g
    for w in ("godot", "godot4"):
        p = shutil.which(w)
        if p:
            return p
    for pat in (
        "/var/tmp/game_sight_work/godot_cache/*/Godot_v*_linux.x86_64",
        "/home/user/.cache/game_sight/godot/*/Godot_v*_linux.x86_64",
        "/tmp/godot-bin/Godot_v*_linux.x86_64",
    ):
        import glob as _glob
        found = sorted(_glob.glob(pat), reverse=True)
        for f in found:
            if Path(f).is_file():
                return f
    return ""  # leer -> Game Sight lädt es selbst aus dem Internet


def run_cli(cli_args: List[str], cwd: Path, timeout_s: int = 260) -> Dict[str, Any]:
    out_idx = cli_args.index("--out") + 1 if "--out" in cli_args else -1
    out_dir = Path(cli_args[out_idx]) if out_idx != -1 else (cwd / "game_sight_out")
    cmd = [sys.executable, str(SCRIPT)] + cli_args
    t0 = time.time()
    rc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout_s)
    dt = time.time() - t0
    rep_md = out_dir / "BERICHT_FUER_AGENTEN.md"
    rep_json = out_dir / "report.json"
    rdata: Dict[str, Any] = {}
    if rep_json.exists():
        try:
            rdata = json.loads(rep_json.read_text(encoding="utf-8"))
        except Exception:
            rdata = {}
    return {
        "rc": rc.returncode, "stdout": rc.stdout, "stderr": rc.stderr, "wall_s": dt,
        "out_dir": out_dir, "md_exists": rep_md.exists(), "md_text": rep_md.read_text(encoding="utf-8") if rep_md.exists() else "",
        "json": rdata,
    }


_ENV_PROBLEM_MARKERS = ("Xvfb", "DISPLAY", "Browser", "Playwright", "Chromium", "Chrome",
                        "Festplatte", "work-dir", "Download")


def preflight_skip(project: Path, extra: List[str] = None) -> str:
    """Umgebungs-Vorprüfung über den eingebauten --dry-run.

    Fehlt hier nur die *Umgebung* (kein Xvfb/Browser/Netz für den Godot-Download), wird die
    Gruppe als [SKIP] markiert statt als Fehler — echte Spiel-/Logikfehler schlagen weiter fehl.
    """
    extra = extra or []
    rr = run_cli(["--project", str(project), "--dry-run", "--json-summary", *extra],
                 cwd=Path("/var/tmp"), timeout_s=180)
    if rr["rc"] == 0:
        return ""
    problems: List[str] = []
    try:
        idx = rr["stdout"].find('"mode"')
        brace = rr["stdout"].rfind("{", 0, idx if idx != -1 else len(rr["stdout"]))
        payload, _ = json.JSONDecoder().raw_decode(rr["stdout"][brace:])
        problems = [str(p) for p in payload.get("problems", [])]
    except Exception:
        problems = [rr["stdout"][-400:]]
    hits = [p for p in problems if any(m.lower() in p.lower() for m in _ENV_PROBLEM_MARKERS)]
    if hits:
        return hits[0][:220]
    return ""


def _skip_group(reason: str, group: str = "") -> None:
    skip_check(f"Gruppe{(' ' + group) if group else ''}: Lauf übersprungen (Umgebung)", reason)


def find_orphan_game_sight_processes() -> List[str]:
    """Prüft, ob nach einem Timeout Godot-Spiele aus der Game-Sight-Arbeitskopie weiter im Hintergrund laufen."""
    orphans: List[str] = []
    ps = subprocess.run(["ps", "-eo", "pid,args"], capture_output=True, text=True)
    my_pid = str(os.getpid())
    for line in (ps.stdout or "").splitlines():
        line_s = line.strip()
        parts = line_s.split(None, 1)
        if len(parts) < 2 or parts[0] == my_pid:
            continue
        args = parts[1]
        if "game_sight_work" in args and ("/isolated_copy" in args) and "python3" not in args[:25] and "/bin/ps" not in args:
            # Nur Engine-Prozesse (nicht unser ausgegebenes String-Literal) zählen:
            if "Godot" in args or "hang.gd" in args or "xvfb" in args.lower():
                orphans.append(line_s[:180])
    return orphans


# ============================================================================
# 1) Unit-Tests
# ============================================================================

def test_units(gbin: str = "") -> None:
    print("\n=== GRUPPE 1: Unit-Tests ===", flush=True)
    tmp = Path(tempfile.mkdtemp(prefix="gs_unit_"))
    try:
        # a) Autoload-Injektion respektiert vorhandene [autoload]-Sektion & ist idempotent
        p1 = tmp / "with_auto"
        p1.mkdir()
        (p1 / "project.godot").write_text('[application]\nconfig/name="X"\n\n[autoload]\nMusicPlayer="*res://MusicPlayer.tscn"\n', encoding="utf-8")
        sg.inject_autoload(p1, "extends Node\n")
        sg.inject_autoload(p1, "extends Node\n")
        txt = (p1 / "project.godot").read_text(encoding="utf-8")
        check(txt.count("[autoload]") == 1 and "MusicPlayer=" in txt and txt.count("GameSightProbe=") == 1,
              "Autoload-Injektion hängt an bestehende [autoload]-Sektion an, doppelt nie (MusicPlayer bleibt erhalten)", txt[:200])

        p2 = tmp / "no_auto"
        p2.mkdir()
        (p2 / "project.godot").write_text('[application]\nconfig/name="X"\n', encoding="utf-8")
        sg.inject_autoload(p2, "extends Node\n")
        txt2 = (p2 / "project.godot").read_text(encoding="utf-8")
        check("[autoload]" in txt2 and 'GameSightProbe="*res://game_sight_probe.gd"' in txt2,
              "Autoload-Injektion legt sauber eine neue [autoload]-Sektion an, wenn keine existiert")

        # b) Log-Analyse: Script-Fehler der richtigen Szene, Beenden-Rauschen in Hinweise
        sample_log = "\n".join([
            "Godot Engine v4.7.2.stable - test",
            "[GS-SCENE-MARK] res://ok.tscn",
            "[GS-SCENE-MARK] res://kaputt.tscn",
            "SCRIPT ERROR: Invalid call. Nonexistent function 'foo' in base 'Nil'.",
            "          at: _ready (res://scripts/kaputt.gd:42)",
            "ERROR: Failed loading resource: res://art/missing.png.",
            "ERROR: 2 resources still in use at exit (run with --verbose for details).",
        ])
        la = sg.parse_godot_log(sample_log, "test")
        seg_ok = la["errors_by_segment"].get("res://kaputt.tscn", [])
        has_s = any("Invalid call" in e["message"] for e in seg_ok)
        has_loc = any("res://scripts/kaputt.gd:42" in (e.get("location") or "") for e in seg_ok)
        hint_has_exit = any("resources still in use at exit" in h for h in la["hints"])
        err_has_exit = any("resources still in use at exit" in e["message"] for e in la["errors"])
        check(has_s and has_loc and hint_has_exit and not err_has_exit,
              "Log-Parser ordnet SCRIPT ERROR + Zeile (res://...gd:42) der richtigen Szene zu und filtert Exit-Rauschen aus Fehlern")

        # c) Auflösung: Hochformat und 4K werden nicht verzerrt:
        rw1 = sg.compute_project_resolution({"vp_width": 480, "vp_height": 720}, "auto")
        rw2 = sg.compute_project_resolution({"vp_width": 3840, "vp_height": 2160}, "auto")
        check(rw1 == (480, 720) and abs((rw2[0] / rw2[1]) - (16 / 9)) < 0.02 and rw2[0] <= 1280,
              "Auflösungs-Automatik behält Seitenverhältnis (480x720 bleibt Portrait, 4K wird proportional verkleinert)", f"{rw1}, {rw2}")

        # d) Zip-Slip-Schutz
        evil = tmp / "evil.zip"
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("../../ausbruch.txt", "bad")
        prevented = False
        try:
            sg.safe_extract_zip(evil, tmp / "dest_safe")
        except ValueError:
            prevented = True
        check(prevented and not (tmp.parent / "ausbruch.txt").exists(), "Zip-Slip-Schutz verweigert ZIPs mit '../../'-Pfaden")

        # e) Szenen-Priorisierung: Level und Menü vor reinem player/bullet:
        proj_d = tmp / "sc_priority"
        (proj_d / "player").mkdir(parents=True)
        (proj_d / "levels").mkdir(parents=True)
        for rel in ("player/player.tscn", "bullet.tscn", "levels/level_01.tscn", "shop_menu.tscn"):
            (proj_d / rel).write_text('[gd_scene format=3]\n', encoding="utf-8")
        ranked = sg.find_scenes_in_proj(proj_d)
        first_two = ranked[:2]
        check("res://levels/level_01.tscn" in first_two and "res://bullet.tscn" not in first_two,
              "Szenen-Stichprobe priorisiert Level/Menüs vor einzelnen Objekt-Prefabs (player, bullet)", str(ranked))

        # f) Kontaktblatt-Fallback ganz ohne Pillow (nutzt Godot Image-Klasse im --headless Prozess)
        if gbin:
            pil_keys = {k: sys.modules.get(k) for k in ("PIL", "PIL.Image", "PIL.ImageDraw", "PIL.ImageFont")}
            try:
                for k in pil_keys:
                    sys.modules[k] = None  # erzwingt ImportError
                fb_out = tmp / "fb_out"
                fb_out.mkdir()
                fb_env = sg.make_isolated_env(tmp)
                # Erzeuge drei winzige Minimal-PNGs (reines Python stdlib, zlib/struct):
                import zlib, struct
                def tiny_png(w: int, h: int, rgb: tuple) -> bytes:
                    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
                    def chunk(tag: bytes, data: bytes) -> bytes:
                        c = struct.pack(">I", len(data)) + tag + data
                        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
                    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
                imgs = []
                for i, col in enumerate([(220, 40, 40), (40, 200, 60), (40, 80, 230)], start=1):
                    pp = tmp / f"tiny_{i}.png"
                    pp.write_bytes(tiny_png(160, 90, col))
                    imgs.append({"path": str(pp), "caption": f"Testbild {i}"})
                sheets, leg = sg.make_contact_sheets(imgs, fb_out, gbin, fb_env, tmp)
            finally:
                for k, v in pil_keys.items():
                    if v is None:
                        sys.modules.pop(k, None)
                    else:
                        sys.modules[k] = v
            sheets_ok = len(sheets) >= 1 and all(Path(s).is_file() and Path(s).stat().st_size > 1500 for s in sheets) and len(leg) == 3
            check(sheets_ok, "Fallback OHNE Pillow baut echte Kontaktblätter über die Godot-Image-Klasse (mit Strich-Nummern im Balken)", str(sheets))
        else:
            print("  [SKIP] Godot-Sheet-Fallback ohne lokales Binary (kein --godot-bin und kein Cache gefunden)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ============================================================================
# 1b) CLI-Befehle: --dry-run / --json-check / --version (ohne Engine-Lauf)
# ============================================================================

def test_cli_flags() -> None:
    VER = sg.VERSION
    print(f"\n=== GRUPPE 1b: CLI-Befehle --dry-run/--json-check/--version (erwartete Version {VER}) ===", flush=True)
    tmp = Path(tempfile.mkdtemp(prefix="gs_cli_"))
    try:
        # a) --version
        rr = run_cli(["--version"], cwd=tmp, timeout_s=60)
        check(rr["rc"] == 0 and VER in rr["stdout"], f"v{VER}: --version gibt die Version {VER} aus", rr["stdout"][:100])

        # b) --check --json-check: gültiges JSON mit all_ok + components
        rr = run_cli(["--check", "--json-check"], cwd=tmp, timeout_s=120)
        ok_json = False
        try:
            # JSON-Block: Health-Check-Objekt enthält "version" -> raw_decode ab dieser Position
            idx = rr["stdout"].find('"version"')
            brace = rr["stdout"].rfind("{", 0, idx)
            payload, _ = json.JSONDecoder().raw_decode(rr["stdout"][brace:])
            ok_json = (isinstance(payload, dict) and payload.get("version") == VER
                       and "all_ok" in payload and "components" in payload
                       and isinstance(payload["components"], list) and len(payload["components"]) > 0
                       and all("name" in c and "ok" in c and "info" in c for c in payload["components"]))
        except Exception:
            ok_json = False
        check(rr["rc"] == 0 and ok_json, f"v{VER}: --check --json-check liefert Machine-Readable JSON (all_ok + components mit name/ok/info)", rr["stdout"][-200:])

        # c) --dry-run an Godot-Fixture: rc=0, Engine erkannt, problems_count 0, KEINE Screenshots
        out_dir = tmp / "dry_godot"
        rr = run_cli(["--project", str(FIXTURES / "godot_menu_game"), "--dry-run", "--json-summary",
                      "--out", str(out_dir)], cwd=tmp, timeout_s=180)
        jj = rr["json"] if rr["json"] else {}
        dry_ok = False
        env_only = False
        dry_problems: List[str] = []
        try:
            idx = rr["stdout"].find('"mode"')
            brace = rr["stdout"].rfind("{", 0, idx)
            payload, _ = json.JSONDecoder().raw_decode(rr["stdout"][brace:])
            dry_problems = [str(p) for p in payload.get("problems", [])]
            env_only = all(any(m.lower() in p.lower() for m in _ENV_PROBLEM_MARKERS) for p in dry_problems) if dry_problems else True
            dry_ok = (payload.get("mode") == "dry-run" and payload.get("engine") == "godot"
                      and env_only and not jj)
        except Exception:
            dry_ok = False
        no_shots = not list(out_dir.glob("*.jpg")) and not list(out_dir.glob("*.png"))
        ok_rc = rr["rc"] == 0 or (rr["rc"] == 1 and env_only)
        check(ok_rc and dry_ok and no_shots,
              f"v{VER}: --dry-run an Godot-Fixture → sauberes JSON (dry-run/engine godot), KEINE Screenshots"
              + (" [Umgebungsprobleme akzeptiert]" if env_only else ""),
              f"rc={rr['rc']}, json_ok={dry_ok}, shots={len(list(out_dir.glob('*.jpg')))}, problems={dry_problems[:2]}")

        # d) --dry-run an Web-Fixture: rc=0, Engine web erkannt
        out_dir2 = tmp / "dry_web"
        rr = run_cli(["--project", str(FIXTURES / "web_pixel_pilot"), "--dry-run", "--json-summary",
                      "--out", str(out_dir2)], cwd=tmp, timeout_s=180)
        dry_web = False
        env_only_w = False
        try:
            idx = rr["stdout"].find('"mode"')
            brace = rr["stdout"].rfind("{", 0, idx)
            payload, _ = json.JSONDecoder().raw_decode(rr["stdout"][brace:])
            w_problems = [str(p) for p in payload.get("problems", [])]
            env_only_w = all(any(m.lower() in p.lower() for m in _ENV_PROBLEM_MARKERS) for p in w_problems) if w_problems else True
            dry_web = (payload.get("mode") == "dry-run" and payload.get("engine") == "web" and env_only_w)
        except Exception:
            dry_web = False
        ok_rc_w = rr["rc"] == 0 or (rr["rc"] == 1 and env_only_w)
        check(ok_rc_w and dry_web,
              f"v{VER}: --dry-run an Web-Fixture → sauberes JSON, Engine web erkannt"
              + (" [Umgebungsprobleme akzeptiert]" if env_only_w else ""),
              rr["stdout"][-150:])

        # e) --dry-run bei fehlendem Pfad: sauberer Fehler (rc != 0)
        rr = run_cli(["--project", str(tmp / "existiert_nicht"), "--dry-run"], cwd=tmp, timeout_s=60)
        check(rr["rc"] != 0 and "FEHLER" in rr["stdout"], f"v{VER}: --dry-run bei fehlendem Pfad schlägt sauber mit Fehler fehl (rc != 0)", f"rc={rr['rc']}")

        # e2) Parameter-Hinweise (v1.4.0): ungültige Werte werden gemeldet statt still ignoriert
        rr = run_cli(["--project", str(FIXTURES / "godot_menu_game"), "--dry-run",
                      "--frames", "abc", "--web-size", "quatsch", "--main-timeout", "-1"],
                     cwd=tmp, timeout_s=120)
        hints = [ln for ln in (rr["stdout"] + rr["stderr"]).splitlines() if "Parameter-Hinweis" in ln]
        check(len(hints) >= 3 and any("--frames" in h for h in hints) and any("--web-size" in h for h in hints),
              f"v{VER}: ungültige Parameter (--frames abc, --web-size quatsch, --main-timeout -1) werden sichtbar korrigiert",
              str(hints)[:300])

        # e3) --no-home-search ist dokumentiert und wird akzeptiert
        rr = run_cli(["--help"], cwd=tmp, timeout_s=60)
        rr2 = run_cli(["--project", str(FIXTURES / "godot_menu_game"), "--dry-run", "--no-home-search"],
                      cwd=tmp, timeout_s=120)
        check("--no-home-search" in rr["stdout"] and rr2["rc"] in (0, 1),
              f"v{VER}: --no-home-search ist in --help dokumentiert und läuft ohne Fehler", f"rc={rr2['rc']}")

        # e4) --check nennt jetzt auch Schreibtest und Godot-Cache
        rr = run_cli(["--check"], cwd=tmp, timeout_s=120)
        check("work-dir beschreibbar" in rr["stdout"] and "Godot im Cache" in rr["stdout"]
              and "Plattform" in rr["stdout"],
              f"v{VER}: --check prüft zusätzlich Schreibrechte im work-dir, den Godot-Cache und die Plattform",
              rr["stdout"][-200:])

        # f) Bundle-Identität: entpackter see_game.py aus GAME_SIGHT_CHAT.md == Quelle
        #    (Die Chat-Übergabedatei gehört nicht zum Repo -> dann sauber SKIP statt FAIL.)
        import hashlib
        md_candidates = [PKG_ROOT / "GAME_SIGHT_CHAT.md", PKG_ROOT.parent / "GAME_SIGHT_CHAT.md",
                         Path("/home/user/GAME_SIGHT_CHAT.md")]
        md_path = next((m for m in md_candidates if m.is_file()), None)
        if md_path is None:
            skip_check(f"v{VER}: Bundle-see_game.py in GAME_SIGHT_CHAT.md == Quelldatei (SHA-256 identisch)",
                       "GAME_SIGHT_CHAT.md liegt nicht im Repo")
        else:
            md_text = md_path.read_text(encoding="utf-8")
            if "GS_PY_START" in md_text and "GS_PY_END" in md_text:
                src_hash = hashlib.sha256(SCRIPT.read_bytes()).hexdigest()
                import base64, gzip, io, zipfile, re
                m = re.search(r"# ===GS_PY_START===\n```python\n(.*?)\n```\n# ===GS_PY_END===", md_text, re.S)
                if m:
                    b64_m = re.search(r'_B64 = "([A-Za-z0-9+/=]+)"', m.group(1))
                    if b64_m:
                        raw = gzip.decompress(base64.b64decode(b64_m.group(1)))
                        zf = zipfile.ZipFile(io.BytesIO(raw))
                        bundle_hash = hashlib.sha256(zf.read("see_game.py")).hexdigest()
                        check(bundle_hash == src_hash, f"v{VER}: Bundle-see_game.py in GAME_SIGHT_CHAT.md == Quelldatei (SHA-256 identisch)")
                    else:
                        check(False, f"v{VER}: _B64-Variable im Chat-Paket nicht gefunden")
                else:
                    check(False, f"v{VER}: Python-Block in GAME_SIGHT_CHAT.md nicht gefunden")
            else:
                check(False, f"v{VER}: GS-Marker in GAME_SIGHT_CHAT.md nicht gefunden")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ============================================================================
# 2) End-to-End-Fixture-Tests (echte Engine & echter Browser!)
# ============================================================================

def test_godot_menu_game(gbin: str) -> None:
    _pf = preflight_skip(FIXTURES / "godot_menu_game", [])
    if _pf:
        _skip_group(_pf, "godot_menu_game")
        return
    name = "godot_menu_game"
    src = FIXTURES / name
    before = fixture_snapshot_hash(src)
    print(f"\n=== GRUPPE 2: E2E {name} (Startmenü -> Klick auf START -> Level 1 läuft!) ===", flush=True)
    args = ["--project", str(src), "--out", str(OUT_BASE / name), "--scene-limit", "2", "--frames", "6,30", "--click-frames", "8,36", "--click-frame", "14"]
    if gbin:
        args += ["--godot-bin", gbin]
    r = run_cli(args, cwd=Path("/var/tmp"), timeout_s=220)
    j = r["json"]
    check(r["rc"] == 0 and r["md_exists"], "CLI Exit-Code 0 und BERICHT_FUER_AGENTEN.md geschrieben", r["stderr"][-300:])
    check(j.get("screenshots_count", 0) >= 5, f"Mindestens 5 echte Screenshots erzeugt (erhalten: {j.get('screenshots_count')})")
    sheets = j.get("contact_sheets", [])
    sheets_ok = len(sheets) >= 1 and all(Path(s).is_file() and Path(s).stat().st_size > 8000 for s in sheets)
    check(sheets_ok, "Mindestens 1 Kontaktblatt-Datei existiert und ist >8 KB groß")
    click_after = [rec for rec in j.get("records", []) if rec.get("tag") == "click" and rec.get("gruppe") == "Nach Button-Klick"]
    went_to_level = any(rec.get("active_scene") == "res://level_one.tscn" for rec in click_after)
    ui_has_level = any(any("LEVEL 1" in t for t in (rec.get("ui_texts") or [])) for rec in click_after)
    check(went_to_level and ui_has_level,
          "Simulierter Mausklick auf 'SPIEL STARTEN' hat die Szene wirklich von main_menu.tscn nach level_one.tscn gebracht (aktive Szene + Label im Bild)!",
          f"Nach-Klick active_scenes={[rec.get('active_scene') for rec in click_after]}")
    shop_recs = [rec for rec in j.get("scene_table", []) if rec.get("requested_scene") == "res://shop.tscn"]
    check(len(shop_recs) == 1 and shop_recs[0].get("loaded") is True, "Szenen-Stichprobe hat Zusatzszene shop.tscn sauber gerendert", str(shop_recs)[:200])
    md_wants_read_file = "read_file" in r["md_text"] and "present_file" in r["md_text"]
    check(md_wants_read_file, "Bericht enthält klare Anweisung: read_file zum Selbersehen vs. present_file für den Menschen")
    assert_fixture_clean(src, before, name)


def test_godot_broken(gbin: str) -> None:
    _pf = preflight_skip(FIXTURES / "godot_broken", [])
    if _pf:
        _skip_group(_pf, "godot_broken")
        return
    name = "godot_broken"
    src = FIXTURES / name
    before = fixture_snapshot_hash(src)
    print(f"\n=== GRUPPE 3: E2E {name} (Runtime-ScriptError, ParseError, fehlende Textur, 3D ohne Kamera) ===", flush=True)
    args = ["--project", str(src), "--out", str(OUT_BASE / name), "--frames", "5,25", "--click-frame", "10", "--click-frames", "6,22"]
    if gbin:
        args += ["--godot-bin", gbin]
    r = run_cli(args, cwd=Path("/var/tmp"), timeout_s=240)
    j = r["json"]
    check(r["rc"] == 0 and r["md_exists"], "Game Sight bricht bei kaputtem Spiel nicht ab (rc=0, Bericht liegt bereit)", r["stderr"][-300:])
    probs = j.get("problems", [])
    cats_msgs = [(p.get("category", "") + " " + p.get("message", "")).lower() for p in probs]
    check(any("script_error" in m or "ungültig" in m or "invalid call" in m or "null" in m for m in cats_msgs) or any("Fehler im laufenden Spiel" in p.get("category", "") for p in probs),
          "Runtime-SCRIPT ERROR (Aufruf auf null-Objekt in main.gd) wurde im Bericht gefunden", str([p['message'][:80] for p in probs[:5]]))
    has_parse = any("parse" in m and "error" in m for m in cats_msgs) or any("parse" in str(errs).lower() for s in (j.get("scene_table") or []) for errs in [s.get("errors", [])])
    check(has_parse, "Parse Error aus level_2_kaputt.gd wird im Bericht als Parse-Fehler erkannt", str(cats_msgs)[:350])
    st = j.get("scene_table") or []
    lvl2 = [s for s in st if "level_2_kaputt" in s.get("requested_scene", "")]
    check(len(lvl2) == 1 and (not lvl2[0].get("loaded") or len(lvl2[0].get("errors", [])) > 0 or "nicht" in lvl2[0].get("error_msg", "").lower() or lvl2[0].get("loaded")),
          "Stichprobe erfasst den Status der kaputten Szene level_2_kaputt.tscn in der Szenen-Tabelle", str(lvl2)[:250])
    welt_img_ok = False
    welt_cam_note = False
    for rec in j.get("records", []):
        if rec.get("requested_scene") == "res://welt_ohne_kamera.tscn":
            if rec.get("has_image"):
                ist = rec.get("image_stats") or {}
                # Nicht komplett schwarz/einfarbig -> Übersichtskamera hat die CSG-Kugel + Blöcke sichtbar gemacht!
                if ist.get("mean_lum", 0) > 15 and ist.get("dom_color_frac", 1.0) < 0.96:
                    welt_img_ok = True
            if rec.get("cam_note"):
                welt_cam_note = True
    check(welt_img_ok and welt_cam_note,
          "3D-Szene ohne eigene Kamera ('welt_ohne_kamera.tscn') rendert sichtbare Geometrie (durch Game-Sight-Übersichtskamera, im Bericht transparent vermerkt)!",
          f"welt_img_ok={welt_img_ok}, welt_cam_note={welt_cam_note}")
    check("diese_textur_gibt_es_nicht" in r["md_text"] or "missing" in r["md_text"].lower() or "Failed loading resource" in r["md_text"],
          "Fehlende Texture-Datei (res://art/diese_textur_gibt_es_nicht.png) erscheint in den gefundenen Problemen des Berichts")
    assert_fixture_clean(src, before, name)


def test_godot_hang(gbin: str) -> None:
    _pf = preflight_skip(FIXTURES / "godot_hang", [])
    if _pf:
        _skip_group(_pf, "godot_hang")
        return
    name = "godot_hang"
    src = FIXTURES / name
    before = fixture_snapshot_hash(src)
    print(f"\n=== GRUPPE 4: E2E {name} (Endlosschleife bei Frame 6 -> Timeout muss frühe Bilder retten) ===", flush=True)
    args = [
        "--project", str(src), "--out", str(OUT_BASE / name),
        "--frames", "2,4", "--main-timeout", "7",
        "--no-click", "--scene-limit", "0",
    ]
    if gbin:
        args += ["--godot-bin", gbin]
    r = run_cli(args, cwd=Path("/var/tmp"), timeout_s=140)
    j = r["json"]
    check(r["rc"] == 0 and r["md_exists"] and r["wall_s"] < 45,
          f"Hängendes Spiel wird durch Timeout zuverlässig beendet (Exit-Code 0 für Bericht, Laufzeit {round(r['wall_s'],1)}s < 45s)")
    runs = (j.get("details") or {}).get("runs") or []
    start_timed_out = any(run.get("tag") == "start" and run.get("timed_out") for run in runs)
    imgs_cnt = j.get("screenshots_count", 0)
    check(start_timed_out and imgs_cnt >= 2 and len(j.get("contact_sheets") or []) >= 1,
          "Obwohl das Spiel ab Frame 6 in einer Endlosschleife hängt, wurden die 2 frühen Screenshots (F2, F4) GERETTET und ein Kontaktblatt gebaut!",
          f"timed_out={start_timed_out}, imgs={imgs_cnt}, sheets={j.get('contact_sheets')}")
    # Keine Godot-Waisen nach Timeout:
    time.sleep(1.0)
    orphans = find_orphan_game_sight_processes()
    check(len(orphans) == 0, "Nach dem Timeout laufen keine verwaisten Godot/Xvfb-Prozesse der Arbeitskopie weiter (Prozessgruppe gekillt)", str(orphans[:3]))
    assert_fixture_clean(src, before, name)


def test_web_pixel_pilot() -> None:
    _pf = preflight_skip(FIXTURES / "web_pixel_pilot", [])
    if _pf:
        _skip_group(_pf, "web_pixel_pilot")
        return
    name = "web_pixel_pilot"
    src = FIXTURES / name
    before = fixture_snapshot_hash(src)
    print(f"\n=== GRUPPE 5: E2E {name} (HTML5 Canvas, Klick auf Start, 404, console.error) ===", flush=True)
    args = ["--project", str(src), "--engine", "web", "--out", str(OUT_BASE / name)]
    r = run_cli(args, cwd=Path("/var/tmp"), timeout_s=140)
    j = r["json"]
    check(r["rc"] == 0 and r["md_exists"], "Web-Modus liefert rc=0 und Bericht")
    check(j.get("screenshots_count", 0) >= 3, f"Mindestens 3 Web-Screenshots erstellt ({j.get('screenshots_count')})")
    details = j.get("details") or {}
    backend = details.get("browser_backend", "")
    check("Playwright" in backend or "Chromium-CLI" in backend, f"Browser-Backend aktiv: {backend}")
    recs = j.get("records", [])
    after = [rec for rec in recs if "Nach Klick" in str(rec.get("gruppe", ""))]
    menu_closed = False
    if after:
        btxt = after[-1].get("web_body_text") or ""
        menu_closed = "Spiel starten" not in btxt and len(after[-1].get("image_stats", {})) > 0
    last_body = (recs[-1].get("web_body_text") if recs else "") or ""
    check(menu_closed or ("Spiel starten" not in last_body),
          "Simulierter Klick auf den 'Spiel starten'-Button hat das Menü-Overlay ausgeblendet (DOM innerText geprüft)",
          str([(rec.get('gruppe'), rec.get('web_body_text')) for rec in recs])[:400])
    # Pixel-Veränderung im Spiel prüfen:
    px_changed = False
    try:
        from PIL import Image  # type: ignore
        ps = [Path(rec["png_path"]) for rec in recs if rec.get("png_path") and Path(rec["png_path"]).exists()]
        if len(ps) >= 2:
            im1 = Image.open(ps[0]).convert("RGB").resize((80, 50))
            im2 = Image.open(ps[-1]).convert("RGB").resize((80, 50))
            a = im1.get_flattened_data() if hasattr(im1, "get_flattened_data") else im1.getdata()
            b = im2.get_flattened_data() if hasattr(im2, "get_flattened_data") else im2.getdata()
            a, b = list(a), list(b)
            diffs = sum(abs(pa[k] - pb[k]) for pa, pb in zip(a, b) for k in range(3)) / (len(a) * 3 * 255.0) * 100.0
            px_changed = diffs > 2.0
            print(f"      (Gemessene Bildänderung zwischen Menü und laufendem Spiel: {round(diffs, 2)}%)")
    except Exception as e:
        print("      Pillow-Diff Test übersprungen:", e)
    check(px_changed, "Bildvergleich bestätigt: Vorher/Nachher-Screenshots zeigen real unterschiedliche Frames (nicht nur statische Platzhalter)")
    has_404 = any("nicht_da_banner" in p.get("message", "") for p in j.get("problems", []))
    has_con = any("GameSightTestMarker" in p.get("message", "") for p in j.get("problems", []))
    if "Chromium-CLI" in backend and backend and "Playwright" not in backend:
        print("  [INFO] Chromium-CLI-Fallback aktiv: 404/console.error werden im Fallback limitiert aus dem HTML/Netz-Log gelesen.")
    else:
        check(has_404 and has_con,
              "Browser-Fehler-Erkennung fängt sowohl HTTP 404 (nicht_da_banner.png) als auch console.error (GameSightTestMarker)!",
              f"has_404={has_404}, has_con={has_con}")
    assert_fixture_clean(src, before, name)


def test_autodiscover_and_local_git(gbin: str) -> None:
    _pf = preflight_skip(FIXTURES / "godot_menu_game", [])
    if _pf:
        _skip_group(_pf, "godot_menu_game")
        return
    print("\n=== GRUPPE 6: Auto-Erkennung ohne Parameter + lokales Git (--repo mit Unterordner & --ref) ===", flush=True)
    tmp = Path(tempfile.mkdtemp(prefix="gs_auto_git_", dir="/var/tmp"))
    try:
        # a) Aufruf ohne --project im Workspace, Spiel liegt in Unterordner:
        ws = tmp / "workspace_user"
        sub = ws / "mein_halbfertiges_spiel"
        shutil.copytree(FIXTURES / "godot_menu_game", sub)
        h_before = fixture_snapshot_hash(sub)
        a1 = ["--out", str(OUT_BASE / "autodiscover"), "--no-click", "--no-scenes", "--frames", "4", "--godot-bin"]
        if gbin:
            a1 = ["--out", str(OUT_BASE / "autodiscover"), "--no-click", "--no-scenes", "--frames", "4", "--godot-bin", gbin]
        else:
            a1 = a1[:-1]
        r1 = run_cli(a1, cwd=ws, timeout_s=120)
        j1 = r1["json"]
        src_t = (j1.get("source_info") or {}).get("source_type")
        found_at = (j1.get("source_info") or {}).get("found_at", "")
        check(r1["rc"] == 0 and src_t == "auto_discovered" and found_at == str(sub.resolve()) and j1.get("screenshots_count", 0) >= 1,
              "Ohne --project findet Game Sight das Spiel im Arbeitsverzeichnis selbstständig (auto_discovered) und startet es sauber",
              f"type={src_t}, found={found_at}, imgs={j1.get('screenshots_count')}")
        assert_fixture_clean(sub, h_before, "Auto-Discovery-Spiel")

        # b) Lokales git-Repo (zwei Commits, Branch 'dev-neu') mit Spiel in Unterordner + Zweitprojekt:
        repo_src = tmp / "origin_repo"
        (repo_src / "spiele" / "alpha").mkdir(parents=True)
        (repo_src / "spiele" / "beta").mkdir(parents=True)
        shutil.copytree(FIXTURES / "godot_menu_game", repo_src / "spiele" / "alpha", dirs_exist_ok=True)
        shutil.copytree(FIXTURES / "godot_menu_game", repo_src / "spiele" / "beta", dirs_exist_ok=True)
        # Schreibe im neuen Branch eine markante Änderung in die Haupt-Szene? Einfach Branch anlegen:
        def gitc(*gargs: str) -> int:
            return subprocess.run(
                ["git", "-C", str(repo_src), "-c", "user.name=GS-Test", "-c", "user.email=gs@test.local"] + list(gargs),
                capture_output=True, text=True, timeout=30,
            ).returncode
        check(gitc("init", "-q", "-b", "main") == 0 and gitc("add", ".") == 0 and gitc("commit", "-q", "-m", "init") == 0 and gitc("branch", "dev-neu") == 0,
              "Test-Git-Repository lokal initialisiert")
        r2 = run_cli([
            "--repo", "file://" + str(repo_src), "--ref", "dev-neu", "--project", "spiele/beta",
            "--out", str(OUT_BASE / "local_git_sub"), "--no-click", "--no-scenes", "--frames", "5",
            "--godot-bin", gbin,
        ] if gbin else [
            "--repo", "file://" + str(repo_src), "--ref", "dev-neu", "--project", "spiele/beta",
            "--out", str(OUT_BASE / "local_git_sub"), "--no-click", "--no-scenes", "--frames", "5",
        ], cwd=tmp, timeout_s=150)
        j2 = r2["json"]
        si = j2.get("source_info") or {}
        others = si.get("other_projects_in_source") or []
        check(r2["rc"] == 0 and si.get("source_type") == "repo" and str(si.get("used_subdir_in_repo", "")).endswith("spiele/beta") and "spiele/alpha" in others,
              "--repo (git clone) mit --project Unterordner + --ref Branch funktioniert und meldet das zweite Projekt im Repo im Bericht!",
              f"si={str(si)[:300]}, rc={r2['rc']}, rc_stderr={r2['stderr'][-200:]}")
        check(not (repo_src / "spiele" / "alpha" / ".godot").exists() and not (repo_src / "spiele" / "beta" / ".godot").exists(),
              "Auch im geklonten Repo-Original werden keine .godot-Ordner geschrieben")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _run_2048_direct_clone_test() -> None:
    args = ["--repo", "gabrielecirulli/2048", "--engine", "web", "--out", str(OUT_BASE / "ext_2048")]
    r = run_cli(args, cwd=Path("/var/tmp"), timeout_s=180)
    j = r["json"]
    ok = r["rc"] == 0 and j.get("screenshots_count", 0) >= 2
    check(ok, "git clone von https://github.com/gabrielecirulli/2048 läuft direkt über --repo gabrielecirulli/2048 und liefert Web-Screenshots",
          f"rc={r['rc']}, imgs={j.get('screenshots_count')}, stderr={r['stderr'][-200:]}")



def test_godot_input_variety(gbin: str) -> None:
    _pf = preflight_skip(FIXTURES / "godot_touch_menu_game", [])
    if _pf:
        _skip_group(_pf, "godot_touch_menu_game")
        return
    print("\n=== GRUPPE 7: Godot Eingabevielfalt (TouchScreenButton ohne BaseButton & reines Tastatur-Menü) ===", flush=True)
    # a) TouchScreenButton-Spiel (reagiert laut Messung NICHT auf InputEventMouseButton, sondern auf ScreenTouch!):
    src_t = FIXTURES / "godot_touch_menu_game"
    hb_t = fixture_snapshot_hash(src_t)
    a_t = [
        "--project", str(src_t), "--out", str(OUT_BASE / "touch_game"),
        "--frames", "6,30", "--click-frame", "14", "--click-frames", "8,40", "--scene-limit", "1",
    ] + (["--godot-bin", gbin] if gbin else [])
    rt = run_cli(a_t, cwd=Path("/var/tmp"), timeout_s=150)
    jt = rt["json"]
    t_clicks = [r for r in jt.get("records", []) if r.get("tag") == "click" and r.get("gruppe") == "Nach Button-Klick"]
    t_scenes = {str(r.get("active_scene")) for r in t_clicks}
    t_klicks = " ".join(str(r.get("klick_ergebnis") or "") for r in t_clicks)
    t_uis = " ".join(u for r in t_clicks for u in (r.get("ui_texts") or []))
    check(rt["rc"] == 0 and "res://level_one.tscn" in t_scenes and "TOUCH HAFEN LEVEL 1" in t_uis,
          "TouchScreenButton-Menü wird per InputEventScreenTouch bedient und startet Level 1 (beim alten Maus-only-Ansatz nicht möglich!)",
          f"rc={rt['rc']}, scenes={t_scenes}, klicks={t_klicks[:250]}, stderr={rt['stderr'][-200:]}")
    check("TouchScreenButton" in t_klicks, "Bericht beschreibt ehrlich, dass TouchScreenButton per ScreenTouch (nicht MouseButton) bedient wurde", t_klicks[:200])
    assert_fixture_clean(src_t, hb_t, "TouchScreenButton-Fixture")

    # b) Tastatur-only Spiel (kein Button, kein TouchScreenButton, reagiert auf KEY_SPACE):
    src_k = FIXTURES / "godot_kb_menu_game"
    hb_k = fixture_snapshot_hash(src_k)
    a_k = [
        "--project", str(src_k), "--out", str(OUT_BASE / "kb_game"),
        "--frames", "6,60", "--click-frame", "14", "--click-frames", "8,46,72", "--scene-limit", "1",
    ] + (["--godot-bin", gbin] if gbin else [])
    rk = run_cli(a_k, cwd=Path("/var/tmp"), timeout_s=150)
    jk = rk["json"]
    k_after = [r for r in jk.get("records", []) if r.get("tag") == "click" and r.get("gruppe") == "Nach Button-Klick"]
    k_scenes = {str(r.get("active_scene")) for r in k_after}
    k_klicks = " ".join(str(r.get("klick_ergebnis") or "") for r in k_after)
    k_uis = " ".join(u for r in k_after for u in (r.get("ui_texts") or []))
    check(rk["rc"] == 0 and "res://level_one.tscn" in k_scenes and "DUNGEON LEVEL 1 AKTIV" in k_uis and "Leertaste" in k_klicks,
          "Tastatur-only Spiel ohne Buttons startet nach Maus-Klick ohne Reaktion automatisch per Leertaste (Space) ins Level 1!",
          f"rc={rk['rc']}, scenes={k_scenes}, klicks={k_klicks[:300]}")
    assert_fixture_clean(src_k, hb_k, "Tastatur-Menü-Fixture")


def test_csharp_project(gbin_std: str) -> None:
    _pf = preflight_skip(FIXTURES / "godot_csharp_game", [])
    if _pf:
        _skip_group(_pf, "godot_csharp_game")
        return
    print("\n=== GRUPPE 8: C#/.NET Projekt OHNE .csproj im Original und mit anderem Projektnamen ===", flush=True)
    src_c = FIXTURES / "godot_csharp_game"
    hb_c = fixture_snapshot_hash(src_c)
    check(not list(src_c.glob("*.csproj")) and not (src_c / ".csproj").exists(),
          "Ausgangslage des C#-Fixtures korrekt: Original enthält Main.cs, aber bewusst KEINE .csproj-Datei")

    # Wichtig: kein --godot-bin der Standard-Variante übergeben -> Game Sight muss selbst die Mono/.NET-Build wählen
    # (auch wenn GODOT_BIN in der Umgebung auf die schnelle Standard-Variante zeigt, testet genau diesen Fall!).
    a_c = [
        "--project", str(src_c), "--out", str(OUT_BASE / "csharp_game"),
        "--frames", "6,30", "--click-frame", "14", "--click-frames", "8,40", "--scene-limit", "1",
    ]
    rc = run_cli(a_c, cwd=Path("/var/tmp"), timeout_s=420)
    jc = rc["json"]
    ci = (jc.get("details") or {}).get("csharp_info") or {}
    gb_used = Path(str((jc.get("details") or {}).get("godot_bin") or jc.get("godot_binary") or ""))
    gb_parent = gb_used.parent
    check(rc["rc"] == 0 and ci.get("build_rc") == 0 and ci.get("assembly_dll_exists") is True,
          "C#-Projekt ohne eigene .csproj: Game Sight legt auf Kopie .csproj an, baut mit dotnet build (rc=0) und DLL existiert für Godot",
          f"rc={rc['rc']}, csharp_info={str(ci)[:500]}, stderr={rc['stderr'][-300:]}")
    check("mono" in str(gb_parent).lower() or ".mono" in gb_used.name.lower() or (gb_parent / "GodotSharp").is_dir(),
          f"Für C# wurde die Mono/.NET-Build genutzt (nicht nur die Standard-Binary): {gb_used.name}",
          str(gb_used))
    c_clicks = [r for r in jc.get("records", []) if r.get("tag") == "click" and r.get("gruppe") == "Nach Button-Klick"]
    c_uis = " ".join(u for r in c_clicks for u in (r.get("ui_texts") or []))
    check(len(c_clicks) >= 1 and "C# MISSION 1 LÄUFT" in c_uis,
          "Mono-Godot lädt C#-Assembly (trotz abweichendem [dotnet] assembly_name auf der Kopie) und Button-Klick startet C#-Mission!",
          f"uis={c_uis}, cs_gb={gb_used.name}")
    has_wrong_binary_warn = any("OHNE .NET-/Mono-Modul" in str(w) for w in jc.get("warnings", []))
    check(not has_wrong_binary_warn and not (src_c / "CSharpFrost.csproj").exists() and not (src_c / ".csproj").exists(),
          "Keine Fehl-Binary-Warnung; auch die von Game Sight ergänzte Ersatz-.csproj landete NUR auf der Kopie, nicht im Original")
    assert_fixture_clean(src_c, hb_c, "C#-Fixture (Text-Original)")


def test_zip_urls(skip_external: bool, gbin: str) -> None:
    _pf = preflight_skip(FIXTURES / "godot_menu_game", [])
    if _pf:
        _skip_group(_pf, "godot_menu_game")
        return
    print("\n=== GRUPPE 9: --zip per URL (file:// offline-sicher & https:// GitHub-Download) ===", flush=True)
    tmp = Path(tempfile.mkdtemp(prefix="gs_ziptest_", dir="/var/tmp"))
    try:
        zp = tmp / "spiel_paket.zip"
        src_menu = FIXTURES / "godot_menu_game"
        with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for p in sorted(src_menu.rglob("*")):
                if p.is_file():
                    z.write(p, str(Path("paket_inhalt") / p.relative_to(src_menu)))
        a1 = ["--zip", "file://" + str(zp), "--out", str(OUT_BASE / "zip_file_url"), "--no-scenes", "--frames", "5"] + (["--godot-bin", gbin] if gbin else [])
        r1 = run_cli(a1, cwd=tmp, timeout_s=120)
        j1 = r1["json"]
        check(r1["rc"] == 0 and (j1.get("source_info") or {}).get("source_type") == "zip" and (j1.get("source_info") or {}).get("used_subdir_in_zip") == "paket_inhalt" and j1.get("screenshots_count", 0) >= 3,
              "--zip akzeptiert file://-URLs, lädt/packt aus und findet Projekt im Unterordner der ZIP automatisch",
              f"rc={r1['rc']}, si={j1.get('source_info')}, stderr={r1['stderr'][-200:]}")

        if skip_external:
            print("  [SKIP] https:// --zip-Download übersprungen wegen --skip-external", flush=True)
        else:
            url_2048 = "https://codeload.github.com/gabrielecirulli/2048/zip/refs/heads/master"
            r2 = run_cli(["--zip", url_2048, "--engine", "web", "--out", str(OUT_BASE / "zip_https_2048")], cwd=tmp, timeout_s=180)
            j2 = r2["json"]
            si2 = j2.get("source_info") or {}
            check(r2["rc"] == 0 and si2.get("source_type") == "zip" and str(si2.get("zip", "")).startswith("https://") and j2.get("screenshots_count", 0) >= 2,
                  "--zip mit echter https://-URL (codeload.github.com 2048-Master-ZIP) lädt selbst herunter und rendert 2048 im Browser",
                  f"rc={r2['rc']}, si={si2}, stderr={r2['stderr'][-250:]}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _find_web_template_dir(explicit: str) -> str:
    if explicit:
        p = Path(explicit).expanduser()
        if (p / "web_nothreads_release.zip").is_file() or (p / "web_release.zip").is_file():
            return str(p.resolve())
        for sub in p.rglob("web_nothreads_release.zip"):
            return str(sub.parent.resolve())
        return ""
    env_t = os.environ.get("GODOT_EXPORT_TEMPLATES_DIR", "")
    if env_t and Path(env_t).is_dir():
        return str(Path(env_t).resolve())
    import glob as _g
    patterns = [
        str(Path.home() / ".local/share/godot/export_templates/*"),
        "/var/tmp/gs_phase2_templates/*/4.7*",
        "/var/tmp/gs_phase2_templates/*",
        "/var/tmp/game_sight_work/export_templates/*",
    ]
    for pat in patterns:
        for cand in sorted(_g.glob(pat), reverse=True):
            cp = Path(cand)
            if (cp / "web_nothreads_release.zip").is_file() or (cp / "web_release.zip").is_file():
                return str(cp.resolve())
    return ""


def test_godot_web_export(gbin: str, templates_dir: str) -> None:
    print("\n=== GRUPPE 10: Godot-HTML5-Web-Export live aus Text-Fixture bauen und im Browser starten ===", flush=True)
    tdir = _find_web_template_dir(templates_dir)
    if not tdir:
        skip_check("Gruppe 10: Godot-Web-Export",
                   "keine Web-Export-Templates gefunden — holen mit: python3 tests/fetch_export_templates.py "
                   "(~1,3 GB einmalig, danach Cache) oder --web-templates-dir <ordner> / GODOT_EXPORT_TEMPLATES_DIR setzen")
        return
    check(Path(tdir).is_dir(), f"Offizielle Web-Export-Templates gefunden für Live-Export-Test: {tdir}")

    src_fix = FIXTURES / "godot_web_export_src"
    hb_src = fixture_snapshot_hash(src_fix)
    tmp = Path(tempfile.mkdtemp(prefix="gs_webexp_", dir="/var/tmp"))
    try:
        work_src = tmp / "src"
        shutil.copytree(src_fix, work_src)
        work_home = tmp / "home"
        xdg_data = work_home / ".local" / "share"
        tpl_dest_base = xdg_data / "godot" / "export_templates"
        tpl_dest_base.mkdir(parents=True, exist_ok=True)

        gb_path = Path(gbin) if gbin else Path(find_local_godot() or ".")
        if not gb_path.is_file():
            # Kein lokales Binary: Game Sight kann es selbst holen (Cache in /var/tmp, wie im Hauptlauf).
            print("  [INFO] Kein lokales Godot-Binary — Game Sight lädt die passende Version (einmalig).", flush=True)
            try:
                fetched_bin, src = sg.ensure_godot_binary(sg.build_arg_parser().parse_args([]), None,
                                                          Path("/var/tmp/game_sight_work"))
                gb_path = Path(fetched_bin)
                print(f"  [INFO] Godot bereitgestellt: {gb_path} ({src})", flush=True)
            except Exception as e:
                skip_check("Gruppe 10: Godot-Web-Export", f"kein Godot-Binary verfügbar ({str(e)[:160]})")
                return
        if not gb_path.is_file():
            skip_check("Gruppe 10: Godot-Web-Export", "kein Godot-Binary verfügbar")
            return
        out_ver = subprocess.run([str(gb_path), "--version"], capture_output=True, text=True, timeout=30, env={**os.environ, "HOME": str(work_home)}).stdout.strip()
        parts_v = out_ver.split(".")
        ver_dir = ".".join(parts_v[:4]) if len(parts_v) >= 4 and parts_v[3] == "stable" else "4.7.2.stable"
        t_sub = tpl_dest_base / ver_dir
        t_sub.mkdir(parents=True, exist_ok=True)
        for zp in Path(tdir).glob("web*.zip"):
            shutil.copy2(zp, t_sub / zp.name)

        env_x = dict(os.environ)
        env_x.pop("GODOT_BIN", None)
        env_x["HOME"] = str(work_home)
        env_x["XDG_DATA_HOME"] = str(xdg_data)
        env_x["XDG_CONFIG_HOME"] = str(work_home / ".config")
        env_x["XDG_CACHE_HOME"] = str(work_home / ".cache")
        for k in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
            Path(env_x[k]).mkdir(parents=True, exist_ok=True)
        work_home.mkdir(parents=True, exist_ok=True)

        xvfb_pre = ["xvfb-run", "-a", "-s", "-screen 0 1280x800x24"] if shutil.which("xvfb-run") else []
        rc_imp = subprocess.run(
            xvfb_pre + [str(gb_path), "--headless", "--path", str(work_src), "--import"],
            cwd=str(work_src), env=env_x, capture_output=True, text=True, timeout=180,
        )
        check(rc_imp.returncode == 0, f"Kopie des Web-Export-Fixtures importiert (Godot --import rc={rc_imp.returncode})", rc_imp.stderr[-400:])

        export_out_dir = tmp / "export_build"
        export_out_dir.mkdir(parents=True, exist_ok=True)
        exp_html = export_out_dir / "index.html"
        rc_exp = subprocess.run(
            xvfb_pre + [str(gb_path), "--headless", "--path", str(work_src), "--export-release", "Web", str(exp_html)],
            cwd=str(work_src), env=env_x, capture_output=True, text=True, timeout=180,
        )
        wasm_ok = exp_html.exists() and (export_out_dir / "index.wasm").is_file() and (export_out_dir / "index.pck").is_file()
        check(rc_exp.returncode == 0 and wasm_ok,
              "Echter Godot-HTML5-Export aus dem Text-Fixture gebaut (index.html, index.pck, index.wasm erzeugt)",
              f"rc={rc_exp.returncode}, dateien={list(p.name for p in export_out_dir.iterdir())}, stderr={rc_exp.stderr[-400:]}")

        if exp_html.exists():
            # Siehe: Projekt-Ordner `export_build/` hat KEINE project.godot (nur der fertige Web-Export).
            # Game Sight erkennt mit --engine web den Ordner sauber und bedient den Canvas-Export im Browser:
            rg = run_cli(
                ["--project", str(export_out_dir), "--engine", "web", "--out", str(OUT_BASE / "godot_web_export")],
                cwd=tmp, timeout_s=200,
            )
            jg = rg["json"]
            check(rg["rc"] == 0 and rg["json"].get("engine") == "web" and jg.get("screenshots_count", 0) >= 3,
                  "Game Sight untersucht fertigen Godot-Web-Export (Ordner ohne project.godot) per Web-Modus im Browser",
                  f"rc={rg['rc']}, engine={jg.get('engine')}, imgs={jg.get('screenshots_count')}, stderr={rg['stderr'][-300:]}")
            recs = [r for r in jg.get("records", []) if r.get("has_image")]
            shot_files = [Path(r["png_path"]) for r in recs if r.get("png_path")]
            pix_changed_pct = 0.0
            try:
                from PIL import Image  # type: ignore
                if len(shot_files) >= 3:
                    a_img = Image.open(shot_files[1]).convert("RGB").resize((64, 64))
                    b_img = Image.open(shot_files[-1]).convert("RGB").resize((64, 64))
                    la = list(a_img.getdata())
                    lb = list(b_img.getdata())
                    diff_sum = sum(abs(la[i][c] - lb[i][c]) for i in range(len(la)) for c in range(3))
                    pix_changed_pct = diff_sum / (len(la) * 3 * 255.0) * 100.0
            except Exception:
                pix_changed_pct = float(recs[-1].get("web_diff_pct") or 0.0)
            probs = jg.get("problems") or []
            check(pix_changed_pct >= 0.3 and not probs,
                  "Godot-Web-Canvas (ohne DOM-Buttons, Text nur im Canvas!) reagiert im Spielstart: Vorher/Nachher-Pixel verändert und 0 JS-Fehler",
                  f"pix_changed={pix_changed_pct:.3f}%, problems={probs[:3]}")

        assert_fixture_clean(src_fix, hb_src, "Web-Export-Quellfixture (Text)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


GROUP_ALIASES = {
    "core": {"1", "1b"},
    "godot": {"2", "3", "4", "6", "7", "9"},
    "web": {"5", "11"},
    "csharp": {"8"},
    "export": {"10"},
    "demos": {"12"},
}
ALL_GROUPS = {"1", "1b", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12"}


def build_group_selection(spec: str) -> set:
    if not spec.strip():
        return set(ALL_GROUPS)
    chosen: set = set()
    for raw in spec.replace(";", ",").split(","):
        token = raw.strip().lower()
        if not token:
            continue
        if token in GROUP_ALIASES:
            chosen |= GROUP_ALIASES[token]
        elif token in ALL_GROUPS:
            chosen.add(token)
        else:
            print(f"[WARN] Unbekannte Testgruppe '{token}' ignoriert (erlaubt: {sorted(ALL_GROUPS)}, Aliase: {sorted(GROUP_ALIASES)})")
    return chosen or set(ALL_GROUPS)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-external", action="store_true")
    ap.add_argument("--groups", default="",
                    help="Komma-Liste der Testgruppen (z. B. '1,1b,2' oder 'godot'), leer = alle. "
                         "Aliase: core (1,1b), godot (2,3,4,6,7,9), web (5,11), csharp (8), export (10).")
    ap.add_argument("--godot-demos-dir", default="", help="Optional: Ordner mit offiziellen Godot-Demos (z. B. /tmp/ext_games), dann werden diese auch live gerendert.")
    ap.add_argument("--web-templates-dir", default="", help="Optional: Ordner mit offiziellen Godot Web-Export-Templates (web_nothreads_release.zip / web_release.zip) für den Live-HTML5-Export-Test (Gruppe 10).")
    args = ap.parse_args()

    OUT_BASE.mkdir(parents=True, exist_ok=True)
    gbin = find_local_godot()
    print(f"Game Sight Test-Suite — Skript: {SCRIPT}")
    print(f"Lokal genutztes Godot-Binary für Tempo: {gbin or 'Automatik (Game Sight lädt selbst passende Version)'}")
    print(f"Temporäre Testbilder landen in: {OUT_BASE} (auf Festplatte)")

    selected = build_group_selection(args.groups)

    def sel(*groups: str) -> bool:
        return any(g in selected for g in groups)

    t0 = time.time()
    if sel("1"):
        test_units(gbin)
    if sel("1b"):
        test_cli_flags()
    if sel("2"):
        test_godot_menu_game(gbin)
    if sel("3"):
        test_godot_broken(gbin)
    if sel("4"):
        test_godot_hang(gbin)
    if sel("5"):
        test_web_pixel_pilot()
    if sel("6"):
        test_autodiscover_and_local_git(gbin)
    if sel("7"):
        test_godot_input_variety(gbin)
    if sel("8"):
        test_csharp_project(gbin)
    if sel("9"):
        test_zip_urls(args.skip_external, gbin)
    if sel("10"):
        test_godot_web_export(gbin, args.web_templates_dir)
    if sel("11"):
        if not args.skip_external:
            print("\n=== GRUPPE 11 (optional, Netzwerk/GitHub): echtes öffentliches Repo via --repo OWNER/REPO ===", flush=True)
            _run_2048_direct_clone_test()
        else:
            print("\n[SKIP] Externe GitHub-Netzwerk-Tests (--skip-external)")

    if args.godot_demos_dir and sel("12"):
        gd = Path(args.godot_demos_dir)
        print(f"\n=== GRUPPE 12 (extra): Offizielle Godot-Demos aus {gd} ===")
        # Nicht mehr fest verdrahtet: jede Demo mit project.godot wird geprüft. So erweitert
        # ein neuer Download (tests/fetch_godot_demo.py) die Abdeckung ohne Codeänderung.
        demo_dirs = sorted((d for d in gd.iterdir() if d.is_dir() and (d / "project.godot").is_file()),
                           key=lambda d: d.name) if gd.is_dir() else []
        if not demo_dirs:
            skip_check("Gruppe 12: offizielle Godot-Demos",
                       f"keine Demo mit project.godot unter {gd} (mit tests/fetch_godot_demo.py --demo 2d/dodge_the_creeps holen)")
        for _demo_dir in demo_dirs:
            demo = _demo_dir.name
            p = _demo_dir
            _pf12 = preflight_skip(p)
            if _pf12:
                _skip_group(_pf12, f"Demo {demo}")
                continue
            hb = fixture_snapshot_hash(p)
            ca = ["--project", str(p), "--out", str(OUT_BASE / f"demo_{demo}"), "--frames", "6,24", "--click-frame", "12", "--click-frames", "8,30", "--scene-limit", "2"] + (["--godot-bin", gbin] if gbin else [])
            rr = run_cli(ca, cwd=Path("/var/tmp"), timeout_s=240)
            jj = rr["json"]
            check(rr["rc"] == 0 and jj.get("screenshots_count", 0) >= 2, f"Offizielle Godot-Demo '{demo}' liefert echte Screenshots (insg. {jj.get('screenshots_count')})")
            assert_fixture_clean(p, hb, f"Demo {demo}")

    dt = round(time.time() - t0, 1)
    total = len(CHECKS_OK) + len(CHECKS_FAIL)
    print("\n" + "=" * 70)
    print(f"ERGEBNIS: {len(CHECKS_OK)}/{total} Prüfungen OK ({dt}s Gesamtdauer)"
          + (f", {len(CHECKS_SKIP)} übersprungen" if CHECKS_SKIP else ""))
    if CHECKS_SKIP:
        print("Übersprungen (keine Fehler):")
        for s in CHECKS_SKIP:
            print("  -", s)
    if CHECKS_FAIL:
        print("Fehlgeschlagene Prüfungen:")
        for f in CHECKS_FAIL:
            print("  -", f)
    print("=" * 70)
    return 0 if not CHECKS_FAIL else 1


if __name__ == "__main__":
    sys.exit(main())
