#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Disk-voll-Test für Game Sight (Rest-Risiko „volle Festplatte" aus TESTBERICHT_QA.md).

Legt ein kleines tmpfs (RAM-Dateisystem, ~24 MB) an, füllt es und prüft das Verhalten:

1. `atomic_write_text` schlägt sauber fehl (OSError), die vorhandene Datei bleibt **heil**,
   und es bleibt keine `.part`-Datei zurück.
2. `copy_project_to` bricht mit OSError ab, das Quellprojekt bleibt unverändert.
3. `--check --work-dir <voll>` meldet den echten Ordner und die freie Größe.
4. Ein echter CLI-Lauf bricht mit **rc=2** und einer deutschen Fehlermeldung ab — kein Traceback,
   kein hängender Prozess, Notfallbericht wird geschrieben.
5. Ein ZIP, das mehr Platz bräuchte, wird **vor** dem Entpacken abgelehnt (Reserve-Prüfung) —
   das Dateisystem bleibt benutzbar, kein halb entpackter Ordner, keine `.part`-Reste.

Braucht root (tmpfs mounten). Ohne root wird der Test mit `[SKIP]` und Hinweis beendet (Exit 0),
damit die Suite auf beliebigen Rechnern läuft.

    sudo python3 tests/test_disk_full.py       # vollständig
    python3 tests/test_disk_full.py            # -> [SKIP] (kein root)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
SCRIPT = REPO_ROOT / "see_game.py"
if not SCRIPT.is_file():
    SCRIPT = TESTS_DIR / "see_game.py"
sys.path.insert(0, str(SCRIPT.parent))

OK = 0
BAD = 0


def check(cond: bool, name: str, detail: str = "") -> None:
    global OK, BAD
    if cond:
        OK += 1
        print(f"[OK] {name}")
    else:
        BAD += 1
        print(f"[FAIL] {name}" + (f" — {detail}" if detail else ""))


def skip(reason: str) -> int:
    print(f"[SKIP] Disk-voll-Test: {reason}")
    print("[SKIP] Nachholen mit: sudo -E python3 tests/test_disk_full.py")
    print(f"ERGEBNIS: 0/{0 + 1} Prüfungen OK (übersprungen)")
    return 0


