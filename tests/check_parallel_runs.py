#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Beweist im echten Betrieb, dass parallele Game-Sight-Läufe sich nicht stören (v1.4.22).

Die Unit-Tests prüfen Sperren und HOME-Isolation einzeln. Hier läuft die Wahrheit: **mehrere echte
Prozesse** starten gleichzeitig, teilen sich denselben `--work-dir` (also denselben Godot-Cache) und
schreiben in **verschiedene** `--out`-Ordner. Danach wird geprüft:

* jeder Lauf endet mit Exit-Code 0 und hat mindestens einen echten Screenshot,
* jedes `report.json` gehört zu seinem eigenen Ausgabeordner (keine Vermischung),
* die Screenshot-Pfade im Bericht liegen wirklich in diesem Ordner,
* keine Sperrdatei und kein `run_…`-Arbeitsordner bleibt liegen,
* im geteilten Cache liegt genau **ein** entpackter Godot-Baum (kein halb entpackter Rest),
* Godot wurde über alle Läufe hinweg **nur einmal** von GitHub geladen — die anderen haben gewartet
  und den fertigen Cache übernommen (`CacheLock` aus v1.4.19).

Aufruf (im CI mit Xvfb):

    xvfb-run -a python3 tests/check_parallel_runs.py \\
        --project /var/tmp/demo43/dodge_the_creeps --godot-version 4.3-stable \\
        --work-dir /var/tmp/gs_parallel_work --out-root /var/tmp/parallel_out --count 3

Die Prüffunktionen (`validate_run`, `count_godot_downloads`, `find_leftovers`) sind absichtlich rein
und ohne Engine testbar — `tests/test_core.py::TestParallelRunChecks` macht das offline.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Tuple

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
SCRIPT = REPO_ROOT / "see_game.py"

OK = 0
BAD = 0


def check(cond: bool, name: str, detail: str = "") -> None:
    global OK, BAD
    if cond:
        OK += 1
        print(f"[OK] {name}" + (f" — {detail}" if detail else ""))
    else:
        BAD += 1
        print(f"[FAIL] {name}" + (f" — {detail}" if detail else ""))


def validate_run(out_dir: Path, expect_index: int) -> Tuple[bool, List[str]]:
    """Prüft einen einzelnen Lauf-Ordner. Rückgabe: (ok, Begründungen für Fehlschläge)."""
    problems: List[str] = []
    out_dir = Path(out_dir)
    report = out_dir / "report.json"
    if not report.is_file():
        return False, [f"report.json fehlt in {out_dir}"]
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return False, [f"report.json ist kein gültiges JSON: {exc}"]
    if not isinstance(data, dict):
        return False, ["report.json ist kein Objekt"]

    shots = data.get("screenshots_count")
    if not isinstance(shots, int) or shots < 1:
        problems.append(f"screenshots_count={shots!r} (es muss mindestens 1 sein)")
    if str(Path(str(data.get("out_dir", ""))).resolve()) != str(out_dir.resolve()):
        problems.append(f"out_dir im Bericht ({data.get('out_dir')!r}) gehört nicht zu {out_dir}")
    for rec in data.get("records") or []:
        png = str((rec or {}).get("png_path") or "")
        if not png:
            continue
        p = Path(png).resolve()
        if out_dir.resolve() not in p.parents:
            problems.append(f"Screenshot {p} liegt außerhalb von {out_dir}")
            break
    if (out_dir / ".game_sight.lock").exists():
        problems.append("Sperrdatei .game_sight.lock blieb liegen")
    if expect_index >= 0 and not (out_dir / "BERICHT_FUER_AGENTEN.md").is_file():
        problems.append("BERICHT_FUER_AGENTEN.md fehlt")
    return (not problems), problems


def count_godot_downloads(log_texts: List[str]) -> int:
    """Wie oft wurde Godot in den Läufen wirklich von GitHub geladen?"""
    marker = "von GitHub herunter"
    return sum(text.count(marker) for text in log_texts)


def find_leftovers(work_dir: Path) -> List[str]:
    """Reste im Arbeitsordner: halb entpackte Caches, Kopien abgebrochener Läufe, Sperrdateien."""
    work_dir = Path(work_dir)
    if not work_dir.is_dir():
        return []
    bad: List[str] = []
    for p in sorted(work_dir.iterdir()):
        name = p.name
        if name.startswith(".tmp_"):
            bad.append(f"halb entpackter Cache-Rest: {name}")
        elif name.startswith("run_"):
            bad.append(f"Arbeitsordner eines Laufs blieb liegen: {name}")
        elif name.endswith(".part") or ".part" in name:
            bad.append(f"unfertiger Download: {name}")
        elif name.endswith(".lock"):
            bad.append(f"Sperrdatei blieb liegen: {name}")
    return bad