def main() -> int:
    if os.name != "posix":
        return skip("tmpfs gibt es nur unter Linux/macOS")
    if os.geteuid() != 0:
        return skip("tmpfs mounten braucht root")
    if not shutil.which("mount"):
        return skip("kein 'mount' im PATH")

    import see_game as sg  # noqa: E402  (erst nach dem Import-Pfad-Aufbau)

    base = Path(tempfile.mkdtemp(prefix="gs_diskfull_", dir="/var/tmp" if Path("/var/tmp").is_dir() else None))
    mnt = base / "klein"
    mnt.mkdir()
    mounted = False
    try:
        r = subprocess.run(["mount", "-t", "tmpfs", "-o", "size=24M", "tmpfs", str(mnt)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            return skip(f"mount fehlgeschlagen: {(r.stderr or r.stdout).strip()[:200]}")
        mounted = True

        total_mb = shutil.disk_usage(mnt).total / (1024 ** 2)
        print(f"tmpfs bereit: {mnt} ({total_mb:.0f} MB)")

        # ---------- 1) atomic_write_text auf vollem Dateisystem ----------
        target = mnt / "bericht.md"
        target.write_text("alter, guter Inhalt", encoding="utf-8")
        free_mb = shutil.disk_usage(mnt).free / (1024 ** 2)
        payload_mb = int(free_mb * 2) + 8  # deutlich mehr als frei -> garantiert ENOSPC
        print(f"atomic_write_text: {payload_mb} MB in {free_mb:.0f} MB freien Platz")
        raised = ""
        try:
            sg.atomic_write_text(target, "x" * (payload_mb * 1024 * 1024))
        except OSError as e:
            raised = f"{type(e).__name__}: {e}"
        except Exception as e:  # noqa: BLE001 - alles andere ist ein Befund
            raised = f"UNERWARTET {type(e).__name__}: {e}"
        check(bool(raised) and "UNERWARTET" not in raised,
              "atomic_write_text meldet ENOSPC als OSError (kein Absturz)",
              raised or "keine Exception")
        check(target.read_text(encoding="utf-8") == "alter, guter Inhalt",
              "vorhandene Datei bleibt bei vollem Dateisystem unverändert (kein Null-Byte-Bericht)")
        leftovers = [p.name for p in mnt.iterdir() if ".part" in p.name]
        check(not leftovers, "keine .part-Reste nach fehlgeschlagenem Schreiben", str(leftovers))

        # ---------- 2) copy_project_to auf vollem Dateisystem ----------
        src = base / "quelle"
        (src / "gross").mkdir(parents=True)
        (src / "project.godot").write_text('[application]\nconfig/name="Voll"\n', encoding="utf-8")
        with open(src / "gross" / "daten.bin", "wb") as f:
            f.write(b"0" * (40 * 1024 * 1024))  # 40 MB -> passt nicht in 24 MB tmpfs
        cop_raised = ""
        try:
            sg.copy_project_to(src, mnt / "kopie")
        except OSError as e:
            cop_raised = f"{type(e).__name__}: {e}"
        except Exception as e:  # noqa: BLE001
            cop_raised = f"{type(e).__name__}: {e}"
        check(bool(cop_raised), "copy_project_to bricht bei vollem Ziel ab (statt still halb zu kopieren)",
              cop_raised or "keine Exception")
        check((src / "project.godot").is_file() and (src / "gross" / "daten.bin").stat().st_size == 40 * 1024 * 1024,
              "Quellprojekt bleibt bei Platzmangel unangetastet")

        # Platz für die CLI-Läufe schaffen (tmpfs komplett leeren)
        for p in list(mnt.iterdir()):
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            else:
                p.unlink()
        free_mb = shutil.disk_usage(mnt).free / (1024 ** 2)
        print(f"wieder frei: {free_mb:.0f} MB")

        # ---------- 2b) ZIP-Entpacken bei knappem Platz: vorher ablehnen ----------
        import zipfile
        zip_path = base / "gross.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("project.godot", '[application]\nconfig/name="Zip"\n')
            zf.writestr("daten.bin", b"\0" * (8 * 1024 * 1024))  # 8 MB entpackt, tmpfs hat 24 MB
        free_before = shutil.disk_usage(mnt).free
        zip_dest = mnt / "entpackt"
        zip_raised = ""
        try:
            sg.safe_extract_zip(zip_path, zip_dest)
        except ValueError as e:
            zip_raised = str(e)
        except Exception as e:  # noqa: BLE001
            zip_raised = f"UNERWARTET {type(e).__name__}: {e}"
        check(bool(zip_raised) and "UNERWARTET" not in zip_raised,
              "ZIP-Entpacken wird bei zu wenig Platz sauber abgelehnt (ValueError)", zip_raised[:300])
        check("Reserve" in zip_raised or "verfügbar" in zip_raised,
              "Ablehnung nennt Platz/Reserve im Klartext", zip_raised[:300])
        check(not zip_dest.exists(), "kein halb entpackter Ordner nach der Ablehnung",
              str(sorted(p.name for p in mnt.iterdir())))
        check(shutil.disk_usage(mnt).free >= free_before - 1024 * 1024,
              "Dateisystem bleibt benutzbar (kein Platz verbraucht)",
              f"frei vorher {free_before / 1024 ** 2:.1f} MB, nachher {shutil.disk_usage(mnt).free / 1024 ** 2:.1f} MB")
        check(not [p.name for p in mnt.iterdir() if ".part" in p.name],
              "keine .part-Reste nach abgelehntem Entpacken")
        for p in list(mnt.iterdir()):
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            else:
                p.unlink()

        # ---------- 3) --check respektiert --work-dir ----------
        r = subprocess.run([sys.executable, str(SCRIPT), "--check", "--work-dir", str(mnt)],
                           capture_output=True, text=True, timeout=300)
        out = r.stdout + r.stderr
        check("Festplatte (work-dir)" in out and str(mnt) in out,
              "--check prueft den per --work-dir angegebenen Ordner", out[-400:])
        check(r.returncode == 0, "--check endet auch bei kleinem Dateisystem mit rc=0", f"rc={r.returncode}")

        # ---------- 4) echter Lauf bricht sauber ab ----------
        out_dir = base / "out"
        r = subprocess.run([sys.executable, str(SCRIPT), "--project", str(src), "--work-dir", str(mnt),
                            "--out", str(out_dir), "--engine", "godot", "--main-timeout", "20"],
                           capture_output=True, text=True, timeout=600)
        text = r.stdout + r.stderr
        check(r.returncode == 2, "Lauf auf vollem Dateisystem endet mit rc=2 (kontrollierter Abbruch)",
              f"rc={r.returncode}: {text[-300:]}")
        check("FEHLER" in text, "Fehlermeldung ist deutsch und benannt (kein stiller Abbruch)", text[-300:])
        check("Traceback (most recent call last)" not in text,
              "kein roher Python-Traceback für den Nutzer/Agenten", text[-300:])
        check((out_dir / "BERICHT_FUER_AGENTEN.md").is_file(),
              "Notfallbericht wird trotz Platzmangel geschrieben", str(sorted(p.name for p in out_dir.iterdir())) if out_dir.is_dir() else "kein out")
        return 0 if BAD == 0 else 1
    finally:
        if mounted:
            subprocess.run(["umount", str(mnt)], capture_output=True, text=True)
        shutil.rmtree(base, ignore_errors=True)
        print(f"ERGEBNIS: {OK}/{OK + BAD} Prüfungen OK (Disk-voll-Test)")


if __name__ == "__main__":
    rc = main()
    sys.exit(rc)