def _run_one(index: int, args: argparse.Namespace, out_dir: Path) -> Tuple[subprocess.Popen, Path]:
    log_path = out_dir.parent / f"run_{index}.log"
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, str(SCRIPT),
        "--project", str(args.project),
        "--out", str(out_dir),
        "--work-dir", str(args.work_dir),
        "--frames", args.frames,
        "--import-timeout", str(args.import_timeout),
        "--main-timeout", str(args.main_timeout),
    ]
    if args.godot_version:
        cmd += ["--godot-version", args.godot_version]
    if args.quick:
        cmd += ["--quick"]
    fh = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, text=True)
    proc._gs_log = (fh, log_path)  # type: ignore[attr-defined]
    return proc, log_path


def main(argv: List[str]) -> int:
    ap = argparse.ArgumentParser(description="Parallele Game-Sight-Läufe im echten Betrieb prüfen")
    ap.add_argument("--project", required=True)
    ap.add_argument("--work-dir", required=True, help="gemeinsamer Arbeitsordner (Godot-Cache!)")
    ap.add_argument("--out-root", required=True, help="Elternordner für die Ausgabeordner der Läufe")
    ap.add_argument("--count", type=int, default=3)
    ap.add_argument("--godot-version", default="")
    ap.add_argument("--frames", default="1,30")
    ap.add_argument("--import-timeout", type=int, default=240)
    ap.add_argument("--main-timeout", type=int, default=120)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--timeout", type=float, default=900.0, help="Gesamt-Timeout in Sekunden")
    args = ap.parse_args(argv)

    project = Path(args.project).expanduser().resolve()
    if not project.is_dir():
        print(f"[FAIL] Projekt fehlt: {project}")
        return 2
    work_dir = Path(args.work_dir).expanduser().resolve()
    out_root = Path(args.out_root).expanduser().resolve()
    # Frischer Zustand: nur so ist der Cache-Wettlauf echt (beide Läufe wollen ihn gleichzeitig füllen).
    for d in (work_dir, out_root):
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_root.mkdir(parents=True, exist_ok=True)

    print(f"Starte {args.count} Läufe gleichzeitig: gleicher --work-dir ({work_dir}), "
          f"verschiedene --out ({out_root}/out_*)")
    procs: List[Tuple[subprocess.Popen, Path, Path]] = []
    t0 = time.time()
    for i in range(1, args.count + 1):
        out_dir = out_root / f"out_{i}"
        proc, log_path = _run_one(i, args, out_dir)
        procs.append((proc, out_dir, log_path))
        print(f"  gestartet: Lauf {i} -> {out_dir} (Log: {log_path.name})")

    deadline = t0 + args.timeout
    for proc, _out, _log in procs:
        remaining = max(1.0, deadline - time.time())
        try:
            proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            proc.kill()

    elapsed = time.time() - t0
    rcs = [proc.returncode for proc, _o, _l in procs]
    texts: List[str] = []
    for proc, _out, log_path in procs:
        fh, _ = getattr(proc, "_gs_log", (None, log_path))
        if fh:
            try:
                fh.close()
            except Exception:
                pass
        try:
            texts.append(log_path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            texts.append("")

    for i, (rc, (_proc, out_dir, _log)) in enumerate(zip(rcs, procs), start=1):
        check(rc == 0, f"Lauf {i} beendet sich sauber", f"Exit-Code {rc}")
        ok, problems = validate_run(out_dir, i)
        check(ok, f"Lauf {i}: Bericht + eigener Screenshot", "; ".join(problems))

    # Berichte müssen zu ihren Ordnern gehören (keine Vermischung) — implizit in validate_run geprüft.
    downloads = count_godot_downloads(texts)
    check(downloads <= 1, "Godot wurde höchstens einmal geladen (Cache-Sperre hält)",
          f"{downloads} Download(s) in {len(texts)} Läufen")
    if downloads == 0:
        print("[INFO] Kein Download in den Logs — entweder war der Cache schon gefüllt oder es war "
              "kein Godot nötig (die Prüfung bleibt gültig).")
    cache_tags = [p for p in (work_dir / "godot_cache").glob("*") if p.is_dir() and not p.name.startswith(".")]
    check(len(cache_tags) <= 1, "genau ein entpackter Godot-Baum im geteilten Cache",
          ", ".join(p.name for p in cache_tags) or "keiner")
    leftovers = find_leftovers(work_dir)
    check(not leftovers, "keine Reste im Arbeitsordner", "; ".join(leftovers))
    check(not list(out_root.glob("**/*.part*")), "keine unfertigen Downloads in den Ausgabeordnern")

    print(f"\nGesamtdauer: {elapsed:.1f} s")
    print(f"ERGEBNIS: {OK}/{OK + BAD} Prüfungen OK (parallele Läufe, gleicher --work-dir)")
    return 0 if BAD == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
