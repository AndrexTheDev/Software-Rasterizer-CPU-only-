#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Game Sight (see_game.py) — fertige Sichtungs-Anwendung für KI-Agenten in Arena.ai Agent Mode (und ähnlichen Sandboxes).

Damit kann dein KI-Agent sehen, was in einem halbfertigen Spiel schon gebaut wurde — ohne echte GPU, ohne sudo
und ohne dein Originalprojekt im Workspace zu verändern.

Unterstützt zwei Arten von Spielen:
  1) Godot 4.x Spiele (project.godot):
     - Lädt die zum Projekt passende Godot-Version automatisch (oder nimmt eine vorhandene; Cache auf Disk).
     - Arbeitet ausschließlich auf einer isolierten KOPIE des Projekts (ohne .git/.godot).
     - Importiert Ressourcen: `godot --headless --path <kopie> --import` (baut `.godot/imported` neu auf, falls im Repo
       nur Quellbilder/Modelle und `.import`-Dateien liegen — häufigste Ursache für unsichtbare Texturen!).
     - Rendert echte Viewports über OpenGL3 (`gl_compatibility`) auf Mesa llvmpipe in Xvfb (`xvfb-run`), NICHT über
       `--headless` (weil `--headless` in Godot 4.7 Dummy-Viewports ohne Texturen hat — live bewiesen).
     - Ein temporärer Autoload (nur in der Kopie) macht Screenshots des echten Spielstarts, klickt optional auf einen
       sichtbaren Button (z. B. "Start"/"Play"), macht mehrere Zeitpunkte und führt eine Szenen-Stichprobe durch.
       Sammelt sichtbare UI-Texte und ordnet Fehlermeldungen aus dem Log der richtigen Szene zu.
  2) Browser-/HTML5-Spiele (index.html oder package.json mit Build):
     - Arbeitet ebenfalls auf einer Kopie; baut Vite/React-Projekte bei Bedarf per `npm install` + `npm run build` in der Kopie.
     - Startet einen lokalen HTTP-Server auf 127.0.0.1 (zufälliger Port) und macht Screenshots über Playwright/Chromium
       (findet automatisch das vorinstallierte Chromium unter /opt/playwright/browsers/..., falls Playwrights eigener
       Standardpfad nicht existiert!). WebGL läuft ohne GPU über SwiftShader (--use-gl=angle --use-angle=swiftshader).
     - Sammelt Browser-Fehler (pageerror, console.error, fehlgeschlagene Requests) UND HTTP-404-Dateipfade!
     - Fallback ohne Python-Modul "playwright": ruft Chromium direkt per CLI (--headless=new) auf.

Ausgaben im Ausgabeordner (Standard: ./game_sight_out im aktuellen Arbeitsverzeichnis):
  - 01_kontaktblatt.jpg (bzw. .png ohne Pillow) ...  : viele Screenshots auf einem Bild (optimal für Tokenbudget!)
  - shots/*.png                                     : Einzelbilder
  - BERICHT_FUER_AGENTEN.md                         : kompakter Bericht mit Pfaden für read_file
  - report.json                                     : strukturierte Daten
  - galerie.html                                    : Offline-Galerie für den Menschen (zum Zeigen mit present_file)
  - logs/                                           : vollständige Engine-/Browser-/npm-Logs

Lizenz: MIT. Es werden niemals Screenshots oder Spieldateien an externe Clouds hochgeladen.
Netzzugriffe nur für optionales Godot-Binary von github.com/godotengine/godot/releases bzw. git clone für --repo.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib
import json
import math
import os
import platform
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

VERSION = "1.4.60"

# Verifiziert per `git ls-remote --tags https://github.com/godotengine/godot` am 27.12.2026.
# Seit v1.4.16 prüft der CI-Job `godot-compat` diese Tabelle bei jedem Push gegen die echten
# Release-Tags (tests/check_godot_tags.py) — ein Tippfehler fällt so vor dem Release auf.
VERIFIED_FALLBACK_TAGS = {
    "4.3": "4.3-stable",
    "4.4": "4.4.1-stable",
    "4.5": "4.5.2-stable",
    "4.6": "4.6.3-stable",
    "4.7": "4.7.2-stable",
}
DEFAULT_GODOT_TAG = "4.7.2-stable"

COPY_IGNORE_DIRS = {
    ".git", ".godot", ".hg", ".svn", "node_modules", ".cache",
    "__pycache__", ".idea", ".vscode", "game_sight_out",
}
SEARCH_SKIP_DIRS = {
    ".git", ".godot", "node_modules", "addons", ".cache", "game_sight",
    "game-sight", "game_sight_out", ".arena", ".vscode", "venv", ".venv",
    "isolated_home", "godot_cache",
}


# ============================================================================
# Grundlagen
# ============================================================================

_SECRETS: "set[str]" = set()

# v1.4.53: Welche Logdateien hat DIESER Lauf geschrieben? `logs/` wird nicht geleert, also können
# Dateien aus früheren Läufen liegen bleiben — und der Bericht nannte sie „Logs (N Datei(en))“, als
# gehörten sie zu diesem Lauf. Wer einen fremden Browser-Log liest, schreibt dessen Fehler diesem
# Spiel zu. Nur Namen, die hier registriert wurden, gelten als eigene.
_LOG_FILES_WRITTEN: "set[str]" = set()
# Ob in diesem Prozess überhaupt ein Lauf gestartet wurde. Nur dann darf der Bericht behaupten, eine
# Datei in `logs/` sei fremd — sonst wäre „fremd“ nur „nicht von uns registriert“.
_RUN_ATTEMPTED = False
SECRET_MIN_LEN = 8  # kürzere Werte sind keine Tokens und würden nur Text zerstören


def register_secret(value: Optional[str]) -> None:
    """Merkt sich ein Geheimnis (z. B. GitHub-Token), damit es in Ausgaben/Berichten neutralisiert wird."""
    if not value:
        return
    val = str(value)
    if len(val) < SECRET_MIN_LEN:
        return
    _SECRETS.add(val)


def scrub_secrets(text: str) -> str:
    """Ersetzt bekannte Geheimnisse durch `***` (idempotent).

    Warum zentral: v1.4.11 hat gezeigt, dass `redact` in `run_proc` nur das **Logfile** reinigte —
    die *zurückgegebenen* Ausgaben landeten unverändert in Fehlermeldungen und damit im
    Notfallbericht (`BERICHT_FUER_AGENTEN.md`). Ein Token in einem Bericht ist ein Leak, also wird
    ab jetzt an jeder Ausgabestelle (`log`, `atomic_write_text`, `run_proc`) entschärft.
    """
    if not text or not _SECRETS:
        return text
    out = text
    for secret in _SECRETS:
        out = out.replace(secret, "***")
    return out


_URL_CRED_RE = re.compile(r"(://[^/@:\s]+):([^@/\s]+)@")
# `https://user:token@host/pfad` -> `https://host/pfad` (Nutzer *und* Passwort raus)
_URL_CRED_STRIP_RE = re.compile(r"://[^/@\s]+@")


def mask_url_credentials(url: str) -> str:
    """Registriert Passwörter/Tokens aus `https://user:token@host/...` und gibt die maskierte URL zurück."""
    if not url:
        return url
    for m in _URL_CRED_RE.finditer(url):
        register_secret(m.group(2))
    return _URL_CRED_RE.sub(r"\1:***@", url)


def strip_url_credentials(url: str) -> str:
    """Entfernt `user:password@` **vollständig** aus einer URL (für Berichte, JSON, Hinweise).

    Warum zusätzlich zu `mask_url_credentials` (v1.4.29): Die maskierte Form
    `https://user:***@github.com/...` sieht harmlos aus, ist aber als `--repo`-Hinweis im Bericht
    unbrauchbar (git scheitert mit `***` als Passwort) — und sie verrät immer noch den Nutzernamen.
    Der Bericht nennt deshalb die reine Repo-Adresse; das Passwort wird dabei als Geheimnis
    registriert, damit es auch in Ausnahmen/Logs nirgends auftaucht.
    """
    if not url:
        return url
    for m in _URL_CRED_RE.finditer(url):
        register_secret(m.group(2))
    return _URL_CRED_STRIP_RE.sub("://", url)


def _json_stdout() -> bool:
    """True, wenn stdout für maschinenlesbares JSON reserviert ist (`--json-summary`/`--json-check`).

    v1.4.28: Vorher gingen die Menschen-Logs **immer** auf stdout. Damit war die dokumentierte
    Kette `see_game.py --check --json-check | python3 -m json.tool` kaputt: stdout enthielt erst
    die Tabelle und dann das JSON, jeder JSON-Parser scheiterte an Zeile 1. Für ein Werkzeug,
    dessen Zweck maschinenlesbare Ausgaben für Agenten sind, ist das ein Kernfehler, kein Schönheits-
    fehler. Jetzt gilt: JSON auf stdout, alles Menschliche auf stderr.
    """
    if "_GS_ARGS" not in globals():
        return False
    return bool(getattr(_GS_ARGS, "json_summary", False) or getattr(_GS_ARGS, "json_check", False))


def _human(*parts: Any, **kwargs: Any) -> None:
    """Ausgabe für Menschen — bei aktiven JSON-Modi auf stderr, sonst auf stdout.

    Entschärft dabei bekannte Geheimnisse (v1.4.29): Ausnahmetexte können eine Quell-URL samt
    Zugangsdaten mitschleppen (`Download fehlgeschlagen für https://user:token@…`). `log()`
    maskierte das schon immer, die direkten Ausgaben nicht — das war der zweite Leck-Pfad.
    """
    kwargs.setdefault("flush", True)
    text = " ".join(str(p) for p in parts)
    print(scrub_secrets(text), file=sys.stderr if _json_stdout() else sys.stdout, **kwargs)


def log(msg: str) -> None:
    _human(f"[GameSight] {scrub_secrets(str(msg))}")


def _json_text(payload: Any) -> str:
    """Serialisiert JSON für die Konsole und entfernt dabei bekannte Geheimnisse (v1.4.29).

    `print()` war die letzte Ausgabestelle ohne Entschärfung: bei `--json-summary` stand ein Token
    aus einer `--repo`-URL unmaskiert auf stdout. Struktur-Hygiene allein reicht nicht — eine
    Ausnahme, ein Pfad oder eine fremde URL können ein Geheimnis trotzdem mitschleppen.
    """
    return scrub_secrets(json.dumps(payload, ensure_ascii=False, indent=2))


# Laufende Kind-Prozessgruppen: PID -> Startzeit-Ticks aus /proc/<pid>/stat (Linux) bzw. None.
# Nur die PID zu merken reicht nicht: PIDs werden wiederverwendet, und `killpg` auf eine
# recycelte PID träfe eine **fremde** Prozessgruppe (v1.4.18).
_ACTIVE_PGIDS: "Dict[int, Optional[int]]" = {}
_IS_WINDOWS = os.name == "nt"


def _proc_start_ticks(pid: int) -> Optional[int]:
    """Startzeit eines Prozesses in Clock-Ticks (Feld 22 aus /proc/<pid>/stat); None, wenn unlesbar.

    Damit lässt sich eine PID eindeutig identifizieren: nach dem Ende des Kindes kann dieselbe
    PID an einen beliebigen anderen Prozess gehen — die Startzeit passt dann nicht mehr.
    """
    if _IS_WINDOWS:
        return None
    try:
        with open(f"/proc/{int(pid)}/stat", "rb") as fh:
            data = fh.read(4096)
    except (OSError, ValueError, TypeError):
        return None
    # Der Kommandoname (Feld 2) steht in Klammern und darf Leerzeichen/Klammern enthalten.
    try:
        rest = data[data.rindex(b")") + 2:].split()
        return int(rest[19])
    except (ValueError, IndexError):
        return None


def _same_process(pid: int, start_ticks: Optional[int]) -> bool:
    """Ist die PID noch **unser** Kindprozess? (Ohne Startzeit-Angabe: im Zweifel ja.)"""
    if start_ticks is None:
        return True
    current = _proc_start_ticks(pid)
    if current is None:
        return True  # Prozess weg oder /proc nicht lesbar -> killpg scheitert harmlos
    return current == start_ticks


def _group_popen_kwargs() -> Dict[str, Any]:
    """Startet Kindprozesse in einer eigenen Gruppe — auf POSIX als eigene Session, auf Windows genähert."""
    if _IS_WINDOWS:
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    return {"start_new_session": True}


def _kill_process_group(pid: int, hard: bool = True) -> None:
    """Beendet eine Prozessgruppe (POSIX: killpg, Windows: taskkill /T)."""
    if _IS_WINDOWS:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
        return
    sig = signal.SIGKILL if hard else signal.SIGTERM
    os.killpg(pid, sig)


class SignalAbort(KeyboardInterrupt):
    """Abbruch durch ein Signal (SIGTERM/SIGHUP/SIGBREAK) — wird wie Strg-C behandelt, aber mit eigenem Exit-Code.

    Warum das nötig ist: ohne Handler beendet Python den Prozess bei SIGTERM **sofort** — kein `finally`,
    kein Aufräumen, keine Kindprozess-Beendigung. Ein Timeout von außen (`timeout 300 …`, CI-Cancel, kill)
    hinterließ deshalb laufende Godot-/Xvfb-Prozesse und eine volle Projektkopie im Arbeitsordner.
    """

    def __init__(self, signum: int):
        super().__init__(signum)
        self.signum = signum


def signal_exit_code(exc: BaseException) -> int:
    """130 (Strg-C) bzw. 128+Signalnummer (z. B. 143 für SIGTERM, 129 für SIGHUP)."""
    signum = getattr(exc, "signum", None)
    if isinstance(signum, int) and signum > 0:
        return 128 + signum
    return 130


def install_abort_handlers() -> List[int]:
    """Macht SIGTERM/SIGHUP (Windows: SIGBREAK) zu einem geordneten Abbruch. Gibt die installierten Signale zurück."""
    installed: List[int] = []
    if threading.current_thread() is not threading.main_thread():
        return installed  # signal.signal() ist nur im Hauptthread erlaubt

    def _handler(signum, _frame):
        raise SignalAbort(int(signum))

    for name in ("SIGTERM", "SIGHUP", "SIGBREAK"):
        signum = getattr(signal, name, None)
        if signum is None:
            continue
        try:
            signal.signal(signum, _handler)
        except (OSError, ValueError, RuntimeError):
            continue
        installed.append(int(signum))
    return installed


def kill_active_children() -> None:
    """Beendet alle noch laufenden Kind-Prozessgruppen (z. B. bei Strg-C).

    Eine PID, die inzwischen einem **anderen** Prozess gehört (PID-Wiederverwendung), wird
    übersprungen — sonst würde ein Abbruch eine fremde Prozessgruppe mit `SIGKILL` treffen.
    """
    for pid, start_ticks in list(_ACTIVE_PGIDS.items()):
        _ACTIVE_PGIDS.pop(pid, None)
        if not _same_process(pid, start_ticks):
            continue
        try:
            _kill_process_group(pid, hard=True)
        except Exception:
            continue


def platform_support_note(platform: Optional[str] = None, os_name: Optional[str] = None) -> str:
    """Ehrlicher Hinweis auf nicht unterstützte Plattformen (oder leerer String auf Linux)."""
    plat = (platform or sys.platform).lower()
    name = (os_name or os.name).lower()
    if name == "nt" or plat.startswith("win"):
        return ("Windows ist NICHT getestet/unterstützt: Godot-Rendering braucht Xvfb + Mesa (Linux). "
                "Der Web-Modus kann funktionieren; Prozessgruppen werden über 'taskkill /T' beendet. "
                "Empfehlung: WSL2 oder Linux-Container.")
    if plat.startswith("darwin"):
        return ("macOS ist NICHT getestet: für Godot fehlt der virtuelle Bildschirm (Xvfb/Mesa llvmpipe). "
                "Der Web-Modus kann funktionieren. Empfehlung: Linux-Container für volle Funktion.")
    return ""


def current_rss_mb() -> Optional[float]:
    """Aktueller Speicherverbrauch des Prozesses (RSS) in MB — `None`, wenn nicht messbar.

    Warum: „läuft lange stabil" war eine Behauptung. Mit dieser Zahl kann ein Agent (und der
    Health-Check) sehen, ob ein Lauf Speicher frisst — auf Linux über `/proc/self/status`,
    sonst über `resource.getrusage` (dort ist es der Spitzenwert).
    """
    try:
        with open("/proc/self/status", "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        return int(parts[1]) / 1024.0
    except (OSError, ValueError):
        pass
    if _IS_WINDOWS:
        # Windows hat weder /proc noch `resource` — Arbeitsmenge über die Win32-API.
        try:
            import ctypes
            import ctypes.wintypes as wt

            class _PMC(ctypes.Structure):
                _fields_ = [
                    ("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = _PMC()
            counters.cb = ctypes.sizeof(counters)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            # Auf modernen Windows-Versionen liegt die Funktion in kernel32 (K32…), in alten in psapi.
            for getter in ("K32GetProcessMemoryInfo",):
                fn = getattr(ctypes.windll.kernel32, getter, None)
                if fn and fn(handle, ctypes.byref(counters), counters.cb):
                    return counters.WorkingSetSize / (1024.0 * 1024.0)
            if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return counters.WorkingSetSize / (1024.0 * 1024.0)
        except Exception:
            pass
        return None
    try:
        import resource

        raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        # macOS meldet Bytes, Linux KB — beide auf MB bringen.
        return raw / (1024.0 * 1024.0) if sys.platform == "darwin" else raw / 1024.0
    except Exception:
        return None


def run_proc(
    cmd: List[str],
    cwd: Optional[Path] = None,
    env: Optional[Dict[str, str]] = None,
    timeout_s: float = 60,
    log_file: Optional[Path] = None,
    redact: Optional[str] = None,
) -> Tuple[int, str, str, bool]:
    """Subprozess in eigener Prozessgruppe; bei Timeout killt es die komplette Gruppe (keine Xvfb/Godot-Zombies)."""
    t0 = time.time()
    p = subprocess.Popen(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        # Godot/Chromium/dotnet schreiben UTF-8 — aber ein natives Werkzeug kann auch mal
        # ungültige Bytes oder (auf Windows) eine andere Codepage ausgeben. Mit 'replace'
        # bleibt das ein lesbarer Log statt eines UnicodeDecodeError, der den ganzen Lauf
        # abräumt (v1.4.7, gefunden von einem Fuzz-Test).
        encoding="utf-8",
        errors="replace",
        **_group_popen_kwargs(),
    )
    _ACTIVE_PGIDS[p.pid] = _proc_start_ticks(p.pid)
    timed_out = False
    try:
        out, err = p.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            _kill_process_group(p.pid, hard=False)
            time.sleep(0.6)
            _kill_process_group(p.pid, hard=True)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
        try:
            out, err = p.communicate(timeout=10)
        except Exception:
            out, err = "", "(Prozess wurde beendet)"
    _ACTIVE_PGIDS.pop(p.pid, None)
    out = out or ""
    err = err or ""
    if redact:
        register_secret(redact)
    # Auch die *zurückgegebenen* Ausgaben entschärfen (nicht nur das Logfile): sie landen in
    # Fehlermeldungen und damit im Bericht.
    out = scrub_secrets(out)
    err = scrub_secrets(err)
    cmd_str = " ".join(cmd)
    if redact:
        cmd_str = cmd_str.replace(redact, "***REDACTED***")
    full = (
        f"$ {cmd_str}\n"
        f"[exit_code={p.returncode}, timed_out={timed_out}, wall_s={time.time()-t0:.2f}]\n"
        + out + "\n--- STDERR ---\n" + err
    )
    if redact:
        full = full.replace(redact, "***REDACTED***")
    full = scrub_secrets(full)  # deckt auch Geheimnisse in der Kommandozeile ab (z. B. Token in der URL)
    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        log_file.write_text(full, encoding="utf-8", errors="replace")
        _LOG_FILES_WRITTEN.add(log_file.name)  # v1.4.53: gehört zu diesem Lauf
    return p.returncode, out, err, timed_out


RUN_MARKER_NAME = ".in_use.json"
KEEP_MARKER_NAME = ".keep_work.json"


def mark_run_dir(run_dir: Path) -> None:
    """Schreibt Host/PID/Startzeit in den Lauf-Ordner — „hier arbeitet gerade jemand“ (v1.4.42).

    Vorher hatte der Aufräumer nur das Alter des Ordners als Signal. Auf einem Netzlaufwerk (oder bei
    falsch gestellter Uhr eines anderen Rechners) konnte ein **laufender** Lauf damit alt aussehen und
    samt Projektkopie gelöscht werden.
    """
    payload = {
        "pid": os.getpid(),
        "host": _host_now(),
        "pid_start": _proc_start_ticks(os.getpid()),
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
        "version": VERSION,
    }
    try:
        atomic_write_text(Path(run_dir) / RUN_MARKER_NAME, _json_text(payload))
    except OSError:
        pass


def unmark_run_dir(run_dir: Path) -> None:
    """Entfernt den Marker wieder (best effort; `--keep-work` behält den Ordner ohne Marker)."""
    try:
        (Path(run_dir) / RUN_MARKER_NAME).unlink()
    except OSError:
        pass


def mark_kept_run_dir(run_dir: Path) -> None:
    """Markiert einen Lauf-Ordner als „ausdrücklich behalten“ (`--keep-work`, v1.4.43).

    Anlass: `--keep-work` behielt den Ordner, entfernte aber den `.in_use.json`-Marker. Für den
    Aufräumer sah der Ordner damit wie ein Rest aus und wurde nach 72 h gelöscht — obwohl der Nutzer
    ihn ausdrücklich zum Nachsehen behalten wollte.
    """
    payload = {
        "kept": True,
        "reason": "keep-work",
        "pid": os.getpid(),
        "host": _host_now(),
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
        "version": VERSION,
    }
    try:
        atomic_write_text(Path(run_dir) / KEEP_MARKER_NAME, _json_text(payload))
    except OSError:
        pass


def run_dir_kept(run_dir: Path) -> Dict[str, Any]:
    """Wurde dieser Lauf-Ordner ausdrücklich behalten? (v1.4.43)

    `state`: `"kept"` (Marker vorhanden) · `"none"` (kein Marker) · `"unreadable"` (kaputt — im
    Zweifel wie behalten, damit nichts verloren geht).
    """
    marker = Path(run_dir) / KEEP_MARKER_NAME
    if not marker.is_file():
        return {"state": "none", "info": {}}
    info = read_run_lock(marker) or {}
    if not info:
        return {"state": "unreadable", "info": {}}
    return {"state": "kept", "info": info}


def run_dir_in_use(run_dir: Path) -> Dict[str, Any]:
    """Ist dieser Lauf-Ordner gerade in Benutzung? (v1.4.42)

    `state`: `"none"` (kein Marker, z. B. Ordner einer älteren Version) · `"live"` (Prozess lebt hier)
    · `"foreign"` (Marker von einem **anderen Rechner** — nie anfassen) · `"stale"` (Prozess weg oder
    PID wiederverwendet) · `"unreadable"` (Marker kaputt: im Zweifel wie „kein Marker“).
    """
    marker = Path(run_dir) / RUN_MARKER_NAME
    if not marker.is_file():
        return {"state": "none", "info": {}}
    info = read_run_lock(marker) or {}
    if not info:
        return {"state": "unreadable", "info": {}}
    host = str(info.get("host") or "")
    if host and host != _host_now():
        return {"state": "foreign", "info": info}
    if not _pid_alive(info.get("pid")):
        return {"state": "stale", "info": info, "reason": "Prozess läuft nicht mehr"}
    ticks = info.get("pid_start")
    if isinstance(ticks, int) and not _same_process(int(info.get("pid")), ticks):
        return {"state": "stale", "info": info,
                "reason": "PID lebt, gehört aber einem anderen Prozess (PID wiederverwendet)"}
    return {"state": "live", "info": info}


def _tree_latest_mtime(root: Path, max_entries: int = 5000) -> float:
    """Jüngste mtime im Baum (höchstens `max_entries` Einträge) — Aktivitätssignal für den Aufräumer.

    Die mtime des Ordners selbst bleibt beim Anlegen stehen; ein laufender Lauf schreibt aber tief
    innen (`isolated_copy/…`) weiter. Deshalb zählt der ganze Baum, gedeckelt, damit ein riesiger
    Rest-Ordner den Start nicht ausbremst.
    """
    newest = 0.0
    try:
        newest = root.stat().st_mtime
    except OSError:
        pass
    count = 0
    stack: List[Path] = [root]
    while stack and count < max_entries:
        d = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            count += 1
            try:
                m = e.stat(follow_symlinks=False).st_mtime
                if m > newest:
                    newest = m
                if e.is_dir(follow_symlinks=False):
                    stack.append(Path(e.path))
            except OSError:
                continue
            if count >= max_entries:
                break
    return newest or time.time()


def _shell_hint_path(path: Path) -> str:
    """Pfad so zitieren, dass ein Kopieren des Hinweises im Terminal genau diesen Pfad trifft (v1.4.44).

    Ohne Zitat zerlegte ein Leerzeichen im Arbeitsordner („/media/Meine Platte/…“) den Befehl in zwei
    Ziele; unter POSIX übernimmt das `shlex.quote`, unter Windows reichen doppelte Anführungszeichen.
    """
    text = str(path)
    if os.name == "nt":
        return f'"{text}"' if any(ch in text for ch in ' \t&()^') else text
    return shlex.quote(text)


def prune_stale_run_dirs(work_base: Path, min_age_hours: float = 24.0,
                         min_age_hours_full: float = 72.0, delete: bool = True) -> List[str]:
    """Räumt Rest-Ordner abgebrochener Läufe auf — aber keinen, in dem noch gearbeitet wird.

    Zwei Stufen, damit weder Platz noch fremder Inhalt unnötig verloren geht:
    - **leere** `run_*`-Ordner ab `min_age_hours` (24 h, wie bisher),
    - **volle** `run_*`-Ordner (isolierte Projektkopie nach SIGKILL/Abbruch) ab `min_age_hours_full` (72 h).
      Ohne die zweite Stufe blieb eine komplette Projektkopie für immer liegen — bei wiederholten Läufen
      ein echter Plattenfresser (siehe Disk-voll-Test).
    Andere Ordner (`godot_cache`, `isolated_home`, …) werden nie angefasst.

    v1.4.42: Das Alter allein war ein zu schwaches Signal. Ein Lauf-Ordner mit `.in_use.json` eines
    **laufenden** Prozesses bleibt liegen, einer von einem **anderen Rechner** wird nie angefasst, und
    das Alter zählt jetzt ab der jüngsten mtime **im Baum** (ein laufender Lauf schreibt tief innen).

    v1.4.44: `delete=False` beantwortet nur die Frage „was würde aufgeräumt?“ — nichts wird angefasst
    und nichts geloggt. Genau das brauchen `--dry-run` und `--list-projects` (v1.4.45).
    """
    _say = log if delete else (lambda *_a, **_k: None)
    removed: List[str] = []
    kept: List[str] = []
    kept_broken: List[str] = []
    now = time.time()
    try:
        children = sorted(work_base.iterdir())
    except OSError:
        return removed
    for child in children:
        try:
            if not child.is_dir() or not child.name.startswith("run_"):
                continue
            keep_state = run_dir_kept(child)
            if keep_state.get("state") == "kept":
                # v1.4.43: ausdrücklich behalten (--keep-work) — auch ein alter Ordner bleibt liegen.
                kept.append(child.name)
                continue
            if keep_state.get("state") == "unreadable":
                # v1.4.44: liegen bleibt er trotzdem (im Zweifel nichts löschen) — aber die Meldung
                # darf nicht behaupten, hier hätte jemand `--keep-work` gesagt.
                kept_broken.append(child.name)
                continue
            usage = run_dir_in_use(child)
            state = usage.get("state")
            info = usage.get("info") or {}
            if state == "live":
                _say(f"Lauf-Ordner {child.name} gehört zu einem laufenden Prozess "
                    f"(PID {info.get('pid')}) — bleibt unangetastet.")
                continue
            if state == "foreign":
                _say(f"Lauf-Ordner {child.name} stammt von einem anderen Rechner "
                    f"(Host {info.get('host')}) — wird nicht angefasst.")
                continue
            if state == "unreadable":
                # v1.4.44: Ein kaputter .in_use.json ist kein Beweis, dass dort niemand arbeitet
                # (0-Byte-Platzhalter auf einem Netzlaufwerk, fremde Schreibweise, von Hand editiert).
                # Vorher fiel dieser Fall durch und der Ordner wurde nach 72 h gelöscht.
                _say(f"Lauf-Ordner {child.name}: der Marker {RUN_MARKER_NAME} ist unlesbar — "
                    f"bleibt liegen, bitte selbst prüfen: {child}")
                continue
            age_h = (now - _tree_latest_mtime(child)) / 3600.0
            is_empty = not any(child.iterdir())
            if is_empty and age_h >= min_age_hours:
                if delete:
                    child.rmdir()
                removed.append(child.name)
            elif not is_empty and age_h >= min_age_hours_full:
                if delete:
                    shutil.rmtree(child, ignore_errors=True)
                    if child.exists():  # teilweise gesperrt: nicht als „weg“ melden
                        continue
                removed.append(child.name)
        except OSError:
            continue
    if kept:
        # v1.4.44: Der Hinweis nannte `rm -rf <work>/run_*` — ein Muster, das auch Ordner
        # laufender oder fremder Läufe trifft. Jetzt stehen die genannten Pfade selbst da.
        shown = kept[:5]
        targets = " ".join(_shell_hint_path(work_base / name) for name in shown)
        rest = len(kept) - len(shown)
        verb = "wurde" if len(kept) == 1 else "wurden"
        _say(f"{len(kept)} Lauf-Ordner {verb} mit --keep-work behalten und "
            f"{'bleibt' if len(kept) == 1 else 'bleiben'} liegen "
            f"({', '.join(shown)}{' …' if rest else ''}). Löschen, wenn nicht mehr gebraucht: "
            f"rm -rf {targets}" + (f"  (+{rest} weitere aus der Liste)" if rest else ""))
        _say("Hinweis: nicht das Muster run_* löschen — dieselbe Arbeitswurzel kann Ordner "
            "laufender oder fremder Läufe enthalten.")
    if kept_broken:
        n = len(kept_broken)
        names = ', '.join(kept_broken[:3]) + (' …' if n > 3 else '')
        if n == 1:
            _say(f"Bei 1 Lauf-Ordner ist die Behalt-Marke unlesbar ({names}) — er bleibt liegen, "
                f"bitte selbst prüfen: {work_base}")
        else:
            _say(f"Bei {n} Lauf-Ordnern ist die Behalt-Marke unlesbar ({names}) — sie bleiben "
                f"liegen, bitte selbst prüfen: {work_base}")
    return removed


def atomic_write_text(path: Path, text: str) -> None:
    """Schreibt Text atomar (temporäre Datei + os.replace).

    Damit sieht niemand eine halb geschriebene BERICHT_FUER_AGENTEN.md / report.json /
    galerie.html — auch nicht, wenn ein zweiter Lauf parallel in denselben --out-Ordner
    schreibt oder der Datenträger mitten im Schreiben voll läuft.
    """
    path = Path(path)
    text = scrub_secrets(text)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Eindeutiger Temp-Name pro Aufruf (mkstemp): mit einem pid-basierten Namen konnten zwei
    # Threads/Drittprozesse dieselbe .part-Datei benutzen und eine noch leere Datei
    # per os.replace an ihren Platz schieben -> Leser sahen kurz 0 Byte (v1.4.5 behoben).
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".part")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(tmp, 0o644)  # mkstemp legt 0600 an; Bericht/Galerie sollen lesbar bleiben
        except OSError:
            pass
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def count_output_images(out_dir: Path) -> int:
    """Wie viele Einzelbilder liegen (noch) im Ausgabeordner? (v1.4.46)

    Der Abbruchbericht sagte bisher immer „es ist noch kein Screenshot entstanden“ — auch dann, wenn
    `shots/` bereits Bilder enthielt und nur das Schreiben des Berichts gescheitert war.
    """
    shots = Path(out_dir) / "shots"
    try:
        return sum(1 for f in shots.iterdir() if f.is_file() and f.suffix.lower() in
                   (".png", ".jpg", ".jpeg", ".webp"))
    except OSError:
        return 0


def safe_write_report(path: Path, text: str, *, label: str = "Bericht",
                      near: Optional[Path] = None,
                      fallback_dir: Optional[Path] = None) -> Optional[Path]:
    """Schreibt einen Bericht — und scheitert nicht am Scheitern (v1.4.46).

    Anlass: Schlug das Schreiben von `BERICHT_FUER_AGENTEN.md` fehl (klassisch: `ENOSPC`, die Platte
    lief während des Laufs voll), flog die Ausnahme aus dem `except`-Zweig von `main()` heraus. Ergebnis:
    ein Python-Traceback, Exit-Code 1, **kein** Bericht — genau in dem Moment, in dem der Bericht
    gebraucht wird. Dasselbe galt für Strg-C/SIGTERM.

    Reihenfolge: der gewünschte Ort, dann `fallback_dir` (damit Bericht und `report.json` zusammen
    liegen), dann die Notfallorte aus v1.4.40 (`emergency_out_dir`). Keiner beschreibbar -> `None`;
    der Aufrufer sagt dann im Klartext, dass es KEINEN Bericht gibt.
    """
    path = Path(path)
    try:
        atomic_write_text(path, text)
        return path
    except OSError as e:
        log(f"WARNUNG: {label} konnte nicht nach {path} geschrieben werden ({e}).")

    def _targets():
        if fallback_dir is not None:
            yield Path(fallback_dir)
        yield emergency_out_dir(prefer_near=near if near is not None else path.parent)

    for target in _targets():
        if target is None:
            continue
        alt = Path(target) / path.name
        try:
            atomic_write_text(alt, text)
        except OSError as e:
            log(f"WARNUNG: Ausweichort {alt} scheitert ebenfalls ({e}).")
            continue
        extra = ""
        if emergency_dir_is_temporary(Path(target)):
            extra = " (temporär — bitte jetzt lesen oder kopieren)"
        log(f"{label} liegt ausweichlich hier: {alt}{extra}")
        return alt
    log(f"FEHLER: es gibt KEINEN {label} — weder {path} noch ein Ausweichort ist beschreibbar.")
    return None


def workspace_search_root() -> Optional[Path]:
    """Wurzel der automatischen Spielsuche: /home/user im Arena-Sandbox, sonst das Home-Verzeichnis.

    Vorher war "/home/user" hart kodiert — unter Windows/macOS läuft diese Suche damit ins Leere
    (bzw. auf ein nicht existierendes Laufwerks-relatives Verzeichnis).
    """
    if _IS_WINDOWS or sys.platform == "darwin":
        return Path.home()
    arena_home = Path("/home/user")
    return arena_home if arena_home.exists() else Path.home()


def default_out_dir(arena_home: Optional[Path] = None) -> Path:
    """Plattformbewusster Default-Ausgabeordner (persistent, nicht im flüchtigen /tmp).

    Linux/Arena: `/home/user/game_sight_out` — **nur wenn `/home/user` existiert** (so wie
    `default_work_candidates()` es schon immer gemacht hat), sonst `~/game_sight_out`.
    macOS: `~/game_sight_out`. Windows: `%LOCALAPPDATA%/game_sight_out`.
    Mit `GAME_SIGHT_OUT` überschreibbar.

    v1.4.30: Der Pfad war auf Linux hart kodiert. Auf einem GitHub-Runner (HOME=/home/runner,
    `/home/user` existiert nicht und darf nicht angelegt werden) schlug der Lauf deshalb fehl bzw.
    wich vorher still in `./game_sight_out` aus. Die Arena-Sandbox verhält sich unverändert.
    """
    env = os.environ.get("GAME_SIGHT_OUT", "").strip()
    if env:
        return Path(env).expanduser()
    if _IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("USERPROFILE") or str(Path.home())
        return Path(base) / "game_sight_out"
    if sys.platform == "darwin":
        return Path.home() / "game_sight_out"
    arena = Path(arena_home) if arena_home is not None else Path("/home/user")
    if arena.is_dir():
        return arena / "game_sight_out"
    return Path.home() / "game_sight_out"


def default_work_candidates() -> List[Path]:
    """Kandidaten für den Arbeitsordner, plattformbewusst (Linux bevorzugt /var/tmp = echte Festplatte)."""
    env = os.environ.get("GAME_SIGHT_WORK_DIR", "").strip()
    if env:
        return [Path(env).expanduser()]
    tmp = Path(tempfile.gettempdir())
    if _IS_WINDOWS:
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("USERPROFILE") or str(Path.home())
        return [Path(base) / "game_sight" / "work", tmp / "game_sight_work"]
    if sys.platform == "darwin":
        return [Path.home() / "Library" / "Caches" / "game_sight" / "work", tmp / "game_sight_work"]
    return [
        Path("/var/tmp/game_sight_work"),
        Path.home() / ".cache" / "game_sight" / "work",
        tmp / "game_sight_work",
    ]


class WorkDirUnusable(RuntimeError):
    """Ein ausdrücklich gewünschter Arbeitsordner ist nicht nutzbar (v1.4.31).

    Vorher wurde er still durch einen frisch erfundenen Temp-Ordner ersetzt: der Nutzer zeigte mit
    `--work-dir` auf ein großes Laufwerk, Game Sight lud Godot (~90 MB) + Projektkopie aber in ein
    beliebiges anderes Verzeichnis (oft das kleine RAM-tmpfs) — ohne eine einzige Warnung.
    """


WORK_ROOT_MIN_FREE_GB = 2.0


def nearest_existing_dir(path: Path) -> Optional[Path]:
    """Nächster existierender **Ordner** zu `path` — ohne etwas anzulegen (v1.4.38).

    Für Auskünfte (`--check`) braucht man Platz- und Schreibprüfungen, ohne den gemeinten Ordner zu
    erzeugen. Ist `path` selbst eine Datei, gibt es keinen gültigen Ordner -> `None`.
    """
    cur = Path(path)
    while cur != cur.parent and not cur.exists():
        cur = cur.parent
    return cur if cur.is_dir() else None


def work_root_choice(user_work_dir: Optional[str],
                     create: bool = True) -> Tuple[Path, Dict[str, Any]]:
    """Wählt den Arbeitsordner **und protokolliert, warum** (v1.4.37).

    Bevorzugt Festplatte (/var/tmp, ~20 GB), NICHT das kleine RAM-tmpfs /tmp (~992 MB auf manchen
    Sandboxes). Ein **ausdrücklich** gewünschter Ordner (`--work-dir` oder `GAME_SIGHT_WORK_DIR`)
    wird nie still ersetzt: ist er unbrauchbar, fliegt `WorkDirUnusable` (v1.4.31).

    Anlass für die Rückgabe des Protokolls: die 2-GB-Schwelle stand schon immer im Code, aber wenn
    **kein** Kandidat sie erreichte, gab die Funktion den zu kleinen Ordner (oder gar einen
    `mkdtemp()`-Ordner im RAM-tmpfs) **ohne ein einziges Wort** zurück. Der Bericht nannte nur den
    Pfad — nicht, dass dort kaum Platz ist. Wer den Lauf danach mit „No space left on device"
    scheitern sah, hatte keinen Hinweis darauf, dass die Ursache bei der Ordnerwahl lag.

    `kind` im Protokoll: `"explicit"`/`"default"` (≥ 2 GB frei, alles gut) · `"explicit_small"`
    (Wunsch übernommen, aber knapp) · `"low_space"` (Default-Kandidat unter der Schwelle) ·
    `"temp_fallback"` (kein Kandidat nutzbar, Ordner wurde temporär angelegt).

    `create=False` ist die Auskunfts-Variante für `--check` (v1.4.38): es wird **kein** Ordner
    angelegt. Die Schreibbarkeit wird mit einer Probedatei im vorhandenen Ordner (bzw. im nächsten
    existierenden Elternordner) geprüft, die sofort wieder verschwindet.
    """
    env_work = os.environ.get("GAME_SIGHT_WORK_DIR", "").strip()
    explicit = bool(user_work_dir) or bool(env_work)
    cands: List[Path] = []
    if user_work_dir:
        cands.append(Path(user_work_dir).expanduser().resolve())
    else:
        cands += default_work_candidates()
    info: Dict[str, Any] = {"path": "", "kind": "", "free_gb": None, "exists": False,
                            "min_free_gb": WORK_ROOT_MIN_FREE_GB, "candidates": []}
    fallback: Optional[Path] = None
    fallback_free: Optional[float] = None
    last_error: Optional[BaseException] = None
    for c in cands:
        try:
            probe_dir = c
            if create:
                c.mkdir(parents=True, exist_ok=True)
            elif not c.exists():
                # v1.4.38: nichts anlegen — Schreibtest im nächsten existierenden Elternordner.
                found = nearest_existing_dir(c)
                if found is None:
                    raise FileNotFoundError(f"kein existierender Elternordner für {c}")
                probe_dir = found
            f = probe_dir / f".wtest_{os.getpid()}"
            f.write_text("ok")
            f.unlink()
            free_gb = shutil.disk_usage(probe_dir).free / (1024 ** 3)
            info["candidates"].append(f"{c} ({free_gb:.1f} GB frei)")
            if free_gb >= WORK_ROOT_MIN_FREE_GB:
                info.update(path=str(c), free_gb=round(free_gb, 1), exists=c.exists(),
                            kind="explicit" if explicit else "default")
                return c, info
            if fallback is None:
                fallback, fallback_free = c, free_gb
        except Exception as e:
            last_error = e
            info["candidates"].append(f"{c} (nicht nutzbar: {e})")
            continue
    if fallback is not None:
        info.update(path=str(fallback), free_gb=round(fallback_free or 0.0, 1),
                    exists=fallback.exists(),
                    kind="explicit_small" if explicit else "low_space")
        return fallback, info
    if explicit:
        requested = Path(user_work_dir or env_work).expanduser()
        if requested.exists() and not requested.is_dir():
            reason = "ist eine Datei, kein Ordner"
        else:
            reason = str(last_error) if last_error is not None else "nicht beschreibbar"
        raise WorkDirUnusable(f"{requested} {reason}")
    if not create:
        # Auskunft: den geplanten Ausweichordner nennen, aber keinen anlegen (v1.4.38).
        planned = Path(tempfile.gettempdir()) / "game_sight_fb_<pid>"
        try:
            planned_free = round(shutil.disk_usage(Path(tempfile.gettempdir())).free / (1024 ** 3), 1)
        except Exception:
            planned_free = None
        info.update(path=str(planned), free_gb=planned_free, exists=False, kind="temp_fallback")
        return planned, info
    tmp = Path(tempfile.mkdtemp(prefix="game_sight_fb_"))
    try:
        tmp_free = round(shutil.disk_usage(tmp).free / (1024 ** 3), 1)
    except Exception:
        tmp_free = None
    info.update(path=str(tmp), free_gb=tmp_free, exists=True, kind="temp_fallback")
    return tmp, info


def safe_work_root(user_work_dir: Optional[str]) -> Path:
    """Nur der Pfad — die Begründung liefert `work_root_choice()` (v1.4.37)."""
    return work_root_choice(user_work_dir)[0]


def work_root_note(info: Optional[Dict[str, Any]]) -> str:
    """Klartext-Warnung zur Ordnerwahl — leer, wenn alles in Ordnung ist (v1.4.37)."""
    if not info:
        return ""
    kind = info.get("kind")
    path = info.get("path") or "?"
    free = info.get("free_gb")
    free_txt = f"{free:.1f} GB" if isinstance(free, (int, float)) else "unbekannt viel"
    if kind == "low_space":
        return (f"Achtung: der Arbeitsordner {path} hat nur {free_txt} frei "
                f"(empfohlen mindestens {WORK_ROOT_MIN_FREE_GB:.0f} GB). Projektkopie, Godot-Download "
                f"(~90 MB, entpackt mehr) und Zwischenbilder landen dort; wird es eng, bricht der Lauf "
                f"mit 'No space left on device' ab. Abhilfe: `--work-dir` auf einen Ordner auf der "
                f"echten Festplatte zeigen lassen (nicht /tmp).")
    if kind == "explicit_small":
        return (f"Achtung: dein `--work-dir` {path} wurde wie gewünscht übernommen, hat aber nur "
                f"{free_txt} frei (empfohlen mindestens {WORK_ROOT_MIN_FREE_GB:.0f} GB) — Game Sight "
                f"ersetzt einen ausdrücklich gewählten Ordner nicht still. Bei Platzmangel bricht der "
                f"Lauf mit 'No space left on device' ab.")
    if kind == "temp_fallback":
        return (f"Achtung: keiner der üblichen Arbeitsordner war nutzbar — Game Sight legt die Arbeit "
                f"deshalb in den temporären Ordner {path} ({free_txt} frei). Der Ordner wird am Ende "
                f"des Laufs wieder aufgeräumt (mit `--keep-work` bleibt er zum Nachsehen); ein kleines "
                f"RAM-tmpfs reicht für große Projekte trotzdem nicht. Abhilfe: `--work-dir` auf einen "
                f"beschreibbaren Ordner mit mindestens {WORK_ROOT_MIN_FREE_GB:.0f} GB zeigen lassen.")
    return ""


def work_root_row(info: Optional[Dict[str, Any]]) -> Tuple[str, bool, str]:
    """Tabellenzeile für `--check`: wo würde gearbeitet, und reicht der Platz? (v1.4.37)"""
    if not info:
        return ("Arbeitsordner", False, "nicht bestimmbar")
    kind = info.get("kind")
    path = info.get("path") or "?"
    free = info.get("free_gb")
    free_txt = f"{free:.1f} GB frei" if isinstance(free, (int, float)) else "Platz unbekannt"
    planned_txt = "" if info.get("exists") else " — wird beim Lauf angelegt (--check legt nichts an)"
    if kind in ("explicit", "default"):
        return ("Arbeitsordner", True, f"{path} ({free_txt}){planned_txt}")
    if kind == "explicit_small":
        return ("Arbeitsordner", False,
                f"{path} ({free_txt}) — unter {WORK_ROOT_MIN_FREE_GB:.0f} GB, `--work-dir` prüfen"
                f"{planned_txt}")
    if kind == "low_space":
        return ("Arbeitsordner", False,
                f"{path} ({free_txt}) — unter {WORK_ROOT_MIN_FREE_GB:.0f} GB; `--work-dir` auf ein "
                f"Laufwerk mit Platz zeigen lassen{planned_txt}")
    return ("Arbeitsordner", False,
            f"{path} ({free_txt}) — Ausweichordner, weil kein üblicher Arbeitsordner nutzbar war; "
            f"`--work-dir` setzen{planned_txt}")


def cleanup_temp_work_root(work_base: Optional[Path], info: Optional[Dict[str, Any]],
                           keep: bool = False) -> None:
    """Räumt einen nur aus der Not geborenen Arbeitsordner wieder ab (v1.4.38).

    Vorher blieb `game_sight_fb_…` nach jedem Lauf liegen — inklusive Projektkopie und womöglich
    eines ~90 MB großen Godot-Downloads im RAM-`tmpfs`. Der Bericht sagte das zwar („wird NICHT
    aufgeräumt“), aber ein Ordner, den niemand angefordert hat, soll auch wieder verschwinden.
    """
    if not info or info.get("kind") != "temp_fallback" or work_base is None:
        return
    if keep:
        log(f"Temporärer Arbeitsordner bleibt erhalten (`--keep-work`): {work_base}")
        return
    try:
        shutil.rmtree(str(work_base), ignore_errors=True)
        log(f"Temporärer Arbeitsordner aufgeräumt: {work_base}")
    except Exception as e:  # pragma: no cover - letzte Rückfalllinie
        log(f"WARNUNG: temporärer Arbeitsordner {work_base} konnte nicht aufgeräumt werden: {e}")


def work_base_for_inspection() -> Path:
    """Nur für Anzeige-Zweige (Demos/Cache in `--check`): wirft nie und erfindet keinen Temp-Ordner."""
    try:
        # v1.4.38: `--check` ist eine Auskunft — hier wird kein Ordner angelegt.
        return work_root_choice(_check_work_root(), create=False)[0]
    except WorkDirUnusable:
        return default_work_candidates()[0]


def cleanup_run_dir(run_dir: Path, keep: bool = False) -> None:
    """Räumt den Lauf-Ordner (isolierte Kopie) auf — außer --keep-work ist gesetzt.

    Wird auch von --dry-run/--list-projects genutzt; diese Zweige kehrten vorher aus main()
    zurück, ohne aufzuräumen -> pro Aufruf blieb eine komplette Projektkopie in /var/tmp liegen.
    """
    if keep:
        return
    try:
        shutil.rmtree(run_dir, ignore_errors=True)
    except Exception:
        pass


LOCK_FILE_NAME = ".game_sight.lock"
EXIT_ALREADY_RUNNING = 4
LOCK_STALE_SECONDS = 10.0  # unlesbare Sperre gilt erst nach 10 s als Karteileiche (Schreib-Rennen)


class RunAlreadyActive(RuntimeError):
    """Ein anderer Game-Sight-Lauf schreibt gerade in denselben Ausgabeordner."""

    def __init__(self, lock_path: Path, info: Dict[str, Any], state: str = "busy",
                 note: str = ""):
        self.lock_path = lock_path
        self.info = info
        self.state = state
        self.note = note
        super().__init__(self._message())

    def _message(self) -> str:
        pid = self.info.get("pid", "?")
        host = self.info.get("host", "?")
        started = self.info.get("started", "?")
        out = self.info.get("out_dir", self.lock_path.parent)
        if self.state == "foreign":
            # v1.4.41: auf einem geteilten Ordner ist die PID des anderen Rechners hier sinnlos.
            return (f"Der Ausgabeordner {out} ist von einem Lauf auf einem **anderen Rechner** gesperrt "
                    f"(Host {host}, PID {pid}, gestartet {started}). Ob dort noch etwas läuft, kann "
                    f"Game Sight von hier aus nicht prüfen — deshalb wird diese Sperre NICHT "
                    f"automatisch übernommen (sonst schrieben zwei Rechner in dieselben Bilder und "
                    f"Berichte). Wenn du sicher bist, dass dort nichts mehr läuft: Sperre löschen "
                    f"(rm '{self.lock_path}') oder bewusst parallel starten (--allow-parallel). "
                    f"Andernfalls ein anderes --out wählen.")
        if self.state == "unreadable":
            return (f"Die Sperrdatei {self.lock_path} ist gerade nicht lesbar (ein anderer Lauf schreibt "
                    f"sie vermutlich oder ein fremdes Werkzeug hat sie angelegt). Nichts wurde "
                    f"verändert — bitte in ein paar Sekunden erneut versuchen. Bleibt sie bestehen: "
                    f"rm '{self.lock_path}'.")
        extra = f" {self.note}" if self.note else ""
        hint = ("Läuft der andere Lauf nicht mehr, kann die Sperre gelöscht werden: "
                f"rm '{self.lock_path}'. Oder bewusst parallel starten: --allow-parallel.")
        return (f"Es läuft bereits ein Game-Sight-Lauf für den Ausgabeordner {out} "
                f"(PID {pid} auf {host}, gestartet {started}) — Abbruch, damit sich die Berichte und "
                f"Screenshots zweier Läufe nicht vermischen.{extra} {hint}")


def _pid_alive(pid: Any) -> bool:
    """Lebt der Prozess mit dieser PID noch? (defensiv: Unbekanntes gilt als „lebt")."""
    try:
        pid_i = int(pid)
    except (TypeError, ValueError):
        return False
    if pid_i <= 0:
        return False
    if _IS_WINDOWS:
        # v1.4.41: exakter Treffer statt Teilstring. Vorher galt PID 1234 als „lebt“, sobald
        # 12345 in der Taskliste stand — eine tote Sperre konnte so ewig blockieren.
        try:
            r = subprocess.run(["tasklist", "/FI", f"PID eq {pid_i}", "/FO", "CSV", "/NH"],
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=15)
            out = r.stdout or ""
        except Exception:
            return True
        for row in out.splitlines():
            fields = [f.strip().strip('"') for f in row.split(",")]
            if len(fields) >= 2 and fields[1] == str(pid_i):
                return True
        return False
    try:
        os.kill(pid_i, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # fremder Prozess -> er existiert
    except OSError:
        return True
    return True


def read_run_lock(lock_path: Path) -> Optional[Dict[str, Any]]:
    """Liest die Sperrdatei; `None`, wenn sie fehlt oder unlesbar/kaputt ist."""
    try:
        data = json.loads(lock_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _lock_is_old(lock_path: Path, min_age_s: float = LOCK_STALE_SECONDS) -> bool:
    try:
        return (time.time() - lock_path.stat().st_mtime) >= min_age_s
    except OSError:
        return False


def _host_now() -> str:
    """Rechnername, wie er in Sperrdateien steht (leer -> "?")."""
    try:
        return platform.node() or "?"
    except Exception:  # pragma: no cover - defensiv
        return "?"


def lock_age_s(lock_path: Path) -> Optional[float]:
    """Alter der Sperrdatei in Sekunden (None, wenn nicht messbar)."""
    try:
        return max(0.0, time.time() - lock_path.stat().st_mtime)
    except OSError:
        return None


def lock_usage(lock_path: Path) -> Dict[str, Any]:
    """Wer hält diese Sperre wirklich? (v1.4.41)

    Rückgabe: `{"state": …, "info": …, "reason": …, "age_s": …}` mit `state`:
      · `"free"`      — keine Sperrdatei
      · `"busy"`      — gleicher Rechner, der Prozess lebt (und ist wirklich noch derselbe)
      · `"foreign"`   — Sperre von einem **anderen Rechner**: hier nicht prüfbar
      · `"stale"`     — Prozess weg oder PID inzwischen neu vergeben
      · `"unreadable"`— leer/kaputt; erst nach `LOCK_STALE_SECONDS` übernehmbar

    Anlass: `acquire_run_lock()` schrieb den Host in die Sperre, **verglich ihn aber nie** — auf
    einem Netzlaufwerk wurde die Sperre eines anderen Rechners übernommen, sobald deren PID hier
    nicht existierte (zwei Läufe schreiben dann in denselben Ordner). Der Cache-Lock machte es
    daneben schon richtig („fremder Rechner -> im Zweifel respektieren“).
    """
    if not lock_path.exists():
        return {"state": "free", "info": {}}
    info = read_run_lock(lock_path) or {}
    age = lock_age_s(lock_path)
    if not info:
        return {"state": "unreadable", "info": {}, "age_s": age,
                "stale": age is not None and age >= LOCK_STALE_SECONDS}
    host = str(info.get("host") or "")
    if host and host != _host_now():
        return {"state": "foreign", "info": info, "age_s": age}
    pid = info.get("pid")
    if not _pid_alive(pid):
        return {"state": "stale", "info": info, "age_s": age,
                "reason": "Prozess läuft nicht mehr"}
    ticks = info.get("pid_start")
    if isinstance(ticks, int) and not _same_process(int(pid), ticks):
        return {"state": "stale", "info": info, "age_s": age,
                "reason": "PID lebt, gehört aber einem anderen Prozess (PID wiederverwendet)"}
    return {"state": "busy", "info": info, "age_s": age}


def acquire_run_lock(out_dir: Path, allow_parallel: bool = False) -> Optional[Path]:
    """Sperrt den Ausgabeordner für diesen Lauf. Gibt den Sperrpfad zurück (oder None bei --allow-parallel).

    Warum: zwei gleichzeitige Läufe in denselben Ordner schreiben beide `shots/f0001.png`,
    `BERICHT_FUER_AGENTEN.md` und `report.json` — die Berichte zeigen dann Bilder des *anderen* Laufs.
    Eine vorhandene Sperre eines **toten** Prozesses (Absturz/SIGKILL) blockiert nicht: sie wird übernommen.
    """
    if allow_parallel:
        return None
    lock_path = out_dir / LOCK_FILE_NAME
    payload = {
        "pid": os.getpid(),
        "host": _host_now(),
        # v1.4.41: Startzeit-Ticks machen die PID eindeutig (eine wiederverwendete PID erbt sonst
        # die Sperre eines toten Laufs und blockiert den Ordner, bis der neue Prozess endet).
        "pid_start": _proc_start_ticks(os.getpid()),
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
        "out_dir": str(out_dir),
        "version": VERSION,
    }
    for attempt in (1, 2):
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            usage = lock_usage(lock_path)
            state = str(usage.get("state"))
            info = usage.get("info") or {}
            if attempt == 1:
                if state == "stale":
                    log(f"Alte Sperre von PID {info.get('pid')} wird übernommen "
                        f"({usage.get('reason') or 'Prozess läuft nicht mehr'}).")
                elif state == "unreadable" and usage.get("stale"):
                    # Leere/kaputte Sperre (Absturz beim Schreiben, fremdes Werkzeug): erst nach
                    # LOCK_STALE_SECONDS übernehmen — ein anderer Lauf schreibt sie evtl. gerade.
                    log(f"Unlesbare Sperre {lock_path.name} ist älter als {LOCK_STALE_SECONDS:.0f} s "
                        f"und wird als Karteileiche übernommen.")
                elif state == "foreign":
                    raise RunAlreadyActive(lock_path, info, state="foreign") from None
                elif state == "unreadable":
                    raise RunAlreadyActive(lock_path, info, state="unreadable") from None
                else:
                    raise RunAlreadyActive(lock_path, info) from None
                try:
                    lock_path.unlink()
                except OSError:
                    pass
                continue
            raise RunAlreadyActive(lock_path, info, state=state) from None
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return lock_path
    raise RunAlreadyActive(lock_path, read_run_lock(lock_path) or {})


def release_run_lock(lock_path: Optional[Path]) -> None:
    if not lock_path:
        return
    try:
        lock_path.unlink()
    except FileNotFoundError:
        return
    except OSError:
        return


CACHE_LOCK_TIMEOUT_S = 900.0   # so lange warten parallele Läufe auf ein großes Download-Ergebnis
CACHE_LOCK_STALE_S = 3600.0    # älter gilt als Karteileiche (ein Lauf lädt nie stundenlang)


class CacheLock:
    """Sperrdatei für **gemeinsam genutzte** Caches (Godot-Download, rootless .NET-SDK).

    Zwei gleichzeitige Läufe mit demselben `--work-dir` luden bisher in **dieselbe** ZIP-Datei und
    entpackten in **denselben** Ordner: ein Lauf konnte dem anderen gerade die halbe Binary unter den
    Füßen wegräumen (`rmtree` vor dem Entpacken). Die Sperre serialisiert nur das Befüllen des Caches;
    ist der Cache fertig, laufen alle Läufe ohne Sperre weiter.

    Es wird nie blockiert, wenn es nicht sein muss: nach `timeout_s` wird ohne Sperre weitergearbeitet
    (ein Cache ist ein Beschleuniger, kein Grund für einen hängenden Lauf). Karteileichen toter
    Prozesse werden übernommen.
    """

    def __init__(self, path: Path, timeout_s: float = CACHE_LOCK_TIMEOUT_S,
                 stale_s: float = CACHE_LOCK_STALE_S, poll_s: float = 0.2):
        self.path = Path(path)
        self.timeout_s = float(timeout_s)
        self.stale_s = float(stale_s)
        self.poll_s = max(0.01, float(poll_s))
        self.acquired = False
        self.waited_s = 0.0

    def _payload(self) -> Dict[str, Any]:
        return {
            "pid": os.getpid(),
            "host": platform.node() or "?",
            "started": time.strftime("%Y-%m-%d %H:%M:%S"),
            "purpose": "cache",
        }

    def _is_stale(self, info: Optional[Dict[str, Any]]) -> bool:
        if info is None:
            # Kaputt/leer: erst nach einer Weile übernehmen (jemand schreibt sie evtl. gerade).
            try:
                return (time.time() - self.path.stat().st_mtime) >= LOCK_STALE_SECONDS
            except OSError:
                return False
        host = info.get("host")
        if host and host != (platform.node() or "?"):
            return False  # fremder Rechner (Netzlaufwerk) -> im Zweifel respektieren
        if info.get("pid") is not None and not _pid_alive(info.get("pid")):
            return True
        try:
            return (time.time() - self.path.stat().st_mtime) >= self.stale_s
        except OSError:
            return False

    def acquire(self) -> bool:
        t0 = time.time()
        while True:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            except FileExistsError:
                info = read_run_lock(self.path)
                if self._is_stale(info):
                    log(f"Cache-Sperre {self.path.name} ist eine Karteileiche (PID {info.get('pid') if info else '?'}) — wird übernommen.")
                    try:
                        self.path.unlink()
                    except OSError:
                        pass
                    continue
                if (time.time() - t0) >= self.timeout_s:
                    self.waited_s = time.time() - t0
                    log(f"Warnung: Cache-Sperre {self.path.name} blieb {self.timeout_s:.1f} s belegt "
                        f"(PID {info.get('pid') if info else '?'}) — fahre ohne Sperre fort.")
                    return False
                time.sleep(self.poll_s)
                continue
            except OSError:
                # Kein Schreibrecht im Cache-Ordner: dann eben ohne Sperre (nie hart scheitern).
                return False
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._payload(), fh, ensure_ascii=False)
            self.acquired = True
            self.waited_s = time.time() - t0
            return True

    def release(self) -> None:
        if not self.acquired:
            return
        self.acquired = False
        try:
            self.path.unlink()
        except OSError:
            return

    def __enter__(self) -> "CacheLock":
        self.acquire()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.release()


def make_isolated_env(work_base: Path, extra: Optional[Dict[str, str]] = None,
                      home_dir: Optional[Path] = None) -> Dict[str, str]:
    """Umgebung für Godot/Chromium/dotnet mit eigenem HOME.

    `home_dir` sollte der **Lauf-eigene** Ordner sein (`run_…/isolated_home`): teilen sich zwei
    gleichzeitige Läufe im selben `--work-dir` ein HOME, schreiben beide in dieselbe
    Godot-Editor-Konfiguration und dieselben Caches — das führt zu kaputten Einstellungen und
    sporadischen Fehlern (v1.4.18).
    """
    env = os.environ.copy()
    home = Path(home_dir) if home_dir else work_base / "isolated_home"
    for sub in ("", ".config", ".local/share", ".cache"):
        p = (Path(str(home) + "/" + sub)) if sub else home
        p.mkdir(parents=True, exist_ok=True)
    env["HOME"] = str(home)
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    env["XDG_DATA_HOME"] = str(home / ".local/share")
    env["XDG_CACHE_HOME"] = str(home / ".cache")
    tmp_io = work_base / "tmp_io"
    tmp_io.mkdir(parents=True, exist_ok=True)
    env["TMPDIR"] = str(tmp_io)
    env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    env.pop("DISPLAY", None)
    if extra:
        env.update(extra)
    return env


def find_symlink_loops(root: Path, max_report: int = 3) -> List[str]:
    """Findet Symlinks, die auf sich selbst/einen übergeordneten Ordner zeigen.

    shutil.copytree(symlinks=False) folgt solchen Links und läuft in eine tiefe Rekursion
    (bricht irgendwann mit einer riesigen Fehlermeldung ab). Besser vorher klar melden.
    """
    loops: List[str] = []
    root_res = root.resolve()
    for p in root_res.rglob("*"):
        try:
            if not p.is_symlink():
                continue
            target = p.resolve()
        except Exception:
            # Kaputter Link (Ziel existiert nicht) — copytree scheitert daran nicht zwingend.
            continue
        if target == root_res or root_res in target.parents or target == p.parent.resolve():
            loops.append(f"{p.relative_to(root_res)} -> {target}")
            if len(loops) >= max_report:
                break
    return loops


COPY_FREE_SPACE_HEADROOM = 0.85  # eine Projektkopie darf höchstens 85 % des freien Platzes belegen


def entry_copy_skip_reason(path: Path) -> str:
    """Warum darf dieser Eintrag nicht in die isolierte Kopie? Leerer String = mitkopieren.

    Hintergrund (v1.4.11): `shutil.copytree` bricht bei FIFOs, Sockets, kaputten Symlinks und
    unlesbaren Dateien **komplett** ab — und ein Symlink auf `/dev/zero` füllt beim Kopieren die
    ganze Platte (hier live: ENOSPC nach mehreren GB). Solche Einträge werden deshalb übersprungen
    und im Bericht genannt, statt den ganzen Lauf zu kills.
    """
    name = path.name
    try:
        st = os.lstat(path)
    except OSError as e:
        return f"{name}: nicht lesbar ({e.strerror or e})"
    mode = st.st_mode
    if stat.S_ISLNK(mode):
        try:
            target = path.resolve(strict=True)
        except (OSError, RuntimeError):
            return f"{name}: kaputter Symlink (Ziel existiert nicht)"
        try:
            tst = os.stat(target)
        except OSError:
            return f"{name}: Symlink zeigt ins Leere"
        if stat.S_ISDIR(tst.st_mode):
            return ""
        if not stat.S_ISREG(tst.st_mode):
            return f"{name}: Symlink zeigt auf eine Sonderdatei ({target}) — würde die Kopie unbegrenzt aufblähen"
        if not os.access(target, os.R_OK):
            return f"{name}: Symlink-Ziel nicht lesbar"
        return ""
    if stat.S_ISDIR(mode):
        return ""
    if not stat.S_ISREG(mode):
        if stat.S_ISFIFO(mode):
            kind = "FIFO/Pipe"
        elif stat.S_ISSOCK(mode):
            kind = "Unix-Socket"
        elif stat.S_ISBLK(mode) or stat.S_ISCHR(mode):
            kind = "Gerätedatei"
        else:
            kind = "Sonderdatei"
        return f"{name}: {kind} wird nicht kopiert"
    if not os.access(path, os.R_OK):
        return f"{name}: nicht lesbar (Dateirechte)"
    return ""


def _tree_size_bytes(root: Path, limit_bytes: int) -> int:
    """Summe der Dateigrößen, die wirklich kopiert würden (ignoriert, was `_ignore` weglässt)."""
    total = 0
    for dirpath, dirnames, filenames in os.walk(root):
        # `.git` & Co. landen nicht in der Kopie und dürfen den Platz-Check nicht verfälschen.
        dirnames[:] = [d for d in dirnames if d not in COPY_IGNORE_DIRS
                       and not d.startswith(".game_sight") and not d.startswith("game_sight_out")]
        for fn in filenames:
            try:
                st = os.lstat(Path(dirpath) / fn)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                total += max(0, st.st_size)
            if total > limit_bytes:
                return total
    return total


def original_tree_fingerprint(root: Path, out_dir: Optional[Path] = None,
                              max_files: int = 200_000) -> Dict[str, Any]:
    """Fingerabdruck eines Projektordners für den Nachweis „Original unverändert“ (v1.4.36).

    Zählt Dateien/Bytes und hasht die sortierte Liste `(relativer Pfad, Größe, mtime_ns)`. Das
    erkennt Hinzufügen, Löschen, Ersetzen und Änderungen; es ist bewusst **kein** Inhalts-Hash
    (der wäre bei großen Projekten zu teuer). `.git` und der eigene Ausgabeordner bleiben außen vor.
    Leere Verzeichnisse zählen nicht mit (sie erscheinen nur über ihre Dateien) — im Bericht steht
    deshalb „Dateien“, nicht „Einträge“.
    """
    root = Path(root)
    out_abs = Path(out_dir).resolve() if out_dir else None
    files = 0
    total = 0
    truncated = False
    h = hashlib.sha256()
    try:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            d = Path(dirpath)
            keep = []
            for name in sorted(dirnames):
                sub = d / name
                if name == ".git":
                    continue
                try:
                    if out_abs is not None and sub.resolve() == out_abs:
                        continue
                except Exception:
                    pass
                keep.append(name)
            dirnames[:] = keep
            for name in sorted(filenames):
                f = d / name
                try:
                    st = f.lstat()
                except Exception:
                    continue
                try:
                    rel = f.relative_to(root).as_posix()
                except Exception:
                    rel = str(f)
                files += 1
                total += int(st.st_size)
                h.update(f"{rel}\0{st.st_size}\0{st.st_mtime_ns}\n".encode("utf-8", "replace"))
                if files >= max_files:
                    truncated = True
                    break
            if truncated:
                break
    except Exception as e:  # pragma: no cover - exotische Dateisysteme
        return {"files": files, "bytes": total, "sha256": "", "error": f"{type(e).__name__}: {e}"}
    return {"files": files, "bytes": total, "sha256": h.hexdigest(), "truncated": truncated}


def _n_files(n: Any) -> str:
    """1 Datei / 2 Dateien — kleine Sache, aber im Bericht liest es sich sonst falsch."""
    try:
        return f"{int(n)} Datei" if int(n) == 1 else f"{int(n)} Dateien"
    except Exception:
        return "? Dateien"


def _mb(n: Any) -> str:
    try:
        return f"{float(n) / (1024 ** 2):.1f} MB"
    except Exception:
        return "? MB"


def original_untouched_note(src_info: Dict[str, Any]) -> str:
    """Sagt, was der Bericht über das Original behaupten darf — mit oder ohne Beleg (v1.4.36).

    Vorher stand `original_untouched: True` fest im Code und der Bericht behauptete „wurde nicht
    verändert“, ohne dass irgendetwas geprüft wurde.
    """
    before = src_info.get("original_fingerprint_before")
    after = src_info.get("original_fingerprint_after")
    if not src_info.get("original_path"):
        return ""
    if before and after:
        inside_out = src_info.get("output_inside_project") or ""
        scope = ""
        if inside_out:
            scope = (f" Der Ausgabeordner `{inside_out}` liegt **innerhalb** des Projekts und zählt "
                     f"absichtlich nicht mit — die Bilder und Berichte darin sind neue Dateien in deinem "
                     f"Projektordner, die dieser Vergleich nicht bewertet.")
        # v1.4.60: Bei mehr als 200 000 Dateien bricht der Fingerabdruck ab (`truncated`) — der Vergleich
        # deckte dann nur den Anfang. Vorher stand trotzdem „nicht verändert … geprüft: N Dateien“.
        _trunc = bool(before.get("truncated") or after.get("truncated"))
        _trunc_txt = (" **Aber:** der Fingerabdruck ist bei 200 000 Dateien abgebrochen — nur dieser Teil "
                      "wurde verglichen, der Rest deines Projekts **nicht**." if _trunc else "")
        if src_info.get("original_untouched") is True and not _trunc:
            return (f"Dein Originalprojekt wurde **nicht** verändert (geprüft: Fingerabdruck vor und "
                    f"nach dem Lauf identisch — {_n_files(after.get('files'))}, {_mb(after.get('bytes'))})."
                    f"{scope}")
        if src_info.get("original_untouched") is True and _trunc:
            return (f"Der **verglichene Teil** deines Originalprojekts ist unverändert (Fingerabdruck der "
                    f"ersten {_n_files(after.get('files'))}, {_mb(after.get('bytes'))} vor und nach dem Lauf "
                    f"identisch).{_trunc_txt}{scope}")
        extra = src_info.get("original_change_hint") or ""
        return (f"**Achtung:** Dein Originalprojekt hat sich **während** des Laufs geändert "
                f"({before.get('files')} -> {after.get('files')} Dateien, "
                f"{_mb(before.get('bytes'))} -> {_mb(after.get('bytes'))}). "
                f"{extra or 'Game Sight arbeitet ausschließlich auf der Kopie — die Änderung kam von außen (Editor, Build, git).'} "
                f"Bitte prüfen, ob das erwartet war.")
    return ("Dein Originalprojekt wurde nicht verändert (Game Sight arbeitet ausschließlich auf einer "
            "Kopie; kein Fingerabdruck-Vergleich möglich).")


def verify_original_untouched(src_info: Dict[str, Any], out_dir: Optional[Path] = None,
                              work_base: Optional[Path] = None) -> Optional[str]:
    """Misst das Original nach dem Lauf und setzt `original_untouched` ehrlich (v1.4.36).

    Rückgabe: Warnung für den Bericht, wenn sich das Original während des Laufs geändert hat.
    """
    before = src_info.get("original_fingerprint_before")
    path = src_info.get("original_path")
    if not before or not path:
        return None
    try:
        after = original_tree_fingerprint(Path(str(path)), out_dir)
    except Exception as e:  # pragma: no cover - defensiv
        src_info["original_fingerprint_error"] = f"{type(e).__name__}: {e}"
        return None
    src_info["original_fingerprint_after"] = after
    # v1.4.38: liegt der Ausgabeordner im Projekt, gilt „unverändert“ nur für den Rest — das muss
    # im Bericht stehen, sonst liest sich die Aussage weiter reichend als der Beleg.
    try:
        if out_dir is not None:
            out_res = Path(str(out_dir)).resolve()
            path_res = Path(str(path)).resolve()
            if out_res == path_res or path_res in out_res.parents:
                src_info["output_inside_project"] = str(out_res)
    except Exception:
        pass
    same = (before.get("sha256") == after.get("sha256")
            and before.get("files") == after.get("files")
            and before.get("bytes") == after.get("bytes"))
    src_info["original_untouched"] = bool(same)
    if same:
        return None
    try:
        if work_base is not None and Path(str(work_base)).resolve().is_relative_to(Path(str(path)).resolve()):
            src_info["original_change_hint"] = ("Hinweis: dein --work-dir liegt INNERHALB des Projektordners — "
                                                "die Änderungen dort stammen von Game Sight selbst und sind erwartet.")
    except Exception:
        pass
    return (f"Original unverändert? NEIN — der Ordner {path} hat sich während des Laufs geändert "
            f"({before.get('files')} -> {after.get('files')} Dateien, "
            f"{_mb(before.get('bytes'))} -> {_mb(after.get('bytes'))}). Game Sight arbeitet nur auf "
            f"einer Kopie, die Änderung kam also von außen.")


def copy_project_to(src_dir: Path, dst_dir: Path, out_dir: Optional[Path] = None) -> List[str]:
    """Kopiert das Projekt isoliert. Gibt Hinweise zu übersprungenen Einträgen zurück (leer = alles kopiert)."""
    if dst_dir.exists():
        shutil.rmtree(dst_dir)
    loops = find_symlink_loops(src_dir)
    if loops:
        raise RuntimeError(
            "Das Projekt enthält Symlink-Schleifen (zeigen auf sich selbst oder einen übergeordneten Ordner): "
            + "; ".join(loops)
            + ". Bitte diese Links vor dem Sichtungslauf entfernen (Game Sight kopiert das Projekt, um es zu isolieren)."
        )
    src_real = src_dir.resolve()
    dst_real = dst_dir.resolve()
    out_real = out_dir.resolve() if out_dir else None

    warnings: List[str] = []

    def _ignore(d: str, names: List[str]) -> List[str]:
        skip = []
        for n in names:
            raw = Path(d) / n
            reason = entry_copy_skip_reason(raw)
            if reason:
                skip.append(n)
                try:
                    rel = raw.relative_to(src_dir).as_posix()
                except ValueError:
                    rel = str(raw)
                warnings.append(f"{rel}: {reason.split(': ', 1)[-1]}")
                continue
            full = raw.resolve()
            if n in COPY_IGNORE_DIRS or n.startswith(".game_sight") or n.startswith("game_sight_out"):
                skip.append(n)
            elif out_real is not None and (full == out_real or out_real in full.parents):
                # Nie einen Ausgabeordner, der *unter* dem Kopierten liegt, mitkopieren:
                if full.parent == src_real or full in [src_real / n]:
                    skip.append(n)
                elif str(full).startswith(str(src_real) + os.sep):
                    # Ein Unterordner des zu kopierenden Quellordners (z. B. game_sight_out) -> überspringen
                    skip.append(n)
            elif full == dst_real:
                skip.append(n)
        return skip

    # Platz-Check vor dem Kopieren: ein übergroßes Projekt soll sauber abbrechen,
    # statt mitten im Kopieren die Platte zu füllen (halbe Kopie, ENOSPC).
    try:
        free = shutil.disk_usage(dst_dir.parent).free
    except OSError:
        free = 0
    if free:
        budget = int(max(0, free - ZIP_FREE_SPACE_RESERVE) * COPY_FREE_SPACE_HEADROOM)
        needed = _tree_size_bytes(src_dir, budget)
        if needed > budget:
            raise ValueError(
                f"Das Projekt ist {_human_gb(needed)} groß, aber es sind nur {_human_gb(budget)} "
                f"kopierbar (freier Platz − {_human_gb(ZIP_FREE_SPACE_RESERVE)} Reserve, davon "
                f"{COPY_FREE_SPACE_HEADROOM:.0%}) — Abbruch, bevor die Platte volläuft. "
                f"Bitte Platz schaffen oder mit --work-dir auf ein größeres Laufwerk ausweichen."
            )

    shutil.copytree(src_dir, dst_dir, ignore=_ignore, symlinks=False)
    # Wichtig: copytree/copy2 übernimmt auch Dateirechte. Ein schreibgeschütztes Quellprojekt
    # (z. B. read-only gemountetes Checkout oder chmod 444) machte damit auch die KOPIE
    # schreibgeschützt -> Godot-Import und Probe-Autoload scheiterten mit rc=2.
    _make_writable(dst_dir)
    return warnings


def _make_writable(root: Path) -> None:
    """Gibt der isolierten Kopie Schreibrechte für den aktuellen Nutzer (Original bleibt unberührt)."""
    for dirpath, dirnames, filenames in os.walk(root):
        d = Path(dirpath)
        try:
            d.chmod(d.stat().st_mode | 0o700)
        except Exception:
            pass
        for fn in filenames:
            f = d / fn
            try:
                if not f.is_symlink():
                    f.chmod(f.stat().st_mode | 0o200)
            except Exception:
                continue


MAX_ZIP_ENTRIES = 200_000
MAX_ZIP_TOTAL_BYTES = 8 * 1024 ** 3  # 8 GB entpackt
ZIP_FREE_SPACE_HEADROOM = 0.7  # höchstens 70 % des freien Platzes für ein entpacktes ZIP belegen
ZIP_FREE_SPACE_RESERVE = 200 * 1024 ** 2  # diese Reserve bleibt beim Entpacken immer frei
ZIP_FREE_CHECK_EVERY = 16 * 1024 ** 2  # alle 16 MB wird der freie Platz erneut geprüft


def zip_extract_budget(dest_dir: Path, max_total_bytes: Optional[int] = None) -> int:
    """Wieviel Bytes dürfen entpackt werden? Absolute Grenze **und** Anteil am freien Platz.

    Die absolute Grenze allein reicht nicht: auf einer Maschine mit 3 GB freiem Platz füllt ein
    ZIP, das 4 GB entpackt, mitten im Entpacken die Platte (halbe Bäume, ENOSPC). Deshalb gilt
    zusätzlich: `(freier Platz − Reserve) × ZIP_FREE_SPACE_HEADROOM`, nie über die absolute Grenze.
    """
    cap = MAX_ZIP_TOTAL_BYTES if max_total_bytes is None else int(max_total_bytes)
    try:
        free = shutil.disk_usage(dest_dir).free
    except OSError:
        return cap
    usable = max(0, free - ZIP_FREE_SPACE_RESERVE)
    return int(min(cap, usable * ZIP_FREE_SPACE_HEADROOM))


def _human_gb(num_bytes: float) -> str:
    """Menschenlesbare Größe — auch für winzige Werte (ein Testbudget von 10 Byte darf nicht „0.0 MB“ heißen)."""
    if num_bytes >= 1024 ** 3:
        return f"{num_bytes / 1024 ** 3:.1f} GB"
    if num_bytes >= 1024 ** 2:
        return f"{num_bytes / 1024 ** 2:.1f} MB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{int(num_bytes)} Byte"


def _apply_zip_mode(target: Path, info: "zipfile.ZipInfo") -> None:
    """Ausführbar-Bit u. a. aus dem ZIP übernehmen — `extractall` machte das nicht (POSIX only, defensiv)."""
    if os.name == "nt":
        return
    try:
        mode = (info.external_attr >> 16) & 0o777
        if mode and mode & 0o111:
            target.chmod(target.stat().st_mode | mode)
    except OSError:
        return


def safe_extract_zip(zip_path: Path, dest_dir: Path, max_total_bytes: Optional[int] = None) -> None:
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_res = dest_dir.resolve()
    try:
        _safe_extract_zip_into(zip_path, dest_dir, dest_res, max_total_bytes)
    except ValueError:
        # Auch bei einer Ablehnung *vor* dem Entpacken bleibt kein leerer Zielordner zurück.
        shutil.rmtree(dest_dir, ignore_errors=True)
        raise


def _safe_extract_zip_into(zip_path: Path, dest_dir: Path, dest_res: Path,
                           max_total_bytes: Optional[int] = None) -> None:
    try:
        zf_handle = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as e:
        raise ValueError(f"Das ist keine gültige ZIP-Datei: {zip_path} ({e})") from e
    with zf_handle as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError(f"ZIP enthält zu viele Einträge ({len(infos)} > {MAX_ZIP_ENTRIES}) — Abbruch (Schutz vor Zip-Bomben).")
        total = sum(max(0, i.file_size) for i in infos)
        if total > MAX_ZIP_TOTAL_BYTES:
            raise ValueError(f"ZIP ist entpackt zu groß ({total / 1024 ** 3:.1f} GB > {MAX_ZIP_TOTAL_BYTES / 1024 ** 3:.0f} GB) — Abbruch.")
        budget = zip_extract_budget(dest_dir, max_total_bytes)
        if total > budget:
            raise ValueError(
                f"ZIP ist entpackt {_human_gb(total)}, aber es sind nur {_human_gb(budget)} "
                f"verfügbar (freier Platz − {_human_gb(ZIP_FREE_SPACE_RESERVE)} Reserve, davon "
                f"{ZIP_FREE_SPACE_HEADROOM:.0%}, bzw. Schutzgrenze) — Abbruch, bevor die Platte "
                f"volläuft. Bitte Platz schaffen und erneut versuchen."
            )
        for info in infos:
            if "\\" in info.filename:
                # Unter Windows würde "..\..\x" ausbrechen; unter Linux entstehen nur kaputte Dateinamen.
                raise ValueError(f"Unsicherer Pfad im ZIP (Backslash-Pfad verhindert): {info.filename}")
            mp = (dest_dir / info.filename).resolve()
            if mp != dest_res and dest_res not in mp.parents:
                raise ValueError(f"Unsicherer Pfad im ZIP (Zip-Slip verhindert): {info.filename}")
        # Selbst entpacken statt extractall(): so wird die *echte* Byte-Zahl laufend geprüft
        # (ein ZIP-Header darf über die Größe lügen) und ein halber Baum wieder entfernt.
        written = 0
        # Der Header darf über die Größe lügen — deshalb zählt die *echte* Byte-Zahl und der
        # freie Platz wird während des Entpackens erneut geprüft (parallele Schreiber!).
        next_free_check = ZIP_FREE_CHECK_EVERY
        try:
            for info in infos:
                target = dest_dir / info.filename
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as dst:
                    while True:
                        chunk = src.read(1024 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        dst.write(chunk)
                        if written >= next_free_check:
                            next_free_check = written + ZIP_FREE_CHECK_EVERY
                            free_now = shutil.disk_usage(dest_dir).free
                            if free_now < ZIP_FREE_SPACE_RESERVE:
                                raise ValueError(
                                    f"Beim Entpacken sind nur noch {_human_gb(free_now)} frei "
                                    f"(Reserve {_human_gb(ZIP_FREE_SPACE_RESERVE)}) — Abbruch mitten im "
                                    f"Entpacken, halb entpackter Ordner wurde entfernt. Bitte Platz schaffen."
                                )
                _apply_zip_mode(target, info)
        except ValueError:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise
        except zipfile.BadZipFile as e:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise ValueError(f"ZIP ist beschädigt (CRC/Struktur): {zip_path} ({e})") from e
        except OSError as e:
            shutil.rmtree(dest_dir, ignore_errors=True)
            raise ValueError(f"ZIP konnte nicht entpackt werden ({e}) — halb entpackter Ordner wurde entfernt.") from e
    files_written = [p for p in dest_dir.rglob("*") if p.is_file()]
    if not files_written:
        raise ValueError(f"ZIP enthält keine Dateien (nur Ordner/leer): {zip_path}")


def find_project_godots(root: Path, max_depth: int = 5, extra_skip: Optional[List[Path]] = None) -> List[Path]:
    found: List[Path] = []
    skip_res = [p.resolve() for p in (extra_skip or [])]
    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        p = Path(dirpath)
        depth = len(p.relative_to(root).parts)
        keep = []
        for dn in dirnames:
            if dn in SEARCH_SKIP_DIRS or dn.startswith("game_sight_"):
                continue
            if depth + 1 > max_depth:
                continue
            cres = (p / dn).resolve()
            if any(cres == sr or sr in cres.parents for sr in skip_res):
                continue
            keep.append(dn)
        dirnames[:] = keep
        if "project.godot" in filenames:
            found.append(p / "project.godot")
    return sorted(set(found), key=lambda p: (len(p.relative_to(root).parts), str(p)))


def find_web_roots(root: Path, max_depth: int = 4, extra_skip: Optional[List[Path]] = None) -> List[Path]:
    found: List[Path] = []
    skip_names = SEARCH_SKIP_DIRS | {"dist", "build"}
    skip_res = [p.resolve() for p in (extra_skip or [])]
    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        p = Path(dirpath)
        depth = len(p.relative_to(root).parts)
        keep = []
        for dn in dirnames:
            if dn in skip_names or dn.startswith("game_sight"):
                continue
            if depth + 1 > max_depth:
                continue
            cres = (p / dn).resolve()
            if any(cres == sr or sr in cres.parents for sr in skip_res):
                continue
            keep.append(dn)
        dirnames[:] = keep
        if "index.html" in filenames or "package.json" in filenames:
            found.append(p)
    return sorted(set(found), key=lambda p: (len(p.relative_to(root).parts), str(p)))


# ============================================================================
# Quelle auflösen (immer auf Kopie arbeiten!)
# ============================================================================

def note_copy_warnings(warns: List[str], src_info: Dict[str, Any]) -> None:
    """Macht übersprungene Kopier-Einträge sichtbar (Konsole + Bericht)."""
    if not warns:
        return
    for w in warns[:10]:
        log(f"Kopie-Hinweis: übersprungen — {w}")
    if len(warns) > 10:
        log(f"Kopie-Hinweis: … und {len(warns) - 10} weitere übersprungene Einträge (siehe Bericht).")
    src_info["copy_skipped_entries"] = warns[:50]


def prepare_source(args: argparse.Namespace, run_dir: Path, out_dir: Path,
                   copy_source: bool = True) -> Tuple[Path, Dict[str, Any]]:
    """Löst die Quelle auf und liefert den Pfad, auf dem gearbeitet wird.

    copy_source=False (nur --dry-run): lokale Projekte werden NICHT kopiert, sondern nur gelesen —
    das spart bei großen Repos Zeit/Platz und ist für eine reine Startbarkeitsprüfung ausreichend.
    Für --repo/--zip wird weiterhin geklont/entpackt (dort gibt es kein Original im Workspace).
    """
    src_info: Dict[str, Any] = {}
    # WICHTIG: Nur out_dir ausschließen — run_dir ist unser eigener Arbeits-Elternordner, in dem 'repo_clone'/'unpacked' liegen!
    skip_list = [out_dir]

    if args.repo:
        rarg = args.repo.strip()
        url = f"https://github.com/{rarg}.git" if re.match(r"^[\w.-]+/[\w.-]+$", rarg) else rarg
        clone_dir = run_dir / "repo_clone"
        clone_dir.mkdir(parents=True, exist_ok=True)
        redact = None
        token, token_source = resolve_github_token(args)
        register_secret(token)  # damit er nirgends in Bericht/Logs auftaucht
        # Auch Zugangsdaten in der URL selbst (https://user:token@github.com/...) neutralisieren
        safe_url = mask_url_credentials(url)   # registriert das Passwort, die echte URL bleibt für git
        if safe_url != url:
            log(f"Hinweis: Die Repo-URL enthält Zugangsdaten — in Berichten/Logs erscheint nur {safe_url}. "
                f"Besser: GITHUB_TOKEN als Umgebungsvariable nutzen (dann taucht nichts in 'ps' auf).")
        cmd = ["git", "clone", "--depth", "1"]
        if args.ref:
            cmd += ["--branch", args.ref]
        cmd += ["--", url, str(clone_dir)]
        # Das Token wird NICHT als Kommandozeilen-Argument übergeben (waere via `ps` fuer andere
        # Nutzer sichtbar), sondern ueber GIT_CONFIG_*-Umgebungsvariablen an genau diesen git-Prozess.
        git_env = dict(os.environ)
        if token and "github.com" in url and not args.no_token:
            redact = token
            git_env["GIT_CONFIG_COUNT"] = "1"
            git_env["GIT_CONFIG_KEY_0"] = "http.https://github.com/.extraheader"
            git_env["GIT_CONFIG_VALUE_0"] = f"AUTHORIZATION: bearer {token}"
        log(f"Klone Repository {url} (ref={args.ref or 'Default'}, Token: {token_source}) ...")
        rc, out, err, to = run_proc(cmd, cwd=run_dir, env=git_env, timeout_s=240,
                                    log_file=out_dir / "logs" / "git_clone.log", redact=redact)
        if rc != 0:
            raise RuntimeError(f"git clone fehlgeschlagen (rc={rc}, timeout={to}): {err[-400:]}\nLog: {out_dir/'logs'/'git_clone.log'}")
        godots = find_project_godots(clone_dir, max_depth=6, extra_skip=skip_list)
        webs = find_web_roots(clone_dir, max_depth=5, extra_skip=skip_list) if args.engine in ("auto", "web") else []
        chosen = None
        if args.project:
            sub_p = (clone_dir / args.project).resolve()
            if sub_p != clone_dir.resolve() and clone_dir.resolve() not in sub_p.parents:
                raise RuntimeError(f"--project '{args.project}' liegt außerhalb des geklonten Repos (Pfad-Escape verhindert).")
            if not sub_p.exists():
                raise RuntimeError(f"Im Repo gibt es den Unterordner --project '{args.project}' nicht. Vorhandene Godot-Projekte (relativ): {[str(g.parent.relative_to(clone_dir)) for g in godots[:20]]}")
            chosen = sub_p
            log(f"Nutze gezielt Unterordner '{args.project}' im geklonten Repo.")
        elif args.engine == "godot":
            chosen = godots[0].parent if godots else clone_dir
        elif args.engine == "web":
            chosen = webs[0] if webs else clone_dir
        else:
            if godots:
                chosen = godots[0].parent
            elif webs:
                chosen = webs[0]
            else:
                chosen = clone_dir
        iso = run_dir / "isolated_copy"
        note_copy_warnings(copy_project_to(chosen, iso, out_dir=out_dir), src_info)
        src_info.update({
            # v1.4.29: NUR die entschärfte Adresse landet in Bericht/JSON. Vorher stand hier die
            # rohe URL samt Token — unmaskiert in `--json-summary` (stdout), `report.json`,
            # Markdown-Bericht und im `--repo`-Hinweis zur Reproduktion.
            "source_type": "repo", "repo_url": strip_url_credentials(url), "ref": args.ref or "default",
            "used_subdir_in_repo": str(chosen.relative_to(clone_dir)),
            "other_projects_in_source": [str(g.parent.relative_to(clone_dir)) for g in godots if g.parent != chosen][:10],
        })
        return iso, src_info

    if args.zip:
        zspec = args.zip.strip()
        zip_url_used = ""
        if re.match(r"^(https?|file)://", zspec, re.IGNORECASE):
            zp = run_dir / "downloaded_source.zip"
            mask_url_credentials(zspec)  # registriert Zugangsdaten -> log() entschärft sie
            log(f"Lade ZIP per URL nach {zp} (auf Festplatte, nicht in den Modellkontext): {zspec} ...")
            download_file(zspec, zp, timeout_s=300)
            zip_url_used = zspec
        else:
            zp = Path(zspec).expanduser().resolve()
            if not zp.exists():
                raise RuntimeError(f"ZIP nicht gefunden: {zp}")
        zread = zp
        if not zipfile.is_zipfile(zp):
            raw = zp.read_bytes().strip()
            try:
                dec = base64.b64decode(raw, validate=False)
            except Exception as e:
                raise RuntimeError(f"{zp} ist weder ZIP noch Base64-ZIP: {e}")
            if not dec.startswith(b"PK"):
                raise RuntimeError(f"{zp} enthält keine gültigen ZIP-Daten.")
            zread = run_dir / "decoded.zip"
            zread.write_bytes(dec)
        extract_dir = run_dir / "unpacked"
        safe_extract_zip(zread, extract_dir)
        godots = find_project_godots(extract_dir, max_depth=8, extra_skip=skip_list)
        webs = find_web_roots(extract_dir, max_depth=6, extra_skip=skip_list) if args.engine in ("auto", "web") else []
        chosen = extract_dir
        if args.project:
            # Erlaube --project relativ zum ZIP-Inhalt oder relativ zu einer Top-Level-Hülle (z. B. game-main/sub):
            direct = (extract_dir / args.project).resolve()
            matches = [p for p in [direct] if p.exists()]
            if not matches:
                for cand in extract_dir.iterdir():
                    if cand.is_dir() and (cand / args.project).exists():
                        matches.append((cand / args.project).resolve())
                        break
            if not matches:
                raise RuntimeError(f"Unterordner --project '{args.project}' nicht im entpackten ZIP gefunden. Gefundene Godot-Projekte (relativ zur Entpackung): {[str(g.parent.relative_to(extract_dir)) for g in godots[:20]]}")
            chosen = matches[0]
        elif args.engine == "godot" and godots:
            chosen = godots[0].parent
        elif args.engine == "web" and webs:
            chosen = webs[0]
        elif args.engine == "auto":
            if godots:
                chosen = godots[0].parent
            elif webs:
                chosen = webs[0]
        iso = run_dir / "isolated_copy"
        note_copy_warnings(copy_project_to(chosen, iso, out_dir=out_dir), src_info)
        src_info.update({
            "source_type": "zip", "zip": strip_url_credentials(zip_url_used) or str(zp),
            "used_subdir_in_zip": str(chosen.relative_to(extract_dir)),
            "other_projects_in_zip": [str(g.parent.relative_to(extract_dir)) for g in godots if g.parent != chosen][:10],
        })
        return iso, src_info

    if args.project:
        p = Path(args.project).expanduser().resolve()
        if not p.exists():
            raise RuntimeError(f"--project Pfad existiert nicht: {p}")
        if p.is_file():
            p = p.parent
        if not (p / "project.godot").exists() and not (p / "index.html").exists() and not (p / "package.json").exists():
            if args.engine in ("auto", "godot"):
                subs = find_project_godots(p, max_depth=4, extra_skip=skip_list)
                if subs:
                    log(f"In {p} liegt kein direktes Projekt -> nutze Unterordner {subs[0].parent}")
                    p = subs[0].parent
            if args.engine in ("auto", "web") and not (p / "project.godot").exists():
                wsubs = find_web_roots(p, max_depth=3, extra_skip=skip_list)
                if wsubs and not (p / "project.godot").exists():
                    log(f"Nutze Web-Projekt im Unterordner {wsubs[0]}")
                    p = wsubs[0]
        if not copy_source:
            src_info.update({"source_type": "local_project", "original_path": str(p),
                             "copy_skipped": True})
            # v1.4.36: auch der Dry-Run misst statt zu behaupten (er liest direkt im Original).
            src_info["original_fingerprint_before"] = original_tree_fingerprint(p, out_dir)
            src_info["original_untouched"] = True
            return p, src_info
        iso = run_dir / "isolated_copy"
        # v1.4.36: Fingerabdruck VOR dem Kopieren — damit „Original unverändert“ belegbar ist.
        src_info["original_fingerprint_before"] = original_tree_fingerprint(p, out_dir)
        note_copy_warnings(copy_project_to(p, iso, out_dir=out_dir), src_info)
        src_info.update({"source_type": "local_project", "original_path": str(p)})
        return iso, src_info

    # Automatische Suche in cwd und Workspace (/home/user)
    search_roots = [Path.cwd().resolve()]
    ws = workspace_search_root()
    if ws is not None and ws.exists() and ws.resolve() not in search_roots \
            and not getattr(args, "no_home_search", False):
        search_roots.append(ws.resolve())
    script_dir = Path(__file__).resolve().parent
    # WICHTIG: Liegt das Spiel im selben Ordner wie see_game.py (häufig: Tool liegt im Spiel-Repo-Root),
    # darf dieser Ordner NICHT pauschal von der Auto-Suche ausgeschlossen werden.
    script_dir_is_project = any((script_dir / n).exists() for n in ("project.godot", "index.html", "package.json"))
    skip_auto = skip_list + ([] if script_dir_is_project else [script_dir])
    godots: List[Path] = []
    webs: List[Path] = []
    for sr in search_roots:
        for g in find_project_godots(sr, max_depth=5, extra_skip=skip_auto):
            godots.append(g)
        if args.engine in ("auto", "web"):
            for w in find_web_roots(sr, max_depth=4, extra_skip=skip_auto):
                # Unsere eigenen galerie.html-Beispiele fallen hier nicht an (Suche nur nach index.html/package.json).
                webs.append(w)
    godots = sorted(set(godots), key=lambda p: (0 if str(p.parent).startswith(str(Path.cwd().resolve())) else 1, len(p.parts), str(p)))
    webs = sorted(set(webs), key=lambda p: (0 if str(p).startswith(str(Path.cwd().resolve())) else 1, len(p.parts), str(p)))

    chosen: Optional[Path] = None
    if args.engine == "godot" and godots:
        chosen = godots[0].parent
    elif args.engine == "web" and webs:
        chosen = webs[0]
    elif args.engine == "auto":
        if godots:
            chosen = godots[0].parent
        elif webs:
            chosen = webs[0]
    if chosen is None:
        raise RuntimeError(
            "Kein Spiel im Workspace gefunden! Bitte gib an: --project <Ordner>, --repo https://github.com/OWNER/REPO "
            "oder --zip <datei.zip> (oder starte den Befehl im Ordner des Spiels). "
            f"Gesucht in: {', '.join(str(s) for s in search_roots)}"
        )
    if not copy_source:
        src_info.update({"source_type": "auto_discovered", "found_at": str(chosen),
                         "copy_skipped": True})
        src_info["original_fingerprint_before"] = original_tree_fingerprint(chosen, out_dir)
        src_info["original_untouched"] = True
        return chosen, src_info
    iso = run_dir / "isolated_copy"
    src_info["original_fingerprint_before"] = original_tree_fingerprint(chosen, out_dir)
    note_copy_warnings(copy_project_to(chosen, iso, out_dir=out_dir), src_info)
    src_info.update({
        "source_type": "auto_discovered", "found_at": str(chosen),
        "other_projects_found": [str(g.parent) for g in godots if g.parent != chosen][:10],
        "other_web_projects_found": [str(w) for w in webs if w != chosen][:10],
    })
    log(f"Auto-gefundenes Spiel: {chosen} (wird auf Kopie unter {iso} ausgeführt)")
    return iso, src_info


# ============================================================================
# Godot-Hilfen: Metadaten, Version, Import, Szenenliste
# ============================================================================

def parse_project_godot(pg_path: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "name": pg_path.parent.name,
        "main_scene": "",
        "features": [],
        "minor_version": None,
        "rendering_method": "forward_plus",
        "vp_width": 1280,
        "vp_height": 720,
        "low_processor_mode": False,
        "has_csharp": False,
        "autoload_count": 0,
    }
    try:
        text = pg_path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return info
    section = ""
    raw_lines = text.splitlines()
    # project.godot erlaubt mehrzeilige Arrays, z. B.
    #   config/features=PackedStringArray("4.7",
    #       "GL Compatibility")
    # -> offene Klammern zusammenziehen, bevor zeilenweise geparst wird.
    merged_lines: List[str] = []
    pending = ""
    for raw in raw_lines:
        cand = (pending + " " + raw.strip()) if pending else raw
        if pending or ("(" in cand and cand.count("(") > cand.count(")")):
            if cand.count("(") > cand.count(")"):
                pending = cand + " "
                continue
            pending = ""
            merged_lines.append(cand)
            continue
        merged_lines.append(cand)
    if pending:
        merged_lines.append(pending)
    for raw in merged_lines:
        line = raw.strip()
        if not line or line.startswith(";") or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip()
        if section == "application":
            if k == "config/name" and len(v) >= 2 and v.startswith('"') and v.endswith('"'):
                info["name"] = v[1:-1]
            elif k == "run/main_scene" and len(v) >= 2 and v.startswith('"') and v.endswith('"'):
                info["main_scene"] = v[1:-1]
            elif k == "run/low_processor_mode":
                info["low_processor_mode"] = v == "true"
            if k == "config/features":
                feats = re.findall(r'"([^"]+)"', v)
                info["features"] = feats
                if any("C#" in f or f == "dotnet" for f in feats):
                    info["has_csharp"] = True
                for f in feats:
                    m = re.fullmatch(r"(\d+\.\d+)(?:\.\d+)?", f)
                    if m:
                        info["minor_version"] = m.group(1)
                        break
        elif section == "rendering" and k.startswith("renderer/rendering_method") and ".mobile" not in k:
            info["rendering_method"] = v.strip('"')
        elif section == "display":
            if k == "window/size/viewport_width" and v.isdigit():
                info["vp_width"] = int(v)
            elif k == "window/size/viewport_height" and v.isdigit():
                info["vp_height"] = int(v)
        elif section == "autoload":
            info["autoload_count"] += 1
    if list(pg_path.parent.glob("*.csproj")):
        info["has_csharp"] = True
    return info


def resolve_godot_tag(minor: Optional[str], explicit_ver: Optional[str]) -> str:
    if explicit_ver:
        v = explicit_ver.strip()
        if v.endswith("-stable"):
            return v
        if re.fullmatch(r"\d+\.\d+\.\d+", v):
            return f"{v}-stable"
        if re.fullmatch(r"\d+\.\d+", v):
            minor = v
        else:
            return v
    if not minor:
        return DEFAULT_GODOT_TAG
    fallback = VERIFIED_FALLBACK_TAGS.get(minor, "")
    # git ls-remote nutzt NICHT api.github.com (umgeht das 60/h-Limit):
    try:
        rc, out, _, _ = run_proc(
            ["git", "ls-remote", "--tags", "--refs", "https://github.com/godotengine/godot"],
            cwd=Path("/var/tmp") if Path("/var/tmp").exists() else None,
            timeout_s=20,
        )
        if rc == 0:
            pat = re.compile(rf"refs/tags/({re.escape(minor)}(?:\.\d+)?)-stable$")
            tags = []
            for ln in out.splitlines():
                m = pat.search(ln)
                if m:
                    tv = m.group(1)
                    tags.append((tuple(int(x) for x in tv.split(".")), tv))
            if tags:
                return f"{max(tags, key=lambda x: x[0])[1]}-stable"
    except Exception:
        pass
    return fallback or DEFAULT_GODOT_TAG


def cached_binary_integrity(bin_path: Path) -> Tuple[str, bool]:
    """Liest den Prüfsummen-Nachweis einer Cache-Binary und sagt ehrlich, was er belegt (v1.4.35).

    Vorher genügte `--check` die **Existenz** von `.verified_sha512.json` für die Aussage
    „SHA-512 verifiziert“ — auch dann, wenn darin `"checksum": "unverified:keine Prüfsumme in
    SHA512-SUMS.txt"` stand. Damit behauptete der Health-Check eine Integritätsprüfung, die nie
    stattgefunden hat (nachweisbar mit einem Cache-Ordner und einer Datei mit diesem Inhalt).

    Rückgabe: (Text für die Anzeige, ist_wirklich_verifiziert).
    """
    meta = Path(bin_path).parent / ".verified_sha512.json"
    if not meta.is_file():
        return "ohne Prüfsummen-Nachweis", False
    try:
        data = json.loads(meta.read_text(encoding="utf-8", errors="replace"))
        state = str(data.get("checksum") or "")
    except Exception as e:
        return f"Prüfsummen-Nachweis unlesbar ({type(e).__name__})", False
    if state.startswith("verified:"):
        return "SHA-512 verifiziert", True
    if state.startswith("unverified:"):
        reason = state.split(":", 1)[1].strip() or "Grund unbekannt"
        return f"SHA-512 NICHT verifiziert ({reason})", False
    if not state:
        return "Prüfsummen-Nachweis ohne Prüfsumme", False
    return f"SHA-512 NICHT verifiziert (unerwarteter Nachweis: {state[:40]})", False


def godot_cache_dir(work_base: Path, create: bool = True) -> Tuple[Path, bool]:
    """Wählt den Cache-Ordner für den Godot-Download (v1.4.35).

    Rückgabe: (Ordner, ist_ausweich_temp). Vorher fiel die Wahl still auf `mkdtemp()` zurück, wenn
    kein Kandidat genug Platz hatte — der Download landete dann womöglich im kleinen RAM-`tmpfs`,
    ohne dass irgendwo stand, dass der Wunschordner verworfen wurde.
    """
    for cd in (Path(work_base) / "godot_cache", Path.home() / ".cache" / "game_sight" / "godot"):
        try:
            if create:
                cd.resolve()
                cd.mkdir(parents=True, exist_ok=True)
                if shutil.disk_usage(cd).free / (1024 ** 3) >= 1.2:
                    return cd, False
            else:
                # Nur nachsehen (kein mkdir in --check): ein noch nicht existierender Cache-Ordner
                # ist in Ordnung, wenn der nächste vorhandene Ordner genug Platz hat (v1.4.38).
                probe = nearest_existing_dir(cd)
                if probe is None:
                    continue
                if shutil.disk_usage(probe).free / (1024 ** 3) >= 1.2:
                    return cd, False
        except Exception:
            continue
    if not create:
        # v1.4.38: eine Auskunft legt nichts an — nur den geplanten Ausweichordner nennen.
        return Path(tempfile.gettempdir()) / "godot_cache_<pid>", True
    tmp = Path(tempfile.mkdtemp(prefix="godot_cache_"))
    return tmp, True


def fetch_release_sums(tag: str, dest: Path) -> Dict[str, str]:
    """Lädt die offizielle SHA512-SUMS.txt einer Godot-Release (klein) und parst sie.

    Rückgabe: {"dateiname.zip": "<sha512-hex>"}. Leer, wenn die Release keine Prüfsummen hat
    oder der Download scheitert (dann wird nur gewarnt, nicht abgebrochen).
    """
    url = f"https://github.com/godotengine/godot/releases/download/{tag}/SHA512-SUMS.txt"
    tmp = dest.with_suffix(".sums.txt")
    sums: Dict[str, str] = {}
    try:
        download_file(url, tmp, timeout_s=60)
        for line in tmp.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) >= 2 and len(parts[0]) == 128:
                sums[parts[-1].lstrip("*")] = parts[0].lower()
    except Exception:
        sums = {}
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass
    return sums


def sha512_of(path: Path) -> str:
    h = hashlib.sha512()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_download_checksum(zip_path: Path, sums: Dict[str, str]) -> str:
    """Prüft die SHA-512 des Downloads gegen die offizielle Release-Prüfsummenliste.

    Rückgabe: "verified:<sha512>" | "unverified:<grund>". Bei Abweichung: Datei löschen + RuntimeError.
    """
    expected = (sums.get(zip_path.name) or "").strip().lower()
    if not expected:
        return "unverified:keine Prüfsumme in SHA512-SUMS.txt"
    actual = sha512_of(zip_path)
    if actual.lower() != expected:
        try:
            zip_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise RuntimeError(
            f"Prüfsummen-Fehler für {zip_path.name}: erwartet {expected[:16]}…, erhalten {actual[:16]}… — "
            "Download verworfen (möglicher Manipulations-/Übertragungsfehler)."
        )
    return f"verified:{actual}"


def download_file(url: str, dest: Path, timeout_s: float = 180) -> None:
    """Lädt `url` nach `dest` — erst in eine `.part`-Datei, dann atomar umbenennen.

    Warum: zwei gleichzeitige Läufe (oder ein abgebrochener Download) schrieben bisher direkt in die
    Zieldatei. Die halbfertige ZIP-Datei sah danach wie ein gültiger Cache-Eintrag aus (v1.4.19).
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(f"{dest.name}.part{os.getpid()}")
    try:
        curl = shutil.which("curl")
        if curl:
            rc, out, err, to = run_proc([curl, "-fSL", "--retry", "2", url, "-o", str(part)], timeout_s=timeout_s)
            if rc == 0 and part.exists() and part.stat().st_size > 1024:
                os.replace(part, dest)
                return
            raise RuntimeError(f"Download fehlgeschlagen für {url} (curl rc={rc}, timeout={to}): {err[-300:]}")
        req = urllib.request.Request(url, headers={"User-Agent": "GameSight/1.0"})
        with urllib.request.urlopen(req, timeout=timeout_s) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f)
        if part.stat().st_size <= 1024:
            raise RuntimeError(f"Download zu klein für {url} ({part.stat().st_size} Bytes)")
        os.replace(part, dest)
    finally:
        if part.exists():
            try:
                part.unlink()
            except OSError:
                pass


def unpack_zip_atomic(zf_path: Path, dest_dir: Path) -> None:
    """Entpackt ein ZIP sicher (Zip-Slip-Schutz) in einen Temp-Ordner und ersetzt dann `dest_dir`.

    Ein paralleler Lauf sieht so **nie** einen halb gefüllten Ordner: entweder der alte Stand oder
    der vollständige neue.
    """
    zf_path = Path(zf_path)
    dest_dir = Path(dest_dir)
    staging = dest_dir.with_name(f".tmp_{dest_dir.name}_{os.getpid()}_{int(time.time() * 1000)}")
    try:
        staging.mkdir(parents=True, exist_ok=False)
        with zipfile.ZipFile(zf_path) as z:
            root = staging.resolve()
            for info in z.infolist():
                mp = (staging / info.filename).resolve()
                if mp != root and root not in mp.parents:
                    raise RuntimeError(f"Unsicherer Pfad im Godot-Archiv: {info.filename}")
            z.extractall(staging)
        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        os.replace(staging, dest_dir)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def explicit_godot_problem(explicit: Optional[str]) -> Optional[str]:
    """Prüft eine ausdrücklich gewählte Godot-Binary (--godot-bin oder GODOT_BIN, v1.4.33).

    Vorher galt `Path(explicit).exists()` schon als Beweis: ein **Ordner** oder eine Datei ohne
    x-Bit kam bis in den Startversuch durch — der Lauf brach dann mit einem nackten
    `[Errno 13] Permission denied: '…'` ab, ohne den Schalter zu nennen, während `--dry-run`
    vorher „kein Problem" gemeldet hatte. Ein **nicht vorhandenes** `GODOT_BIN` wurde dagegen
    still ignoriert und die Binary aus PATH/Cache/Download genommen.
    """
    if not explicit:
        return None
    p = Path(explicit).expanduser()
    if not p.exists():
        return f"zeigt auf eine nicht vorhandene Datei: {explicit}"
    if p.is_dir():
        return f"zeigt auf einen Ordner, nicht auf eine ausführbare Datei: {explicit}"
    if not os.access(str(p), os.X_OK):
        return f"ist nicht ausführbar (x-Bit fehlt): {explicit}"
    return None


def explicit_godot_binary(args: argparse.Namespace) -> Tuple[Optional[str], str, Optional[str]]:
    """Liefert (brauchbarer Pfad oder None, Quelle, Problem) für --godot-bin bzw. GODOT_BIN."""
    cli = getattr(args, "godot_bin", None)
    if cli:
        problem = explicit_godot_problem(cli)
        return (None if problem else str(cli), "--godot-bin", problem)
    env = (os.environ.get("GODOT_BIN", "") or "").strip()
    if env:
        problem = explicit_godot_problem(env)
        return (None if problem else env, "GODOT_BIN", problem)
    return None, "", None


def ensure_godot_binary(args: argparse.Namespace, minor: Optional[str], work_base: Path, mono: bool = False) -> Tuple[str, str]:
    tag = resolve_godot_tag(minor, args.godot_version)
    explicit_path, explicit_src, explicit_problem = explicit_godot_binary(args)
    if explicit_problem:
        # Vorher wurde ein falscher --godot-bin still ignoriert (und ein falsches GODOT_BIN sogar
        # ohne jede Meldung) — stattdessen lief dann eine andere Binary aus PATH/Cache/Download.
        raise RuntimeError(
            f"{explicit_src} {explicit_problem} "
            f"(Tipp: Pfad prüfen oder {explicit_src} weglassen, dann lädt Game Sight die passende Version selbst)."
        )
    explicit = explicit_path
    if explicit and Path(explicit).expanduser().exists():
        if not mono:
            return str(Path(explicit).expanduser().resolve()), f"explizit angegeben (Projekt-Minor: {minor or 'unbekannt'}, Wunsch-Tag: {tag})"
        rc_e, out_e, err_e, _ = run_proc([str(Path(explicit).expanduser().resolve()), "--version"], timeout_s=20)
        ver_e = ((out_e or "") + (err_e or "")).strip()
        if ".mono" in ver_e.lower():
            return str(Path(explicit).expanduser().resolve()), f"explizit angegeben, Mono-fähig ({ver_e.splitlines()[0] if ver_e else ''})"
        if args.godot_bin:
            return str(Path(explicit).expanduser().resolve()), f"explizit per --godot-bin angegeben, aber --version ohne .mono ({ver_e.splitlines()[0] if ver_e else ''})"
        log(f"Hinweis: Env GODOT_BIN ({explicit}) ist keine Mono/.NET-Build ({ver_e.splitlines()[0] if ver_e else '?'}). Für C#-Projekt wird die .NET-Mono-Variante genutzt.")
    # Vorhandenes godot im PATH (wenn Version grob passt und kein .NET-Zwang besteht)
    if not mono:
        for cand in ("godot", "godot4"):
            p = shutil.which(cand)
            if p:
                rc, out, err, _ = run_proc([p, "--version"], timeout_s=15)
                vs = (out + " " + err).strip().splitlines()[0] if (out + err).strip() else ""
                if minor is None or minor in vs:
                    return p, f"im PATH gefunden ({vs})"
    # Cache auf echter Festplatte (nicht im tmpfs /tmp, das oft nur 1 GB hat):
    cache_dir, cache_is_temp = godot_cache_dir(work_base)
    if cache_is_temp:
        log(f"WARNUNG: kein Godot-Cache-Ordner mit >= 1,2 GB freiem Platz gefunden "
            f"({work_base / 'godot_cache'}, ~/.cache/game_sight/godot) — der Download "
            f"({tag}) landet in einem temporären Ausweichordner: {cache_dir}. "
            f"Bei zu wenig Platz bricht der Download ab; Abhilfe: --work-dir auf ein größeres Laufwerk.")

    # Wichtig (live per HTTP 206 verifiziert am 20.12.2026):
    # - Standard-ZIP auf GitHub heißt: Godot_v<tag>_linux.x86_64.zip (Binary ebenso flach im Archiv-Root)
    # - Mono-ZIP heißt:                Godot_v<tag>_mono_linux_x86_64.zip  <-- UNTERSCORES in linux_x86_64!
    #   Darin liegt Ordner "Godot_v<tag>_mono_linux_x86_64/" mit Binary "Godot_v<tag>_mono_linux.x86_64" (Punkt!)
    #   und Geschwisterordner "GodotSharp/" (muss neben der Binary bleiben!).
    if mono:
        zip_base = f"Godot_v{tag}_mono_linux_x86_64"
        inner_bin_name = f"Godot_v{tag}_mono_linux.x86_64"
    else:
        zip_base = f"Godot_v{tag}_linux.x86_64"
        inner_bin_name = zip_base

    bin_dir = cache_dir / (tag + ("_mono" if mono else ""))
    cand_paths = [
        bin_dir / zip_base / inner_bin_name,
        bin_dir / inner_bin_name,
        cache_dir / tag / (inner_bin_name if mono else "") if mono else cache_dir / tag / inner_bin_name,
    ]
    # Auch bisherigen Standard-Cache (cache_dir/tag/inner_bin_name) mitprüfen:
    for extra_p in [cache_dir / tag / inner_bin_name, cache_dir / tag / zip_base / inner_bin_name]:
        if extra_p not in cand_paths:
            cand_paths.append(extra_p)
    for cand_bin in cand_paths:
        if cand_bin.exists() and cand_bin.is_file():
            if mono and not (cand_bin.parent / "GodotSharp").is_dir():
                continue
            return str(cand_bin), f"Cache ({tag}{'_mono (.NET)' if mono else ''})"

    # Gemeinsamer Cache: nur **ein** Lauf lädt/entpackt gleichzeitig (v1.4.19). Vorher konnte ein
    # zweiter Lauf den Ordner dem ersten unter den Füßen wegräumen (`rmtree` vor dem Entpacken).
    zip_url = f"https://github.com/godotengine/godot/releases/download/{tag}/{zip_base}.zip"
    zf_path = cache_dir / f"{zip_base}.zip"
    lock = CacheLock(cache_dir / f".{tag}{'_mono' if mono else ''}.cache.lock")
    lock.acquire()
    try:
        # Doppelprüfung: ein paralleler Lauf kann den Cache in der Wartezeit fertig gefüllt haben.
        for cand_bin in cand_paths:
            if cand_bin.exists() and cand_bin.is_file() and (not mono or (cand_bin.parent / "GodotSharp").is_dir()):
                log(f"Godot {tag} war nach dem Warten auf einen parallelen Lauf bereits im Cache "
                    f"({lock.waited_s:.1f} s Wartezeit).")
                return str(cand_bin), f"Cache ({tag}{'_mono (.NET)' if mono else ''}), parallel gefüllt"
        log(f"Lade Godot {tag}{' (.NET/Mono)' if mono else ''} von GitHub herunter (Cache: {cache_dir}) ...")
        download_file(zip_url, zf_path, timeout_s=300)
        # Supply-Chain-Schutz: Download gegen die offizielle SHA512-SUMS.txt der Release prüfen.
        # (Die Prüfsummenliste selbst wird ebenfalls über HTTPS geladen — Restrisiko bleibt, ist aber
        # deutlich kleiner als ein ungeprüftes Binary, und erkennt CDN-/Proxy-Manipulationen.)
        sums = fetch_release_sums(tag, zf_path)
        checksum_state = verify_download_checksum(zf_path, sums)
        if checksum_state.startswith("verified"):
            log(f"Godot-Download per SHA-512 verifiziert ({zf_path.name}).")
        else:
            log(f"HINWEIS: Godot-Download NICHT verifizierbar ({checksum_state.split(':', 1)[1]}).")
        unpack_zip_atomic(zf_path, bin_dir)
        try:
            zf_path.unlink()
        except Exception:
            pass
        exe_path = None
        for p in cand_paths[:2] + [bin_dir / zip_base / inner_bin_name, bin_dir / inner_bin_name]:
            if p.exists() and p.is_file():
                exe_path = p
                break
        if exe_path is None:
            for p in bin_dir.rglob(inner_bin_name):
                if p.is_file() and (not mono or (p.parent / "GodotSharp").is_dir()):
                    exe_path = p
                    break
        if exe_path is None:
            raise RuntimeError(f"Keine Godot-Binary ({inner_bin_name}) nach dem Entpacken in {bin_dir} gefunden.")
        exe_path.chmod(0o755)
        try:
            (bin_dir / ".verified_sha512.json").write_text(
                json.dumps({"file": zf_path.name, "checksum": checksum_state, "tag": tag,
                            "sums_source": "SHA512-SUMS.txt der GitHub-Release"}, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass
        suffix = " (SHA-512 verifiziert)" if checksum_state.startswith("verified") else " (ohne Prüfsumme!)"
        return str(exe_path), f"heruntergeladen von GitHub Releases ({tag}{' Mono/.NET' if mono else ''}){suffix}"
    finally:
        lock.release()


def ensure_dotnet_sdk(args: argparse.Namespace, work_base: Path,
                      home_dir: Optional[Path] = None) -> Tuple[str, Dict[str, str], str]:
    """
    Liefert (dotnet_binary, extra_env, hinweis). Bevorzugt vorhandenes System-dotnet,
    sonst gecachtes SDK unter work_base/dotnet_sdk, sonst Installation ohne Root nach dort
    via offizielles dotnet-install.sh (kein globaler Paketmanager nötig!).
    """
    denv_common: Dict[str, str] = {
        "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
        "DOTNET_NOLOGO": "1",
        "MSBUILDDISABLENODEREUSE": "1",
    }
    cli_home = work_base / "dotnet_cli_home"
    nuget_cache = work_base / "nuget_cache"
    for d in (cli_home, nuget_cache, work_base / "tmp_io"):
        d.mkdir(parents=True, exist_ok=True)
    denv_common["DOTNET_CLI_HOME"] = str(cli_home)
    denv_common["NUGET_PACKAGES"] = str(nuget_cache)
    denv_common["TMPDIR"] = str(work_base / "tmp_io")

    def wrap(found_exe: str, root_dir: Optional[Path], note: str) -> Tuple[str, Dict[str, str], str]:
        e = dict(denv_common)
        if root_dir is not None:
            e["DOTNET_ROOT"] = str(root_dir)
            e["PATH"] = str(root_dir) + os.pathsep + os.environ.get("PATH", "")
        return found_exe, e, note

    w = shutil.which("dotnet")
    if w:
        rc, out, err, _ = run_proc([w, "--version"], timeout_s=20)
        if rc == 0:
            ver = (out + " " + err).strip().splitlines()[0] if (out + err).strip() else "?"
            rroot = Path(w).resolve().parent
            return wrap(w, rroot, f"System-dotnet im PATH ({ver}) gefunden")
    # Rootless-Cache unter work_base:
    cached_root = work_base / "dotnet_sdk"
    cached_exe = cached_root / "dotnet"
    if cached_exe.exists() and cached_exe.is_file():
        rc, out, err, _ = run_proc([str(cached_exe), "--version"], timeout_s=25)
        if rc == 0:
            ver = (out + " " + err).strip().splitlines()[0]
            return wrap(str(cached_exe), cached_root, f"Rootless .NET SDK aus Cache ({ver}, {cached_root})")

    if getattr(args, "no_dotnet_install", False):
        return "", dict(denv_common), "dotnet nicht im PATH und Auto-Installation durch --no-dotnet-install deaktiviert."

    channel = "8.0"
    # Offiziell: Godot 4.8+ benötigt .NET 10 oder höher (c_sharp_basics.html)
    ver_guess = str(getattr(args, "godot_version", "") or "")
    if channel == "8.0" and any(x in ver_guess for x in ("4.8", "4.9")):
        channel = "10.0"

    script_path = work_base / "dotnet-install.sh"
    for url in ("https://dot.net/v1/dotnet-install.sh", "https://builds.dotnet.microsoft.com/dotnet/scripts/v1/dotnet-install.sh"):
        try:
            download_file(url, script_path, timeout_s=60)
            head_txt = script_path.read_text(encoding="utf-8", errors="replace")[:400]
            if "dotnet-install" in head_txt and script_path.stat().st_size > 10000:
                break
        except Exception:
            continue
    if not script_path.exists():
        return "", dict(denv_common), "Konnte dotnet-install.sh nicht von Microsoft laden."

    bash_bin = shutil.which("bash") or "/bin/bash"
    env_install = make_isolated_env(work_base, denv_common, home_dir=home_dir)
    # Gemeinsamer SDK-Cache: zwei Läufe dürfen nicht gleichzeitig in denselben Ordner installieren
    # (dotnet-install.sh schreibt hunderte Dateien; ein zweiter Lauf sähe ein halbes SDK, v1.4.19).
    lock = CacheLock(work_base / ".dotnet_sdk.cache.lock")
    lock.acquire()
    try:
        if cached_exe.exists() and cached_exe.is_file():
            rc_c, out_c, err_c, _ = run_proc([str(cached_exe), "--version"], timeout_s=25, env=env_install)
            if rc_c == 0:
                ver_c = (out_c + " " + err_c).strip().splitlines()[0]
                return wrap(str(cached_exe), cached_root,
                            f"Rootless .NET SDK aus Cache ({ver_c}, parallel installiert, {cached_root})")
        log(f"Installiere .NET SDK ({channel}) rootless nach {cached_root} (Download ca. 200 MB, nur bei C#-Projekten ohne dotnet) ...")
        rc, out, err, to = run_proc(
            [bash_bin, str(script_path), "--channel", channel, "--install-dir", str(cached_root)],
            cwd=work_base, env=env_install, timeout_s=420, log_file=work_base / "dotnet_install.log",
        )
    finally:
        lock.release()
    if rc != 0 or not cached_exe.exists():
        tail = (out + "\n" + err)[-500:]
        return "", dict(denv_common), f"Rootless .NET SDK Installation schlug fehl (rc={rc}, timeout={to}): {tail}"
    rc2, out2, err2, _ = run_proc([str(cached_exe), "--version"], timeout_s=30, env=env_install)
    if rc2 != 0:
        return "", dict(denv_common), f"Frisch installiertes dotnet meldet Fehler bei --version (rc={rc2}): {(out2 + err2)[-300:]}"
    ver = (out2 + " " + err2).strip().splitlines()[0]
    return wrap(str(cached_exe), cached_root, f"Rootless .NET SDK ({ver}) automatisch nach {cached_root} installiert")


def _cs_sanitize_project_name(raw: str) -> str:
    """Exakt nach Godots modules/mono/utils/path_utils.cpp (get_csharp_project_name)."""
    invalid = [":", "*", "?", '"', "<", ">", "|", "/", "\\", ";", "'", "=", ","]
    nm = (raw or "").strip()
    for c in invalid:
        nm = nm.replace(c, "-")
    return nm or "UnnamedProject"


def prepare_csharp_on_copy(iso: Path, godot_ver_str: str, pg: Dict[str, Any]) -> Tuple[Path, str, List[str]]:
    """
    Bereitet .csproj und project.godot [dotnet] project/assembly_name AUSSCHLIESSLICH in iso vor.
    Hintergrund (aus offiziellem Godot-Quelltext modules/mono/utils/path_utils.cpp Z.232ff):
    Hat project.godot keinen dotnet/project/assembly_name, sucht Godot die DLL nach
    application/config/name! Das muss zur Assembly der .csproj passen.
    """
    notes: List[str] = []
    csprojs = sorted([p for p in iso.iterdir() if p.is_file() and p.suffix == ".csproj"])
    mver = re.search(r"(\d+\.\d+\.\d+)", godot_ver_str or "")
    sdk_ver = mver.group(1) if mver else f"{pg.get('minor_version') or '4.7'}.0"
    minor_parts = str(pg.get("minor_version") or "4.7").split(".")
    major_i = int(minor_parts[0]) if minor_parts[0].isdigit() else 4
    minor_i = int(minor_parts[1]) if len(minor_parts) > 1 and minor_parts[1].isdigit() else 7
    tfm = "net8.0" if (major_i, minor_i) < (4, 8) else "net10.0"

    if not csprojs:
        asm_base = _cs_sanitize_project_name(str(pg.get("name") or iso.name))
        csproj = iso / f"{asm_base}.csproj"
        csproj.write_text(
            f'<Project Sdk="Godot.NET.Sdk/{sdk_ver}">\n'
            f'  <PropertyGroup>\n'
            f'    <TargetFramework>{tfm}</TargetFramework>\n'
            f'    <EnableDynamicLoading>true</EnableDynamicLoading>\n'
            f'  </PropertyGroup>\n'
            f'</Project>\n',
            encoding="utf-8",
        )
        csprojs = [csproj]
        notes.append(
            f"Im Projekt lag keine .csproj im Wurzelordner — Game Sight hat auf der isolierten Kopie eine Ersatz-Datei `{csproj.name}` "
            f"(Godot.NET.Sdk {sdk_ver}, TargetFramework {tfm}) angelegt. Original wurde nicht verändert."
        )
    csproj_path = csprojs[0]
    asm_name = csproj_path.stem
    try:
        ctext = csproj_path.read_text(encoding="utf-8", errors="replace")
        m_an = re.search(r"<AssemblyName>\s*([^<\s]+)\s*</AssemblyName>", ctext)
        if m_an:
            asm_name = m_an.group(1)
    except Exception:
        pass

    pg_file = iso / "project.godot"
    ptxt = pg_file.read_text(encoding="utf-8", errors="replace")
    new_line = f'project/assembly_name="{asm_name}"'
    if re.search(r"^\[dotnet\]\s*$", ptxt, re.M):
        # [dotnet]-Sektion vorhanden -> Wert in dieser Sektion ersetzen oder direkt nach [dotnet] eintragen
        msec = re.search(r"(?ms)^\[dotnet\]\s*\n(.*?)(?=^\[|\Z)", ptxt)
        if msec:
            sec_body = msec.group(1)
            if re.search(r"(?m)^project/assembly_name\s*=", sec_body):
                new_sec = re.sub(r"(?m)^project/assembly_name\s*=.*$", new_line, sec_body, count=1)
            else:
                new_sec = new_line + "\n" + sec_body
            ptxt = ptxt[:msec.start(1)] + new_sec + ptxt[msec.end(1):]
        else:
            ptxt = ptxt.rstrip() + "\n\n[dotnet]\n" + new_line + "\n"
    else:
        ptxt = ptxt.rstrip() + "\n\n[dotnet]\n" + new_line + "\n"
    pg_file.write_text(ptxt, encoding="utf-8")
    notes.append(f"Für Godot-Assembly-Laden in der Kopie festgelegt: [dotnet] project/assembly_name='{asm_name}' (passend zu {csproj_path.name}).")
    return csproj_path, asm_name, notes



def find_scenes_in_proj(proj: Path) -> List[str]:
    scenes: List[str] = []
    for dirpath, dirnames, filenames in os.walk(proj):
        p = Path(dirpath)
        rel_parts = [x for x in p.relative_to(proj).parts if x != "."]
        dirnames[:] = sorted(d for d in dirnames if d not in (".godot", ".git", "node_modules") and not d.startswith("_game_sight"))
        if rel_parts and rel_parts[0] in ("addons", "tests", "test"):
            continue
        for fn in filenames:
            if fn.endswith(".tscn"):
                rp = "/".join(rel_parts + [fn]) if rel_parts else fn
                scenes.append("res://" + rp)
    def score(s: str) -> Tuple[int, int, str]:
        sl = s.lower()
        stem = sl.rsplit("/", 1)[-1].replace(".tscn", "")
        tokens = re.split(r"[_\-.\s]+", stem)
        folder = sl.rsplit("/", 2)[-2] if "/" in sl else ""
        pri = 45
        # Echte Levels / Welten / Karten / Menüs haben höchste Priorität in der Stichprobe:
        if any(re.search(rf"(^|[_\-.]){k}", stem) or folder == k for k in ("level", "map", "world", "stage", "zone", "dungeon")):
            pri = 5
        elif any(re.search(rf"(^|[_\-.]){k}", stem) for k in ("menu", "title", "main", "game", "play", "intro", "hub", "lobby")) and not stem.startswith("player"):
            pri = 15
        # Einzelne Objekt-/Gegner-/Item-Prefabs lieber NACH Levels/Menüs anzeigen (ohne Level-Welt sind sie oft nur allein auf grauem Grund):
        elif any(t in ("player", "mob", "enemy", "enemies", "bullet", "projectile", "coin", "npc", "item", "pickup", "particle", "vfx", "sfx", "music", "musicplayer", "sound", "joystick", "touch", "virtual", "hud") for t in tokens) or stem in ("player", "mob", "bullet", "musicplayer"):
            pri = 80
        elif any(k in stem for k in ("shop", "inventory", "craft", "settings", "ui", "menu", "select")):
            pri = 28
        depth = len(sl.split("/"))
        return (pri, depth, s)
    return sorted(set(scenes), key=score)


# ============================================================================
# Eingebettete GDScript-Helfer
# ============================================================================

GODOT_PROBE_GD = r'''extends Node
# GameSight Probe — temporärer Autoload, nur in einer isolierten Projektkopie aktiv.

var _f: int = 0
var _t0: int = 0
var _out: String = "/var/tmp/game_sight_shots"
var _tag: String = "main"
var _mode: String = "main"

var _main_frames: Array = []
var _auto_click: bool = false
var _click_frame: int = 25
var _click_done: bool = false
var _next_in_frame: int = -1
var _in_step: int = 0
var _in_pre_scene: String = ""
var _in_pre_texts: String = ""
var _kind_clicked: Array = []

var _batch: Array = []
var _per_scene_frames: int = 26
var _per_scene_ms: int = 3500
var _b_idx: int = -1
var _b_state: String = "idle" # idle, waiting_load, shot_taken, load_failed
var _b_wait: int = 0
var _b_t0: int = 0
var _b_cur_path: String = ""

var _records: Array = []
var _pending_shots: int = 0
var _done_shots: int = 0
var _last_frame_sched: int = 10
var _max_ms: int = 60000
var _finishing: bool = false
var _fallback_scene: String = ""
var _batch_extras: Array = []
var _last_cam_note: String = ""
var _aabb: AABB = AABB()
var _has_aabb: bool = false

func _val(a: String) -> String:
	var i := a.find("=")
	return a.substr(i + 1) if i >= 0 else ""

func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	OS.set_low_processor_usage_mode(false)
	_t0 = Time.get_ticks_msec()
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--gs-out="):
			_out = _val(a)
		elif a.begins_with("--gs-tag="):
			_tag = _val(a)
		elif a.begins_with("--gs-mode="):
			_mode = _val(a)
		elif a.begins_with("--gs-frames="):
			for s in _val(a).split(",", false):
				if s.is_valid_int():
					_main_frames.append(int(s))
		elif a.begins_with("--gs-auto-click="):
			_auto_click = _val(a) == "1"
		elif a.begins_with("--gs-click-frame="):
			_click_frame = int(_val(a))
		elif a.begins_with("--gs-batch="):
			for p in _val(a).split(";", false):
				if p != "":
					_batch.append(p)
		elif a.begins_with("--gs-per-scene-frames="):
			_per_scene_frames = maxi(5, int(_val(a)))
		elif a.begins_with("--gs-per-scene-ms="):
			_per_scene_ms = maxi(200, int(_val(a)))
		elif a.begins_with("--gs-max-ms="):
			_max_ms = int(_val(a))
		elif a.begins_with("--gs-fallback-scene="):
			_fallback_scene = _val(a)
	_main_frames.sort()
	if _main_frames.size() > 0:
		_last_frame_sched = int(_main_frames[_main_frames.size() - 1])
	DirAccess.make_dir_recursive_absolute(_out)
	print("[GS-PROBE] ready mode=" + _mode + " frames=" + str(_main_frames) + " batch_count=" + str(_batch.size()))

func _process(_delta: float) -> void:
	if _finishing:
		return
	_f += 1
	if Time.get_ticks_msec() - _t0 > _max_ms:
		print("[GS-INFO] max_ms erreicht bei Frame " + str(_f) + ", Shots=" + str(_done_shots))
		if _done_shots == 0 and _mode == "main":
			_save_image("last_resort", _cur_scene_path(), "", true)
			_done_shots += 1
		_finish()
		return
	if _mode == "main":
		_process_main()
	else:
		_process_batch()

func _schedule_frame(fr: int) -> void:
	if not _main_frames.has(fr):
		_main_frames.append(fr)
	_main_frames.sort()
	_last_frame_sched = maxi(_last_frame_sched, fr)

func _ensure_shot_after_last_input(min_gap: int) -> void:
	var min_fr := _f + min_gap
	for fr in _main_frames:
		if int(fr) >= min_fr:
			return
	_schedule_frame(min_fr)

func _process_main() -> void:
	if _auto_click and not _click_done and _f >= _click_frame:
		_click_done = true
		_in_step = 1
		_in_pre_scene = _cur_scene_path()
		_in_pre_texts = JSON.stringify(_collect_ui_texts(get_tree().root))
		print("[GS-CLICK] Schritt 1: " + _stage_input(1))
		_next_in_frame = _f + 12
		_ensure_shot_after_last_input(12)
	elif _auto_click and _click_done and _in_step >= 1 and _in_step <= 3 and _next_in_frame > 0 and _f >= _next_in_frame:
		var now_txt := JSON.stringify(_collect_ui_texts(get_tree().root))
		if _cur_scene_path() != _in_pre_scene or now_txt != _in_pre_texts:
			print("[GS-INFO] Szene oder sichtbare Texte haben auf Eingabe bereits reagiert — keine weiteren Blind-Klicks.")
			_in_step = 99
			_next_in_frame = -1
		else:
			var next_stage: int = _in_step + 1
			_in_step = next_stage
			print("[GS-CLICK] Schritt " + str(next_stage) + ": " + _stage_input(next_stage))
			if next_stage < 3:
				_next_in_frame = _f + 12
				_ensure_shot_after_last_input(12)
			else:
				_next_in_frame = -1
				_ensure_shot_after_last_input(14)
	# Sichere Frame-Schüsse (mehrere Shots am selben Ziel-Frame zusammenfassen):
	while _main_frames.size() > 0 and _f >= int(_main_frames[0]):
		var fr := int(_main_frames.pop_front())
		_take_shot_async("f" + str(fr).pad_zeros(4), _cur_scene_path(), "")
	if _f == 8 and get_tree().current_scene == null and _fallback_scene != "":
		print("[GS-INFO] current_scene war null -> lade Fallback " + _fallback_scene)
		get_tree().change_scene_to_file(_fallback_scene)
		_last_frame_sched = maxi(_last_frame_sched, _f + 35)
		_main_frames.append(_f + 22)
		_main_frames.sort()
	if _main_frames.is_empty() and _f >= _last_frame_sched + 6 and _pending_shots == 0 and _done_shots >= 1:
		_finish()

func _process_batch() -> void:
	if _b_state == "idle":
		if _f >= 3:
			_next_batch()
		return
	if _b_state == "waiting_load":
		_b_wait += 1
		if _b_wait >= _per_scene_frames or (Time.get_ticks_msec() - _b_t0) >= _per_scene_ms:
			_last_cam_note = _ensure_batch_3d_camera()
			_take_shot_async("s" + str(_b_idx + 1).pad_zeros(2), _cur_scene_path(), _b_cur_path)
			_b_state = "shot_taken"
			_b_wait = 0
	elif _b_state == "shot_taken":
		_b_wait += 1
		if _b_wait >= 2 and _pending_shots == 0:
			_next_batch()
	elif _b_state == "load_failed":
		_b_wait += 1
		if _b_wait >= 3:
			_next_batch()

func _cleanup_extras() -> void:
	for n in _batch_extras:
		if is_instance_valid(n):
			(n as Node).queue_free()
	_batch_extras.clear()

func _collect_aabb_3d(n: Node) -> void:
	if n == null:
		return
	if n is VisualInstance3D:
		var vi := n as VisualInstance3D
		if vi.is_visible_in_tree() and not (vi is GPUParticles3D):
			var la := vi.get_aabb()
			if la.size.length() > 0.01 and la.size.length() < 100000.0:
				var gab: AABB = vi.global_transform * la
				if _has_aabb:
					_aabb = _aabb.merge(gab)
				else:
					_aabb = gab
					_has_aabb = true
	for ch in n.get_children():
		_collect_aabb_3d(ch)

func _ensure_batch_3d_camera() -> String:
	var vp := get_viewport()
	if vp.get_camera_3d() != null:
		return ""
	_aabb = AABB()
	_has_aabb = false
	var root_node: Node = get_tree().current_scene if get_tree().current_scene != null else get_tree().root
	_collect_aabb_3d(root_node)
	if not _has_aabb:
		return ""
	var center := _aabb.get_center()
	var ext := _aabb.size
	var maxd: float = maxf(maxf(ext.x, ext.y), ext.z)
	var dist: float = clampf(maxd * 1.15, 5.0, 500.0)
	var cam := Camera3D.new()
	cam.name = "GSBatchOverviewCam"
	cam.fov = 60.0
	cam.far = 6000.0
	cam.near = 0.05
	get_tree().root.add_child(cam)
	cam.global_position = center + Vector3(dist * 0.75, dist * 0.7, dist)
	if cam.global_position.distance_to(center) > 0.05:
		cam.look_at(center, Vector3.UP)
	cam.current = true
	_batch_extras.append(cam)
	# Licht hinzufügen, damit unbeleuchtete Mesh-Importe ohne Umgebungslicht nicht komplett schwarz sind:
	var sun := DirectionalLight3D.new()
	sun.name = "GSBatchOverviewLight"
	sun.light_energy = 1.0
	sun.rotation_degrees = Vector3(-55, 35, 0)
	get_tree().root.add_child(sun)
	_batch_extras.append(sun)
	return "Game Sight hat für dieses Bild temporär eine Übersichts-Camera3D + Licht ergänzt (die Szene allein hatte keine aktive Camera3D — im Spiel kommt sie evtl. vom Player)."

func _next_batch() -> void:
	_cleanup_extras()
	_last_cam_note = ""
	_b_idx += 1
	if _b_idx >= _batch.size():
		_finish()
		return
	_b_cur_path = str(_batch[_b_idx])
	_b_wait = 0
	_b_t0 = Time.get_ticks_msec()
	print("[GS-SCENE-MARK] " + _b_cur_path)
	var err := get_tree().change_scene_to_file(_b_cur_path)
	if err != OK:
		var emsg := error_string(err)
		print("[GS-SCENE-ERR] path=" + _b_cur_path + " err=" + str(err) + " (" + emsg + ")")
		_records.append({"requested_scene": _b_cur_path, "loaded": false, "error_code": err, "error_msg": emsg, "shot_file": "", "png_path": "", "ui_texts": [], "active_scene": _cur_scene_path()})
		_b_state = "load_failed"
		return
	_b_state = "waiting_load"

func _take_shot_async(label: String, cur_scene: String, requested: String) -> void:
	_pending_shots += 1
	_do_async_shot(label, cur_scene, requested)

func _do_async_shot(label: String, cur_scene: String, requested: String) -> void:
	await RenderingServer.frame_post_draw
	_save_image(label, cur_scene, requested, true)
	_pending_shots -= 1
	_done_shots += 1

func _save_image(label: String, cur_scene: String, requested: String, do_record: bool) -> void:
	var img: Image = null
	var vp := get_viewport()
	if vp != null and vp.get_texture() != null:
		img = vp.get_texture().get_image()
	var fname := _tag + "_" + label + ".png"
	var full := _out.path_join(fname)
	if img != null and not img.is_empty():
		img.save_png(full)
		print("[GS-SHOT] " + full)
	else:
		print("[GS-ERR] Viewport-Bild war leer bei " + label)
		full = ""
	if do_record:
		_records.append({
			"label": label,
			"tag": _tag,
			"frame": _f,
			"wall_ms": Time.get_ticks_msec() - _t0,
			"requested_scene": requested,
			"active_scene": cur_scene if cur_scene != "" else _cur_scene_path(),
			"shot_file": fname if full != "" else "",
			"png_path": full,
			"width": img.get_width() if img != null and not img.is_empty() else 0,
			"height": img.get_height() if img != null and not img.is_empty() else 0,
			"ui_texts": _collect_ui_texts(get_tree().root),
			"nodes_in_tree": _count_nodes(get_tree().root),
			"cam_note": _last_cam_note,
			"tree_paused": get_tree().paused,
		})

func _cur_scene_path() -> String:
	if get_tree().current_scene != null:
		return get_tree().current_scene.scene_file_path
	return "(keine current_scene)"

func _count_nodes(n: Node) -> int:
	var c := 1
	for ch in n.get_children():
		c += _count_nodes(ch)
		if c > 6000:
			return c
	return c

func _collect_ui_texts(n: Node) -> Array:
	var out: Array = []
	_collect_ui_rec(n, out)
	return out

func _collect_ui_rec(n: Node, out: Array) -> void:
	if out.size() >= 30:
		return
	if n is Control:
		var c := n as Control
		if not c.is_visible_in_tree():
			return
		if n is RichTextLabel:
			var t := (n as RichTextLabel).get_parsed_text().strip_edges()
			if t != "" and not out.has(t):
				out.append(t.substr(0, 100))
		elif "text" in n:
			var t2 := str(n.get("text")).strip_edges()
			if t2 != "" and not out.has(t2):
				out.append(t2.substr(0, 100))
	elif n is Label3D and n.is_visible_in_tree():
		var t3 := str(n.get("text")).strip_edges()
		if t3 != "" and not out.has(t3):
			out.append(t3.substr(0, 100))
	for ch in n.get_children():
		_collect_ui_rec(ch, out)
		if out.size() >= 30:
			return

func _all_buttons(n: Node, out: Array) -> void:
	if out.size() >= 80:
		return
	if n != self and n is BaseButton:
		var b := n as BaseButton
		if b.is_visible_in_tree() and not b.disabled and b.get_global_rect().size.x > 5.0 and b.get_global_rect().size.y > 5.0:
			out.append(b)
	for ch in n.get_children():
		_all_buttons(ch, out)

func _all_touch_buttons(n: Node, out: Array) -> void:
	if out.size() >= 60:
		return
	if n is TouchScreenButton:
		var ts := n as TouchScreenButton
		var is_dis: bool = false
		if "disabled" in ts:
			is_dis = bool(ts.get("disabled"))
		if ts.is_visible_in_tree() and not is_dis:
			out.append(ts)
	for ch in n.get_children():
		_all_touch_buttons(ch, out)

func _best_touch_button(ts_arr: Array) -> TouchScreenButton:
	if ts_arr.is_empty():
		return null
	var best: TouchScreenButton = ts_arr[0]
	var best_score: int = -1000
	var words := ["start", "play", "spielen", "starten", "los", "go", "begin", "touch", "ok"]
	for item in ts_arr:
		var t := item as TouchScreenButton
		var label := (str(t.get("action")) + " " + str(t.name)).to_lower()
		var sc := 0
		for w in words:
			if label.find(w) >= 0:
				sc += 100
		if sc > best_score:
			best_score = sc
			best = t
	return best

func _touch_click_desc_for(ts: TouchScreenButton) -> String:
	var pos: Vector2 = ts.global_position
	_do_touch_click(pos)
	return "TouchScreenButton '" + str(ts.name) + "' (TouchScreenButton, kein BaseButton!) an " + str(pos) + " per InputEventScreenTouch bedient"

func _stage_input(stage: int) -> String:
	var pause_info := " [ACHTUNG: SceneTree ist pausiert (get_tree().paused=true)!]" if get_tree().paused else ""
	var btns: Array = []
	_all_buttons(get_tree().root, btns)
	var tbs: Array = []
	_all_touch_buttons(get_tree().root, tbs)

	if stage == 1:
		if not btns.is_empty():
			var best: BaseButton = btns[0]
			var best_score: int = -1000
			var words := ["start", "play", "new game", "spielen", "starten", "los", "continue", "weiter", "retry", "restart", "begin", "beginnen"]
			for item in btns:
				var b := item as BaseButton
				var label := (str(b.get("text")) + " " + str(b.name)).to_lower()
				var sc := 0
				for w in words:
					if label.find(w) >= 0:
						sc += 100
				if sc > best_score:
					best_score = sc
					best = b
			var btn := best
			var pos := btn.get_global_rect().get_center()
			_kind_clicked.append("mouse_button")
			_do_mouse_click(pos)
			return "Button '" + str(btn.get("text") if "text" in btn else btn.name) + "' (Node '" + str(btn.name) + "') an " + str(pos) + " geklickt" + pause_info
		elif not tbs.is_empty():
			var tb := _best_touch_button(tbs)
			_kind_clicked.append("touch_button")
			return _touch_click_desc_for(tb) + pause_info
		else:
			_kind_clicked.append("mouse_center")
			var cpos: Vector2 = get_viewport().get_visible_rect().size * Vector2(0.5, 0.45)
			_do_mouse_click(cpos)
			return "Kein BaseButton und kein TouchScreenButton sichtbar -> Mausklick bei " + str(cpos) + " gesendet" + pause_info
	elif stage == 2:
		if not tbs.is_empty() and not _kind_clicked.has("touch_button") and not _kind_clicked.has("mouse_button"):
			_kind_clicked.append("touch_button")
			return _touch_click_desc_for(_best_touch_button(tbs)) + pause_info
		_kind_clicked.append("key_space")
		_do_key_press(KEY_SPACE)
		return "Keine sichtbare Reaktion auf Schritt 1 -> Leertaste (ui_accept, InputEventKey) gesendet" + pause_info
	else:
		_kind_clicked.append("key_enter")
		_do_key_press(KEY_ENTER)
		return "Weiterhin keine Szene/Textänderung -> ENTER-Taste (ui_accept, InputEventKey) gesendet" + pause_info

func _do_touch_click(pos: Vector2) -> void:
	var mm := InputEventMouseMotion.new()
	mm.position = pos
	mm.global_position = pos
	get_viewport().push_input(mm)
	var down := InputEventScreenTouch.new()
	down.index = 0
	down.pressed = true
	down.position = pos
	get_viewport().push_input(down)
	await get_tree().process_frame
	await get_tree().process_frame
	var up := InputEventScreenTouch.new()
	up.index = 0
	up.pressed = false
	up.position = pos
	get_viewport().push_input(up)

func _make_key_ev(kc: Key, pressed: bool) -> InputEventKey:
	var k := InputEventKey.new()
	k.keycode = kc
	k.physical_keycode = kc
	k.pressed = pressed
	k.echo = false
	return k

func _do_key_press(kc: Key) -> void:
	get_viewport().push_input(_make_key_ev(kc, true))
	await get_tree().process_frame
	await get_tree().process_frame
	get_viewport().push_input(_make_key_ev(kc, false))

func _do_mouse_click(pos: Vector2) -> void:
	var mm := InputEventMouseMotion.new()
	mm.position = pos
	mm.global_position = pos
	get_viewport().push_input(mm)
	var down := InputEventMouseButton.new()
	down.button_index = MOUSE_BUTTON_LEFT
	down.pressed = true
	down.position = pos
	down.global_position = pos
	get_viewport().push_input(down)
	await get_tree().process_frame
	await get_tree().process_frame
	var up := InputEventMouseButton.new()
	up.button_index = MOUSE_BUTTON_LEFT
	up.pressed = false
	up.position = pos
	up.global_position = pos
	get_viewport().push_input(up)

func _write_json(path: String, data: Array) -> void:
	var f := FileAccess.open(path, FileAccess.WRITE)
	if f != null:
		f.store_string(JSON.stringify(data, "  "))
		f.close()

func _finish() -> void:
	if _finishing:
		return
	_finishing = true
	_cleanup_extras()
	_write_json(_out.path_join(_tag + "_records.json"), _records)
	print("[GS-DONE] tag=" + _tag + " records=" + str(_records.size()) + " shots=" + str(_done_shots))
	get_tree().quit(0)
'''


GODOT_SHEET_GD = r'''extends SceneTree

func _initialize() -> void:
	var spec_path := ""
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--spec="):
			spec_path = a.substr(7)
	var f := FileAccess.open(spec_path, FileAccess.READ)
	if f == null:
		push_error("Spec fehlt: " + spec_path)
		quit(2)
		return
	var data = JSON.parse_string(f.get_as_text())
	f.close()
	var images: Array = data.get("images", [])
	var out_files: Array = []
	var cols: int = int(data.get("cols", 3))
	var tw: int = int(data.get("tile_w", 440))
	var th: int = int(data.get("tile_h", 250))
	var per_sheet: int = int(data.get("per_sheet", 9))
	var out_dir: String = data.get("out_dir", "/var/tmp")
	DirAccess.make_dir_recursive_absolute(out_dir)
	var bar_h: int = 24
	for start in range(0, images.size(), per_sheet):
		var group: Array = images.slice(start, mini(start + per_sheet, images.size()))
		var rows: int = int(ceil(float(group.size()) / float(cols)))
		var gap := 8
		var W: int = cols * tw + (cols + 1) * gap
		var H: int = rows * (th + bar_h) + (rows + 1) * gap
		var sheet := Image.create(W, H, false, Image.FORMAT_RGBA8)
		sheet.fill(Color(0.13, 0.14, 0.17, 1.0))
		for i in range(group.size()):
			var it: Dictionary = group[i]
			var im := Image.load_from_file(str(it.get("path", "")))
			var col: int = i % cols
			var row: int = i / cols
			var x0: int = gap + col * (tw + gap)
			var y0: int = gap + row * (th + bar_h + gap)
			sheet.fill_rect(Rect2i(x0, y0, tw, bar_h), Color(0.22, 0.47, 0.85, 1.0))
			if im != null and not im.is_empty():
				im.convert(Image.FORMAT_RGBA8)
				var sx: float = float(tw) / float(maxi(1, im.get_width()))
				var sy: float = float(th) / float(maxi(1, im.get_height()))
				var sc: float = minf(sx, sy)
				var dw: int = maxi(1, int(im.get_width() * sc))
				var dh: int = maxi(1, int(im.get_height() * sc))
				im.resize(dw, dh, Image.INTERPOLATE_BILINEAR)
				var ox: int = x0 + int((tw - dw) / 2)
				var oy: int = y0 + bar_h + int((th - dh) / 2)
				sheet.blit_rect(im, Rect2i(0, 0, dw, dh), Vector2i(ox, oy))
			var num: int = start + i + 1
			for k in range(num):
				sheet.fill_rect(Rect2i(x0 + 5 + k * 8, y0 + 8, 5, bar_h - 16), Color(1, 1, 1, 1))
		var outp: String = out_dir.path_join("kontaktblatt_" + str(out_files.size() + 1).pad_zeros(2) + ".png")
		sheet.save_png(outp)
		out_files.append(outp)
	var fo := FileAccess.open(out_dir.path_join("gdscript_sheets.json"), FileAccess.WRITE)
	if fo != null:
		fo.store_string(JSON.stringify(out_files))
		fo.close()
	quit(0)
'''


# ============================================================================
# Projekt-Kopie vorbereiten: Autoload nur in der Kopie eintragen, Log-Analyse
# ============================================================================

def inject_autoload(proj_dir: Path, gd_code: str, script_name: str = "game_sight_probe.gd", autoload_name: str = "GameSightProbe") -> None:
    script_path = proj_dir / script_name
    script_path.write_text(gd_code, encoding="utf-8")
    pg = proj_dir / "project.godot"
    text = pg.read_text(encoding="utf-8", errors="replace")
    entry = f'{autoload_name}="*res://{script_name}"'
    if autoload_name in text and script_name in text:
        return
    m = re.search(r"(?m)^\[autoload\][ \t]*\r?\n", text)
    if m:
        text = text[:m.end()] + entry + "\n" + text[m.end():]
    else:
        if not text.endswith("\n"):
            text += "\n"
        text += f"\n[autoload]\n{entry}\n"
    pg.write_text(text, encoding="utf-8")


def parse_config_version(proj_dir: Path) -> int:
    try:
        txt = (proj_dir / "project.godot").read_text(encoding="utf-8", errors="replace")
        m = re.search(r"config_version\s*=\s*(\d+)", txt)
        if m:
            return int(m.group(1))
    except Exception:
        pass
    return 0


HARMLESS_SUBSTR = (
    "resources still in use at exit",
    "ObjectDB instances leaked at exit",
    "Leaked instance:",
    "libpng warning:",
    "XDG_DATA_DIRS environment variable is not set",
    "Audio driver: Dummy",
    "WARNING: V-Sync",
    "vSync",
)


def is_harmless_noise(line: str) -> bool:
    return any(k in line for k in HARMLESS_SUBSTR)


def parse_godot_log(text: str, tag: str) -> Dict[str, Any]:
    """
    Analysiert Godot-Stdout/Stderr:
    - Extrahiert echte SCRIPT ERROR / Parse Error / USER ERROR / ERROR-Zeilen samt GDScript-Datei:Zeile.
    - Trennt harmloses Rauschen beim Beenden ('2 resources still in use at exit') in 'hinweise' statt 'fehler'.
    - Zerlegt das Log an [GS-SCENE-MARK]-Markern -> Fehler werden der richtigen Szene zugeordnet.
    """
    # Godot/CI können ANSI-Farbcodes ausgeben; ohne Entfernung wird "SCRIPT ERROR:" nicht erkannt
    # und die Meldung landet voller Steuerzeichen im Bericht.
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    lines = text.splitlines()
    segment = "__start_oder_hauptszene__"
    errors_by_seg: Dict[str, List[Dict[str, Any]]] = {}
    all_err_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    hints_set: List[str] = []
    warnings_set: List[str] = []
    click_info: List[str] = []
    missing_res: List[str] = []

    def _add_error(seg: str, kind: str, msg: str, loc: str = "") -> None:
        key = (kind, msg.strip()[:240] + "|" + loc)
        if key in all_err_map:
            all_err_map[key]["count"] += 1
            if seg not in all_err_map[key]["segments"]:
                all_err_map[key]["segments"].append(seg)
        else:
            all_err_map[key] = {
                "run_tag": tag, "kind": kind, "message": msg.strip()[:360], "location": loc,
                "segments": [seg], "count": 1,
            }
        bucket = errors_by_seg.setdefault(seg, [])
        bucket.append({"kind": kind, "message": msg.strip()[:240], "location": loc})

    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()
        i += 1
        if not line:
            continue
        if line.startswith("[GS-SCENE-MARK]"):
            segment = line.split("]", 1)[1].strip()
            continue
        if line.startswith("[GS-CLICK]"):
            click_info.append(line.split("]", 1)[1].strip())
            continue
        if is_harmless_noise(line):
            msg_clean = line.replace("ERROR:", "").replace("WARNING:", "").strip()
            if msg_clean not in hints_set and len(hints_set) < 20:
                hints_set.append(msg_clean[:220])
            continue
        # Resource-Ladefehler gezielt sammeln:
        m_fail = re.search(r"(Failed loading resource:\s*res://[^\s,]+|Failed to load scene[^\n]{0,140}|Cannot open file 'res://[^']+')", line)
        if m_fail:
            mr = m_fail.group(1)
            if mr not in missing_res and len(missing_res) < 40:
                missing_res.append(mr)

        is_err = (
            line.startswith("SCRIPT ERROR:")
            or line.startswith("USER ERROR:")
            or line.startswith("Parse Error:")
            or line.startswith("ERROR:")
            or ("SCRIPT ERROR:" in line)
            or ("Parse Error:" in line and not line.startswith("at:"))
        )
        if is_err:
            kind = "script_error"
            if "Parse Error:" in line:
                kind = "parse_error"
            elif line.startswith("USER ERROR:"):
                kind = "user_error"
            elif not line.startswith("SCRIPT ERROR:"):
                kind = "engine_error"
            msg = line
            # Bereinige Prefix, behalte aber INFO für Agenten:
            if msg.startswith("ERROR:"):
                msg = msg[len("ERROR:"):].strip()
            # Folgezeilen nach 'at:' oder 'res://' einlesen (nur eingerückte GDScript-Zeilen)
            loc = ""
            extra_ctx = 0
            j = i
            while j < len(lines) and extra_ctx < 3:
                nl = lines[j]
                if not nl.startswith((" ", "\t")):
                    break
                s = nl.strip()
                j += 1
                extra_ctx += 1
                if s.startswith("at:") or (s.startswith("res://") and ".gd:" in s):
                    loc = (loc + " ; " + s).strip(" ;")
                    i = j
                    if loc:
                        break
                elif "GDScript backtrace" in s:
                    i = j
            _add_error(segment, kind, msg, loc)
            continue
        if line.startswith("WARNING:"):
            w = line[8:].strip()
            # Sehr wiederkehrende OpenGL-Vsync-Warnungen etc. nicht mit hundertfacher Wiederholung spammen
            if w not in warnings_set and len(warnings_set) < 20:
                warnings_set.append(w[:240])

    all_errors = sorted(all_err_map.values(), key=lambda e: -e["count"])
    # Segment-Buckets deduplizieren und auf Top 20 je Szene begrenzen
    clean_seg: Dict[str, List[Dict[str, Any]]] = {}
    for seg, items in errors_by_seg.items():
        seen = set()
        uniq = []
        for it in items:
            k = (it["kind"], it["message"])
            if k in seen:
                continue
            seen.add(k)
            uniq.append(it)
            if len(uniq) >= 20:
                break
        clean_seg[seg] = uniq

    return {
        "errors": all_errors[:80],
        "errors_total_distinct": len(all_errors),
        "errors_by_segment": clean_seg,
        "hints": hints_set,
        "warnings_top": warnings_set[:15],
        "click_info": click_info,
        "missing_resources": missing_res,
    }


def compute_project_resolution(pg: Dict[str, Any], res_arg: str) -> Tuple[int, int]:
    if res_arg and res_arg.lower() != "auto" and "x" in res_arg.lower():
        parts = res_arg.lower().split("x")
        try:
            return max(160, int(parts[0])), max(120, int(parts[1]))
        except ValueError:
            pass
    w = max(64, int(pg.get("vp_width") or 1280))
    h = max(64, int(pg.get("vp_height") or 720))
    # Nur verkleinern, wenn größer als sinnvoller Software-Render-Rahmen — Seitenverhältnis IMMER behalten!
    scale = min(1.0, 1280.0 / w, 960.0 / h, math.sqrt((1280 * 720) / float(w * h)))
    # Auch nach dem Verkleinern nie unter eine sinnvoll renderbare Mindestgröße fallen
    # (extrem breite/flache Projekte ergaben sonst z. B. 1280x8):
    rw = max(64, int(round(w * scale / 2) * 2))
    rh = max(64, int(round(h * scale / 2) * 2))
    return rw, rh


def run_godot_session(
    godot_bin: str,
    iso: Path,
    env: Dict[str, str],
    log_dir: Path,
    gs_out: Path,
    tag: str,
    mode: str,
    res_w: int,
    res_h: int,
    method: str,
    timeout_s: float,
    extra_user_args: List[str],
    positional_scene: str = "",
    driver: str = "opengl3",
    extra_env: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    gs_out.mkdir(parents=True, exist_ok=True)
    user_args = [
        f"--gs-out={gs_out}",
        f"--gs-tag={tag}",
        f"--gs-mode={mode}",
    ] + extra_user_args

    godot_args = [
        godot_bin,
        "--path", str(iso),
        "--audio-driver", "Dummy",
        "--windowed",
        "--rendering-driver", driver,
        "--rendering-method", method,
        "--resolution", f"{res_w}x{res_h}",
    ]
    if positional_scene:
        godot_args.append(positional_scene)
    godot_args += ["--"] + user_args

    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1920x1200x24"] + godot_args
    # Fallback, falls xvfb-run fehlt aber Xvfb da ist:
    if not shutil.which("xvfb-run"):
        log("Warnung: xvfb-run nicht im PATH gefunden! Versuche direkten Start (benötigt DISPLAY) ...")
        cmd = godot_args
    lfile = log_dir / f"run_{tag}.log"
    run_env = dict(env)
    if extra_env:
        run_env.update(extra_env)
    rc, out, err, timed_out = run_proc(cmd, cwd=iso, env=run_env, timeout_s=timeout_s, log_file=lfile)
    combined = (out or "") + "\n" + (err or "")
    # Logs könnten auch im lfile stehen (run_proc hat full gespeichert) -> Text aus Datei ist vollständig:
    try:
        combined_full = lfile.read_text(encoding="utf-8", errors="replace")
    except Exception:
        combined_full = combined
    parsed = parse_godot_log(combined_full, tag)
    return {
        "tag": tag, "mode": mode, "rc": rc, "timed_out": timed_out,
        "log_path": str(lfile), "log_text": combined_full, "log_analysis": parsed,
        "gs_out": str(gs_out),
    }


def collect_records_from_run(gs_out: Path, tag: str, iso: Path, out_shots_dir: Path, run_log_text: str) -> List[Dict[str, Any]]:
    rec_file = gs_out / f"{tag}_records.json"
    records: List[Dict[str, Any]] = []
    if rec_file.exists():
        try:
            data = json.loads(rec_file.read_text(encoding="utf-8"))
            if isinstance(data, list):
                records = data
        except Exception:
            pass
    # Falls Prozess abgestürzt/beendet wurde, bevor JSON geschrieben wurde:
    if not records:
        # Aus [GS-SHOT]-Zeilen + PNG-Dateien rekonstruieren!
        shots_in_log = re.findall(r"\[GS-SHOT\]\s*(\S+\.png)", run_log_text)
        existing_pngs = sorted(p for p in gs_out.glob(f"{tag}_*.png"))
        by_name = {p.name: p for p in existing_pngs}
        ordered_names = []
        for sp in shots_in_log:
            nm = Path(sp).name
            if nm in by_name and nm not in ordered_names:
                ordered_names.append(nm)
        for nm in ordered_names + [p.name for p in existing_pngs if p.name not in ordered_names]:
            records.append({
                "label": Path(nm).stem,
                "tag": tag, "frame": 0, "wall_ms": 0,
                "requested_scene": "", "active_scene": "(rekonstruiert aus Log nach Abbruch)",
                "shot_file": nm, "png_path": str(by_name[nm]),
                "width": 0, "height": 0, "ui_texts": [], "nodes_in_tree": 0,
            })
        # Fehlgeschlagenen Szenen aus [GS-SCENE-ERR] rekonstruieren:
        for m in re.finditer(r"\[GS-SCENE-ERR\] path=(\S+) err=(\d+)(?: \(([^)]*)\))?", run_log_text):
            sc, code, emsg = m.group(1), int(m.group(2)), m.group(3) or ""
            if not any(r.get("requested_scene") == sc for r in records):
                records.append({
                    "requested_scene": sc, "loaded": False, "error_code": code,
                    "error_msg": emsg, "shot_file": "", "png_path": "",
                    "ui_texts": [], "active_scene": "(Fehler beim Szenenwechsel)",
                })
    # Bilder vom schnellen Arbeitslauf in den persistenten Ausgabeordner kopieren:
    out_shots_dir.mkdir(parents=True, exist_ok=True)
    final_records: List[Dict[str, Any]] = []
    for r in records:
        nm = r.get("shot_file") or ""
        src_p = gs_out / nm if nm else None
        if src_p and src_p.exists() and src_p.stat().st_size > 0:
            dst_p = out_shots_dir / nm
            if dst_p.exists():
                # gleiche Quelldatei -> überschreiben ok
                pass
            shutil.copy2(src_p, dst_p)
            r["png_path"] = str(dst_p)
            r["has_image"] = True
        else:
            r["png_path"] = ""
            r["has_image"] = False
        if "loaded" not in r:
            r["loaded"] = bool(r["has_image"])
        final_records.append(r)
    return final_records


# ============================================================================
# Bild-Analyse und Kontaktblätter (mit Pillow — Fallback via Godot Image-Klasse)
# ============================================================================

def analyze_image(png_path: Path) -> Dict[str, Any]:
    """Liefert eine kleine Einschätzung zum Bildinhalt (nur Statistik, kein 'Sehen'!)."""
    info: Dict[str, Any] = {}
    try:
        from PIL import Image  # type: ignore
        with Image.open(png_path) as im:
            w, h = im.size
            info["width"], info["height"] = w, h
            rgb = im.convert("RGB")
            small = rgb.resize((64, 64))
            px = list(small.get_flattened_data()) if hasattr(small, "get_flattened_data") else list(small.getdata())
            lums = [0.299 * r + 0.587 * g + 0.114 * b for r, g, b in px]
            mean_l = sum(lums) / len(lums)
            var = sum((v - mean_l) ** 2 for v in lums) / len(lums)
            std_l = math.sqrt(var)
            dark_frac = sum(1 for l in lums if l < 12) / len(lums)
            # Quantisierte dominante Farbe (auf 8x8 Blockungen):
            qmap: Dict[Tuple[int, int, int], int] = {}
            for r, g, b in px:
                key = (r // 16, g // 16, b // 16)
                qmap[key] = qmap.get(key, 0) + 1
            dom_frac = max(qmap.values()) / len(px)
            info["mean_lum"] = round(mean_l, 1)
            info["std_lum"] = round(std_l, 1)
            info["dark_frac"] = round(dark_frac, 3)
            info["dom_color_frac"] = round(dom_frac, 3)
            notes = []
            if mean_l < 5.0 or dark_frac > 0.985:
                notes.append("wirkt nahezu komplett schwarz")
            elif dom_frac > 0.96:
                notes.append(f"wirkt nahezu einfarbig (eine Farbe auf ~{int(dom_frac*100)}% der Fläche)")
            elif std_l < 4.0:
                notes.append("sehr geringer Kontrast")
            info["visual_note"] = "; ".join(notes)
            # Thumbnail-Signatur für Pixel-Diff:
            info["_sig"] = [int(round(v)) for v in lums]
    except Exception:
        pass
    return info


def sig_diff_pct(a: Optional[Dict[str, Any]], b: Optional[Dict[str, Any]]) -> Optional[float]:
    sa = (a or {}).get("_sig")
    sb = (b or {}).get("_sig")
    if not sa or not sb or len(sa) != len(sb):
        return None
    d = sum(abs(x - y) for x, y in zip(sa, sb)) / (len(sa) * 255.0) * 100.0
    return round(d, 2)


def short_scene_label(path_str: str, max_len: int = 28) -> str:
    if not path_str:
        return ""
    s = path_str
    if s.startswith("res://"):
        s = s[len("res://"):]
    s = re.sub(r"\.tscn$", "", s)
    base = s.rsplit("/", 1)[-1]
    return base[:max_len]


def make_contact_sheets(
    items: List[Dict[str, Any]],
    out_dir: Path,
    godot_bin: str,
    env: Dict[str, str],
    work_dir: Path,
    per_sheet: int = 9,
    cols: int = 3,
    tile_w: int = 420,
    tile_h: int = 250,
    problems: Optional[List[str]] = None,
) -> Tuple[List[str], Dict[int, Dict[str, Any]]]:
    """
    Baut nummerierte Kontaktblätter. Gibt (pfade_zu_bildern, legende_map_global_nr -> info) zurück.
    items-Einträge haben schon 'path' und 'caption'. Nummerierung ist 1-basiert über alle Blätter hinweg.
    """
    legend: Dict[int, Dict[str, Any]] = {}
    for idx, it in enumerate(items, start=1):
        legend[idx] = it

    # Selbst anlegen: vorher scheiterte das Speichern des Blattes mit FileNotFoundError, wenn der
    # Zielordner (noch) nicht existierte — der Fehler wurde als "Pillow fehlgeschlagen" verschluckt
    # und der Bericht behauptete, es gäbe kein Kontaktblatt (v1.4.7).
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        log(f"Zielordner für Kontaktblätter nicht anlegbar ({e}) -> versuche es trotzdem.")

    sheet_paths: List[Path] = []
    try:
        from PIL import Image, ImageDraw, ImageFont  # type: ignore
        font = None
        has_ttf = False
        for ttf in (
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "C:/Windows/Fonts/arial.ttf",
        ):
            if Path(ttf).exists():
                try:
                    font = ImageFont.truetype(ttf, 16)
                    has_ttf = True
                    break
                except Exception:
                    pass
        if font is None:
            try:
                font = ImageFont.load_default(size=16)
            except Exception:
                font = ImageFont.load_default()

        def _safe_txt(s: str) -> str:
            if has_ttf:
                return s
            # Nur wenn wirklich Fallback-Bitmap-Font aktiv ist: Umlaute umwandeln, damit kein □-Kästchen erscheint:
            repl = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss", "—": "-", "–": "-"}
            return "".join(repl.get(ch, ch) for ch in s)
        gap = 10
        bar_h = 30
        W = cols * tile_w + (cols + 1) * gap
        for start in range(0, len(items), per_sheet):
            group = items[start:start + per_sheet]
            rows = int(math.ceil(len(group) / float(cols)))
            H = rows * (tile_h + bar_h) + (rows + 1) * gap + 34
            sheet = Image.new("RGB", (W, H), (22, 24, 30))
            draw = ImageDraw.Draw(sheet)
            hdr = f"Game Sight - Bilder {start + 1} bis {start + len(group)} (insgesamt {len(items)})"
            draw.text((gap + 4, 8), _safe_txt(hdr), fill=(235, 238, 245), font=font)
            for i, it in enumerate(group):
                num = start + i + 1
                col = i % cols
                row = i // cols
                x0 = gap + col * (tile_w + gap)
                y0 = 34 + gap + row * (tile_h + bar_h + gap)
                draw.rectangle([x0, y0, x0 + tile_w, y0 + bar_h], fill=(40, 95, 165))
                cap = f"{num}. {_safe_txt(str(it.get('caption', '')))}"[:52]
                draw.text((x0 + 8, y0 + 6), cap, fill=(255, 255, 255), font=font)
                draw.rectangle([x0, y0 + bar_h, x0 + tile_w, y0 + bar_h + tile_h], fill=(8, 8, 10))
                try:
                    with Image.open(it["path"]) as im:
                        rgb = im.convert("RGB")
                        sc = min(tile_w / float(rgb.width), tile_h / float(rgb.height))
                        dw, dh = max(1, int(rgb.width * sc)), max(1, int(rgb.height * sc))
                        res = rgb.resize((dw, dh), Image.LANCZOS)
                        ox = x0 + (tile_w - dw) // 2
                        oy = y0 + bar_h + (tile_h - dh) // 2
                        sheet.paste(res, (ox, oy))
                except Exception as e:
                    draw.text((x0 + 10, y0 + bar_h + 20), f"(Bild nicht lesbar: {e})"[:48], fill=(255, 120, 120), font=font)
            sp = out_dir / f"{len(sheet_paths) + 1:02d}_kontaktblatt.jpg"
            sheet.save(sp, format="JPEG", quality=88, optimize=True)
            sheet_paths.append(sp)
        return [str(p.resolve()) for p in sheet_paths], legend
    except Exception as e:
        _msg = (f"Kontaktblatt: Pillow nicht verfügbar oder fehlgeschlagen ({type(e).__name__}: {e}) "
                f"-> Fallback über die Godot-Image-Klasse (ohne Schrift).")
        log(_msg)
        if problems is not None:
            problems.append(_msg)

    if not godot_bin:
        _msg = ("Kontaktblatt: weder Pillow noch ein Godot-Binary verfügbar -> es gibt KEIN "
                "Sammelbild, nur die Einzelbilder (Pfade im Bericht).")
        log(_msg)
        if problems is not None:
            problems.append(_msg)
        return [], legend

    # Fallback ohne Pillow: Godot --headless mit Image.create/blit_rect (Pixel funktionieren im headless-Image-Kontext!)
    # Es gibt hier keine Schrift, daher Balken mit Strichmarken (Kachel 1 = 1 Strich, Kachel 10 = 10 Striche) + Legende im Bericht.
    spec = {
        "images": [{"path": str(Path(it["path"]).resolve())} for it in items],
        "cols": cols, "tile_w": tile_w, "tile_h": tile_h, "per_sheet": per_sheet,
        "out_dir": str(work_dir / "fallback_sheets"),
    }
    sdir = out_dir / "logs" / "_sheet_fallback_work"
    sdir.mkdir(parents=True, exist_ok=True)
    spec["out_dir"] = str(sdir)
    spec_p = sdir / "sheet_spec.json"
    spec_p.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    gd_p = sdir / "make_sheet.gd"
    gd_p.write_text(GODOT_SHEET_GD, encoding="utf-8")
    run_proc([godot_bin, "--headless", "-s", str(gd_p), "--", f"--spec={spec_p}"], cwd=sdir, env=env, timeout_s=90, log_file=sdir / "make_sheet.log")
    out_gd = spec["out_dir"]
    made = sorted(Path(out_gd).glob("kontaktblatt_*.png")) if Path(out_gd).exists() else []
    final_sheets: List[str] = []
    for p in made:
        dst = out_dir / f"{len(final_sheets) + 1:02d}_kontaktblatt.png"
        shutil.copy2(p, dst)
        final_sheets.append(str(dst.resolve()))
    shutil.rmtree(sdir, ignore_errors=True)
    return final_sheets, legend


# ============================================================================
# Godot-End-to-End-Lauf
# ============================================================================

def inspect_godot(
    iso: Path,
    args: argparse.Namespace,
    out_dir: Path,
    work_base: Path,
    run_dir: Path,
) -> Dict[str, Any]:
    pg_path = iso / "project.godot"
    pg = parse_project_godot(pg_path)
    cfg_ver = parse_config_version(iso)
    pg["config_version"] = cfg_ver
    log(f"Godot-Projekt erkannt: '{pg['name']}' (Features: {pg['features']}, Hauptszene: {pg['main_scene'] or 'KEINE'})")

    warnings_report: List[str] = []
    if cfg_ver == 3 or (pg["minor_version"] and pg["minor_version"].startswith("3.")):
        warnings_report.append(
            "ACHTUNG: Dieses Projekt hat config_version=3 (Godot 3.x!). Game Sight ist für Godot 4 optimiert. "
            "Automatisch geladene Godot-4-Versionen können Godot-3-Projekte nicht korrekt öffnen. "
            "Gib ggf. ein Godot-4-Projekt an oder teste --godot-version passend."
        )
    main_res = pg["main_scene"]
    main_on_disk = iso / main_res[len("res://"):] if main_res.startswith("res://") else None
    main_exists = bool(main_on_disk and main_on_disk.exists())
    if main_res and not main_exists:
        warnings_report.append(f"In project.godot steht run/main_scene = {main_res}, aber diese Datei existiert im Projekt NICHT!")
    elif not main_res:
        warnings_report.append("In project.godot ist KEINE run/main_scene eingetragen (Spiel ohne Startmenü-/Starthauptszene oder nur Editor-Szenen).")

    scenes_all = find_scenes_in_proj(iso)
    positional_scene = ""
    fallback_scene = scenes_all[0] if scenes_all else ""
    if not main_exists and fallback_scene:
        positional_scene = fallback_scene[len("res://"):]  # relativer Szenenpfad als Positional-Argument
        warnings_report.append(f"Game Sight startet stattdessen die erste gefundene Szene als Ersatz: {fallback_scene} (ohne Editor-Projektmanager).")
    elif main_exists:
        positional_scene = ""  # normalen Spielstart mit run/main_scene durchlaufen lassen!

    has_cs_sources = bool(list(iso.glob("*.cs"))) or any(p.name.endswith(".cs") for p in iso.rglob("*.cs") if ".godot" not in p.parts)
    if has_cs_sources:
        pg["has_csharp"] = True

    # Für C#-Projekte ggf. rootless .NET SDK bereitstellen (vor dem Import, damit Godot Mono dotnet findet):
    csharp_info: Dict[str, Any] = {"detected": bool(pg["has_csharp"])}
    denv: Dict[str, str] = {}
    dotnet_exe = ""
    if pg["has_csharp"]:
        dotnet_exe, denv, dn_note = ensure_dotnet_sdk(args, work_base, home_dir=run_dir / "isolated_home")
        csharp_info["dotnet_note"] = dn_note
        csharp_info["dotnet_exe"] = dotnet_exe
        log(dn_note)
        if dotnet_exe:
            env_path_add = str(Path(dotnet_exe).resolve().parent)
            # Relevante Umgebungsvariablen für dotnet (build) UND godot (hostfxr) kombinieren:
            denv["PATH"] = env_path_add + os.pathsep + denv.get("PATH", os.environ.get("PATH", ""))

    env = make_isolated_env(work_base, denv, home_dir=run_dir / "isolated_home")
    # PATH muss für Godot (damit es 'dotnet' findet) und für Subprozess-aufrufe stimmen:
    if dotnet_exe:
        dp_dir = str(Path(dotnet_exe).resolve().parent)
        cur_path = env.get("PATH", os.environ.get("PATH", ""))
        if dp_dir not in cur_path.split(os.pathsep):
            env["PATH"] = dp_dir + os.pathsep + cur_path

    godot_bin, godot_source = ensure_godot_binary(args, pg["minor_version"], work_base, mono=pg["has_csharp"])
    rc_v, out_v, err_v, _ = run_proc([godot_bin, "--version"], cwd=iso, env=env, timeout_s=20)
    godot_ver_str = ((out_v or "") + (err_v or "")).strip().splitlines()[-1] if (out_v or err_v).strip() else "unbekannt"
    log(f"Verwendetes Godot: {godot_bin} ({godot_ver_str})")
    if pg["has_csharp"] and ".mono" not in godot_ver_str.lower() and not (Path(godot_bin).parent / "GodotSharp").is_dir():
        warnings_report.append(
            f"C#-Projekt wurde mit einer Godot-Binary OHNE .NET-/Mono-Modul gestartet (`--version` meldet `{godot_ver_str}`). "
            "Solche Builds können C#-Skripte (`*.cs`) nicht laden. Lass Game Sight die Mono-Variante automatisch wählen "
            "(nicht --godot-bin auf die Nicht-Mono-Build zeigen lassen)."
        )

    csproj_path: Optional[Path] = None
    cs_asm_name = ""
    if pg["has_csharp"]:
        csproj_path, cs_asm_name, cs_setup_notes = prepare_csharp_on_copy(iso, godot_ver_str, pg)
        csharp_info["csproj_on_copy"] = csproj_path.name
        csharp_info["assembly_name"] = cs_asm_name
        csharp_info["setup_notes"] = cs_setup_notes
        if not dotnet_exe:
            warnings_report.append(
                "Dieses Projekt enthält C# (csproj/.cs bzw. C#-Feature), aber es konnte kein 'dotnet' (.NET SDK) gefunden oder installiert werden — "
                "C#-Skripte können so nicht kompiliert werden. GDScript-Teile/andere Szenen werden trotzdem gerendert. Grund: " + str(csharp_info.get("dotnet_note", ""))
            )


    log_dir = out_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    # 1) Import auf der isolierten Kopie (erzeugt .godot/imported — Original bleibt garantiert ohne .godot!)
    import_info: Dict[str, Any] = {"skipped": bool(args.skip_import)}
    if not args.skip_import:
        log(f"Importiere Ressourcen in der isolierten Kopie (--headless --import, Timeout {args.import_timeout}s) ...")
        imp_cmd = [godot_bin, "--headless", "--path", str(iso), "--import"]
        imp_lfile = log_dir / "import.log"
        irc, iout, ierr, ito = run_proc(imp_cmd, cwd=iso, env=env, timeout_s=args.import_timeout, log_file=imp_lfile)
        imp_txt = imp_lfile.read_text(encoding="utf-8", errors="replace") if imp_lfile.exists() else (iout + ierr)
        imp_parsed = parse_godot_log(imp_txt, "import")
        imp_parsed["errors"] = [
            e for e in imp_parsed["errors"]
            if not ("is_cmdline_mode" in str(e.get("location", "")) or 'Parameter "singleton" is null' in str(e.get("message", "")))
        ]
        imp_dir = iso / ".godot" / "imported"
        imp_count = sum(1 for _ in imp_dir.iterdir()) if imp_dir.exists() else 0
        import_info.update({
            "rc": irc, "timed_out": ito, "imported_cache_files": imp_count,
            "errors": imp_parsed["errors"][:25], "missing_resources": imp_parsed["missing_resources"][:25],
            "log_path": str(imp_lfile),
        })
        log(f"Import beendet (rc={irc}, Timeout={ito}, {imp_count} Dateien in .godot/imported).")

    # C# Lösung auf Kopie bauen (dotnet build schreibt über Godot.NET.Sdk direkt in .godot/mono/temp/bin/Debug/<Assembly>.dll):
    if pg["has_csharp"] and csproj_path is not None and dotnet_exe:
        cs_timeout = int(getattr(args, "csharp_timeout", 180) or 180)
        log(f"Kompiliere C#-Projekt auf Kopie mit dotnet build (Timeout {cs_timeout}s, ohne MSBuild-Server im RAM) ...")
        b_log = log_dir / "dotnet_build.log"
        brc, bout, berr, bto = run_proc(
            [dotnet_exe, "build", str(csproj_path), "-c", "Debug", "-m:1", "-p:UseSharedCompilation=false", "--nologo"],
            cwd=iso, env=env, timeout_s=cs_timeout, log_file=b_log,
        )
        btxt = b_log.read_text(encoding="utf-8", errors="replace") if b_log.exists() else (bout + berr)
        clean_cs_errs: List[Dict[str, str]] = []
        seen_ce = set()
        for ln in btxt.splitlines():
            mm = re.search(r"^\s*(.+?\.cs)\(\d+(?:,\d+)?\):\s*error\s+(CS\d+):\s+(.+?)\s*(?:\[.*\])?$", ln)
            if mm:
                key_ce = (mm.group(1), mm.group(2), mm.group(3))
                if key_ce not in seen_ce:
                    seen_ce.add(key_ce)
                    clean_cs_errs.append({"file": mm.group(1), "msg": f"{mm.group(2)}: {mm.group(3).strip()}"})
            else:
                mm2 = re.search(r"error\s+(CS\d+):\s+(.+)$", ln)
                if mm2:
                    msg_s = f"{mm2.group(1)}: {mm2.group(2).split('[')[0].strip()}"
                    if msg_s not in seen_ce:
                        seen_ce.add(msg_s)
                        clean_cs_errs.append({"file": "", "msg": msg_s})
        csharp_info.update({
            "build_rc": brc, "build_timed_out": bto, "build_log": str(b_log),
            "errors": clean_cs_errs[:30],
            "assembly_expected_dll": str(iso / ".godot" / "mono" / "temp" / "bin" / "Debug" / f"{cs_asm_name}.dll"),
            "assembly_dll_exists": (iso / ".godot" / "mono" / "temp" / "bin" / "Debug" / f"{cs_asm_name}.dll").is_file(),
        })
        log(f"C# dotnet build beendet: rc={brc}, Timeout={bto}, {len(clean_cs_errs)} Fehlermeldungen im Log gezählt.")
        if brc != 0:
            warnings_report.append(
                f"Der C#-Build auf der Kopie (`dotnet build`) ist mit rc={brc} fehlgeschlagen ({len(clean_cs_errs)} Fehler unten gelistet, volles Log: logs/dotnet_build.log). "
                "Das ist ein echter Befund über den halbfertigen Code — Game Sight startet trotzdem und fotografiert, was ladbar ist!"
            )

    # Autoload erst NACH dem Import injizieren
    inject_autoload(iso, GODOT_PROBE_GD)

    res_w, res_h = compute_project_resolution(pg, args.resolution)
    log(f"Fenster-/Render-Auflösung für diese Sichtung: {res_w}x{res_h} (Projekt-Viewport: {pg['vp_width']}x{pg['vp_height']})")

    method = args.rendering_method or "gl_compatibility"
    driver = "opengl3"
    if method == "forward_plus":
        driver = "vulkan"
        warnings_report.append(
            "Du hast --rendering-method forward_plus gewählt: das erzwingt Vulkan (falls --rendering-driver nicht geändert). "
            "Achtung: Auf Vulkan mit lavapipe (CPU-Software-Vulkan) können komplexe 3D-Szenen in dieser 2-CPU-Sandbox extrem langsam sein (live beobachtet: Stillstand >60 s)! "
            "Standardempfehlung: --rendering-method gl_compatibility (OpenGL3 auf Mesa llvmpipe)."
        )
    driver = args.rendering_driver or driver

    extra_render_env = {}
    if method == "forward_plus" and driver == "vulkan":
        # Mesa lavapipe ICD falls vorhanden:
        for icd in ("/usr/share/vulkan/icd.d/lvp_icd.x86_64.json", "/usr/share/vulkan/icd.d/lvp_icd.json"):
            if Path(icd).exists():
                extra_render_env["VK_ICD_FILENAMES"] = icd
                break

    gs_raw = run_dir / "gs_raw"
    shots_dir = out_dir / "shots"

    all_records: List[Dict[str, Any]] = []
    runs_summary: List[Dict[str, Any]] = []

    # 2) Hauptlauf A: ohne Klick (beobachtet Spielstart / automatisches Spielverhalten)
    log("Starte Spiel in Xvfb (ohne --headless, OpenGL3 Compatibility via Mesa llvmpipe) ...")
    max_ms_main = int(args.main_timeout * 0.78 * 1000)
    r_main = run_godot_session(
        godot_bin=godot_bin, iso=iso, env=env, log_dir=log_dir, gs_out=gs_raw,
        tag="start", mode="main", res_w=res_w, res_h=res_h, method=method,
        timeout_s=float(args.main_timeout),
        extra_user_args=[f"--gs-frames={args.frames}", "--gs-auto-click=0", f"--gs-max-ms={max_ms_main}", f"--gs-fallback-scene={fallback_scene}"],
        positional_scene=positional_scene, driver=driver, extra_env=extra_render_env,
    )
    rec_main = collect_records_from_run(gs_raw, "start", iso, shots_dir, r_main["log_text"])
    rec_main.sort(key=lambda r: r.get("frame", 0))
    runs_summary.append({k: v for k, v in r_main.items() if k != "log_text"})

    # Pixel-Differenzen zwischen den Start-Bildern berechnen (zeigt, ob sich überhaupt etwas bewegt):
    for i, r in enumerate(rec_main):
        if r.get("has_image"):
            im_info = analyze_image(Path(r["png_path"]))
            r["image_stats"] = {k: v for k, v in im_info.items() if not k.startswith("_")}
            prev_im = rec_main[i - 1] if i > 0 and rec_main[i - 1].get("has_image") else None
            if prev_im is not None:
                r["diff_to_prev_start_pct"] = sig_diff_pct(prev_im.get("_full_info"), im_info)
            r["_full_info"] = im_info
    for r in rec_main:
        r.pop("_full_info", None)
        r["gruppe"] = "Hauptspiel (ohne Klick)"
        r["anlass"] = f"Automatischer Screenshot bei Frame {r.get('frame')}, nach {round(r.get('wall_ms', 0)/1000.0, 1)}s Laufzeit."
    all_records.extend(rec_main)
    log(f"Hauptlauf 'start' fertig: {sum(1 for r in rec_main if r.get('has_image'))} Screenshots, Timeout={r_main['timed_out']}, rc={r_main['rc']}.")

    # 3) Hauptlauf B: mit Button-Klick (versucht Startmenü zu verlassen!)
    click_text_from_log = ""
    rec_click: List[Dict[str, Any]] = []
    if not args.no_click:
        log("Starte zweiten Durchlauf mit simuliertem Klick auf einen sichtbaren Button (z. B. Start/Play) ...")
        click_fr = int(args.click_frame)
        c_frames = args.click_frames
        r_click = run_godot_session(
            godot_bin=godot_bin, iso=iso, env=env, log_dir=log_dir, gs_out=gs_raw,
            tag="click", mode="main", res_w=res_w, res_h=res_h, method=method,
            timeout_s=float(args.main_timeout),
            extra_user_args=[
                f"--gs-frames={c_frames}", "--gs-auto-click=1", f"--gs-click-frame={click_fr}",
                f"--gs-max-ms={max_ms_main}", f"--gs-fallback-scene={fallback_scene}",
            ],
            positional_scene=positional_scene, driver=driver, extra_env=extra_render_env,
        )
        rec_click = collect_records_from_run(gs_raw, "click", iso, shots_dir, r_click["log_text"])
        rec_click.sort(key=lambda r: (0 if r.get("frame", 0) < click_fr else 1, r.get("frame", 0)))
        runs_summary.append({k: v for k, v in r_click.items() if k != "log_text"})
        for r in rec_click:
            if r.get("has_image"):
                im_info = analyze_image(Path(r["png_path"]))
                r["image_stats"] = {k: v for k, v in im_info.items() if not k.startswith("_")}
            fr = r.get("frame", 0)
            r["gruppe"] = "Vor Klick" if fr < click_fr else "Nach Button-Klick"
            r["ist_vor_klick"] = bool(fr < click_fr)
            r["anlass"] = (f"Vor Klick (Frame {fr}) — zeigt Ausgangszustand." if fr < click_fr else f"Nach Klick auf sichtbaren Button (Frame {fr}, Klick war bei Frame {click_fr}).")
            r["vorher_frame_davor"] = True
        if r_click["log_analysis"]["click_info"]:
            click_text_from_log = "; ".join(r_click["log_analysis"]["click_info"][:3])
            for r in rec_click:
                if r.get("frame", 0) >= click_fr:
                    r["klick_ergebnis"] = click_text_from_log
        all_records.extend(rec_click)
        log(f"Klicklauf fertig: {sum(1 for r in rec_click if r.get('has_image'))} Screenshots, Timeout={r_click['timed_out']}, rc={r_click['rc']}. Klick: {click_text_from_log or '(kein Button geklickt)'}")

    # 4) Szenen-Stichprobe (weitere Szenen direkt laden)
    rec_scenes: List[Dict[str, Any]] = []
    batch_errors_by_scene: Dict[str, List[Dict[str, Any]]] = {}
    chosen_batch: List[str] = []
    if args.scene_limit > 0 and not args.no_scenes:
        # Hauptszene nicht doppelt nehmen (außer User hat wenige Szenen):
        candidates = [s for s in scenes_all if s != main_res]
        if not candidates and main_res and main_res in scenes_all:
            candidates = [main_res]
        # Nur Szenen ohne Semikolon/Zeilenumbruch (Trennzeichen in --gs-batch):
        clean_cand = []
        for s in candidates:
            if ";" not in s and "\n" not in s and s.startswith("res://"):
                clean_cand.append(s)
        chosen_batch = clean_cand[:args.scene_limit]
        if chosen_batch:
            log(f"Starte Szenen-Stichprobe für {len(chosen_batch)} weitere Szenen ...")
            b_max_ms = int(args.scene_timeout * 0.82 * 1000)
            r_bat = run_godot_session(
                godot_bin=godot_bin, iso=iso, env=env, log_dir=log_dir, gs_out=gs_raw,
                tag="stichprobe", mode="batch", res_w=res_w, res_h=res_h, method=method,
                timeout_s=float(args.scene_timeout),
                extra_user_args=[
                    f"--gs-batch={';'.join(chosen_batch)}",
                    f"--gs-per-scene-frames={args.per_scene_frames}",
                    f"--gs-per-scene-ms={int(args.per_scene_ms)}",
                    f"--gs-max-ms={b_max_ms}",
                ],
                positional_scene="", driver=driver, extra_env=extra_render_env,
            )
            rec_scenes = collect_records_from_run(gs_raw, "stichprobe", iso, shots_dir, r_bat["log_text"])
            # Reihenfolge exakt an chosen_batch ausrichten (auch load_failed-Einträge ohne Bild behalten!):
            ordered_scenes: List[Dict[str, Any]] = []
            used_ids = set()
            for target in chosen_batch:
                match = None
                for idx, r in enumerate(rec_scenes):
                    if idx in used_ids:
                        continue
                    if r.get("requested_scene") == target:
                        match = r
                        used_ids.add(idx)
                        break
                if match is None:
                    match = {
                        "requested_scene": target, "loaded": False, "has_image": False,
                        "shot_file": "", "png_path": "", "ui_texts": [],
                        "error_msg": "Kein Bild im Stichproben-Lauf für diese Szene erzeugt (Timeout/Abbruch/verdeckter Ladefehler).",
                        "active_scene": "(unbekannt)",
                    }
                ordered_scenes.append(match)
            rec_scenes = ordered_scenes
            runs_summary.append({k: v for k, v in r_bat.items() if k != "log_text"})
            b_err_map = r_bat["log_analysis"]["errors_by_segment"]
            for r in rec_scenes:
                req = r.get("requested_scene", "")
                # Fehler zwischen [GS-SCENE-MARK] req und dem nächsten Marker:
                seg_errs = b_err_map.get(req, [])
                # Ladefehler in Batch können kurz vor dem nächsten Marker kommen, oder Godot ordnet sie Segment des vorherigen zu:
                # Wir sammeln explizit Segment für diese Szene + Fehler, deren location/text diese Szene nennt:
                if seg_errs:
                    batch_errors_by_scene[req] = seg_errs[:10]
                r["gruppe"] = "Szenen-Stichprobe"
                im_info = analyze_image(Path(r["png_path"])) if r.get("has_image") else {}
                if im_info:
                    r["image_stats"] = {k: v for k, v in im_info.items() if not k.startswith("_")}
                r["anlass"] = f"Direkt geladene Szene: {req} (Startmenü/Projektlogik wurde umgangen)."
                r["scene_errors"] = seg_errs[:10]
            ok_n = sum(1 for r in rec_scenes if r.get("has_image"))
            log(f"Szenen-Stichprobe fertig: {ok_n}/{len(chosen_batch)} Szenen ergaben ein Bild.")

    # Lösche temporäre Original-Rohbilder im Arbeitsordner später zusammen mit run_dir (Original bleibt unangetastet!).

    return {
        "engine": "godot",
        "project_meta": {k: v for k, v in pg.items()},
        "godot_bin": godot_bin,
        "godot_version_str": godot_ver_str,
        "godot_binary_source": godot_source,
        "render_method_used": f"{method} ({driver} via Mesa llvmpipe/Xvfb, NICHT headless)",
        "resolution_used": [res_w, res_h],
        "import_info": import_info,
        "csharp_info": csharp_info,
        "warnings_report": warnings_report,
        "runs": runs_summary,
        "records": all_records + rec_scenes,
        "batch_chosen": chosen_batch,
        "batch_errors_by_scene": batch_errors_by_scene,
        "all_scenes_count": len(scenes_all),
        "scenes_list_preview": scenes_all[:40],
        "env_for_tools": env,
        "work_base": str(work_base),
    }


# ============================================================================
# Web / HTML5-Spiele: HTTP-Server, Build-Fallback, Playwright/Chromium
# ============================================================================

import glob
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer


HTTP_ERRORS_MAX = 200  # so viele 404er/Serverfehler werden höchstens gesammelt (Spam-Schutz)


def web_should_enable_coi(served_dir: Path, flag: bool) -> bool:
    """COOP/COEP nötig? Godot-Web-Exporte (SharedArrayBuffer/Threads) erkennt man an .wasm/.pck daneben."""
    if flag:
        return True
    try:
        return any(p.suffix.lower() in (".wasm", ".pck") for p in served_dir.iterdir() if p.is_file())
    except OSError:
        return False


class GameSightHTTPHandler(SimpleHTTPRequestHandler):
    extensions_map = dict(getattr(SimpleHTTPRequestHandler, "extensions_map", {}) or {})
    extensions_map.update({
        ".wasm": "application/wasm",
        ".pck": "application/octet-stream",
        ".mjs": "text/javascript",
        ".js": "text/javascript",
        ".json": "application/json",
        ".gltf": "model/gltf+json",
        ".glb": "model/gltf-binary",
        ".ogg": "audio/ogg",
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".css": "text/css",
        ".html": "text/html; charset=utf-8",
        ".svg": "image/svg+xml",
    })

    def log_message(self, format: str, *args: Any) -> None:
        # Keine Ausgabe in stderr spammen, Fehler werden über send_error erfasst.
        pass

    def send_error(self, code: int, message: Optional[str] = None, explain: Optional[str] = None) -> None:
        try:
            errs = self.server.http_errors  # type: ignore[attr-defined]
            # Ein Spiel, das hunderte fehlende Dateien anfragt, darf Bericht und Speicher nicht fluten.
            if len(errs) < HTTP_ERRORS_MAX:
                errs.append({"code": code, "path": str(self.path)[:300]})
        except Exception:
            pass
        super().send_error(code, message, explain)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        # COOP/COEP nur, wenn ein Godot-Web-Export (SharedArrayBuffer/Threads) im Ordner liegt:
        if getattr(self.server, "enable_coi", False):  # type: ignore[attr-defined]
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        super().end_headers()


def web_browser_status(chrome_bin: str, playwright_found: bool) -> Tuple[str, str]:
    """Entscheidet, ob der Web-Modus ohne Browser ist — testbar ohne echten Browser.

    Rückgabe: (problem, hint) — genau einer der beiden ist gesetzt, oder beide leer (dann ist der
    Browser nur über Playwright nutzbar, ohne dass es etwas zu melden gäbe).
    """
    if not chrome_bin and not playwright_found:
        return (
            "Kein Browser verfügbar (Python-Paket 'playwright' fehlt UND kein Chromium/Chrome-Binary) — "
            "der Web-Modus kann so keine Screenshots erzeugen.",
            "",
        )
    if chrome_bin:
        return "", f"Browser für Web-Modus: {chrome_bin}"
    return "", ""


def explicit_chrome_problem(explicit: Optional[str]) -> Optional[str]:
    """Prüft einen ausdrücklich angegebenen `--chrome`-Pfad (v1.4.32).

    Vorher lief ein unbrauchbarer Pfad durch die Kandidatenliste von `find_chromium_binary()`
    einfach weiter: Game Sight nahm still einen **anderen** Browser (z. B. aus `CHROME_PATH`),
    ohne den angegebenen Pfad je zu nennen. Der Nutzer glaubte, seine Binary sei benutzt worden.
    """
    if not explicit:
        return None
    p = Path(explicit).expanduser()
    if not p.exists():
        return f"--chrome zeigt auf eine nicht vorhandene Datei: {explicit}"
    if p.is_dir():
        return f"--chrome zeigt auf einen Ordner, nicht auf eine ausführbare Datei: {explicit}"
    if not os.access(str(p), os.X_OK):
        return f"--chrome ist nicht ausführbar (x-Bit fehlt): {explicit}"
    return None


def resolve_github_token(args: argparse.Namespace) -> Tuple[str, str]:
    """Liefert (Token, Quelle) für private Repos und meldet ein leeres `--token-env` (v1.4.32).

    Vorher galt `os.environ.get(args.token_env or "GITHUB_TOKEN") or os.environ.get("GH_TOKEN")`:
    ein Tippfehler im Namen der Token-Variable fiel still auf `GH_TOKEN` zurück (oder auf anonymen
    Zugriff). Beim privaten Repo kam dann nur `Repository not found` — ohne jeden Hinweis darauf,
    dass das gemeinte Token nie gelesen wurde, und im Fallback-Fall mit dem **falschen** Konto.
    """
    explicit = (getattr(args, "token_env", None) or "").strip()
    name = explicit or "GITHUB_TOKEN"
    value = os.environ.get(name, "").strip()
    if value:
        return value, f"${name}"
    alt = os.environ.get("GH_TOKEN", "").strip()
    if explicit:
        if alt:
            log(f"WARNUNG: --token-env {name} ist nicht gesetzt — es wird stattdessen $GH_TOKEN genutzt. "
                f"Namensfehler pruefen, sonst greift womoeglich das falsche Konto.")
            return alt, "$GH_TOKEN (Fallback)"
        log(f"WARNUNG: --token-env {name} ist nicht gesetzt und $GH_TOKEN fehlt — der Klon laeuft anonym. "
            f"Private Repos scheitern dann mit 'Repository not found'.")
        return "", "(kein Token)"
    if alt:
        return alt, "$GH_TOKEN"
    return "", "(kein Token)"


def find_chromium_binary(explicit: Optional[str] = None) -> str:
    cands: List[Path] = []
    if explicit:
        cands.append(Path(explicit).expanduser())
    for envk in ("CHROME_PATH", "CHROMIUM_PATH"):
        if os.environ.get(envk):
            cands.append(Path(os.environ[envk]).expanduser())
    for pat in (
        "/opt/playwright/browsers/chromium-*/chrome-linux64/chrome",
        "/opt/playwright/browsers/chromium-*/chrome-linux/chrome",
        str(Path.home() / ".cache/ms-playwright/chromium-*/chrome-linux/chrome"),
        str(Path.home() / ".cache/ms-playwright/chromium-*/chrome-linux64/chrome"),
        "/root/.cache/ms-playwright/chromium-*/chrome-linux/chrome",
    ):
        files = [Path(p) for p in glob.glob(pat)]
        def vnum(p: Path) -> int:
            m = re.search(r"chromium-(\d+)", str(p))
            return int(m.group(1)) if m else 0
        cands.extend(sorted(files, key=vnum, reverse=True))
    for nm in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        w = shutil.which(nm)
        if w:
            cands.append(Path(w))
    for c in cands:
        try:
            if c.is_file() and os.access(c, os.X_OK):
                return str(c.resolve())
        except Exception:
            continue
    return ""


def find_web_entry_in_copy(iso: Path) -> Tuple[Optional[Path], str]:
    """Findet index.html im Arbeitsordner der isolierten Kopie (direkt oder in typischen Build-Unterordnern)."""
    for sub in ("", "dist", "build", "public", "web", "out", "html5", "build/web"):
        p = iso / sub / "index.html" if sub else iso / "index.html"
        if p.is_file():
            return p.parent, sub or "."
    # Letzter Versuch: Tiefe <= 3 suchen (ohne .godot/node_modules):
    for dirpath, dirnames, filenames in os.walk(iso):
        p = Path(dirpath)
        depth = len(p.relative_to(iso).parts)
        dirnames[:] = [d for d in dirnames if d not in (".git", ".godot", "node_modules") and depth < 3]
        if "index.html" in filenames:
            rel = str(p.relative_to(iso))
            return p, rel or "."
    return None, ""


def try_npm_build(iso: Path, env: Dict[str, str], log_dir: Path, work_base: Path) -> Tuple[bool, str, List[str]]:
    notes: List[str] = []
    npm_bin = shutil.which("npm")
    if not npm_bin:
        notes.append("Projekt hat package.json, aber 'npm' (Node.js) ist in dieser Sandbox nicht im PATH!")
        return False, "", notes
    nenv = dict(env)
    ncache = work_base / "npm_cache"
    ncache.mkdir(parents=True, exist_ok=True)
    nenv["npm_config_cache"] = str(ncache)
    # Prüfe package.json scripts:
    scripts: Dict[str, str] = {}
    try:
        pkg = json.loads((iso / "package.json").read_text(encoding="utf-8", errors="replace"))
        scripts = pkg.get("scripts", {}) if isinstance(pkg.get("scripts"), dict) else {}
    except Exception:
        pass
    log("Installiere npm-Pakete auf der isolierten Kopie (npm install --no-audit --no-fund) ...")
    rc1, o1, e1, to1 = run_proc(
        [npm_bin, "install", "--no-audit", "--no-fund", "--loglevel=error"],
        cwd=iso, env=nenv, timeout_s=200, log_file=log_dir / "npm_install.log",
    )
    if rc1 != 0:
        tail = (o1 + "\n" + e1)[-1200:]
        notes.append(f"`npm install` ist fehlgeschlagen (rc={rc1}, timeout={to1}). Siehe logs/npm_install.log. Kurzinfo: {tail[-500:]}")
        # Trotzdem weiter versuchen zu bauen, manchmal sind Pakete schon teils vorhanden
    build_script = "build" if "build" in scripts else ("export" if "export" in scripts else "")
    if build_script:
        log(f"Baue Web-Version im Kopier-Verzeichnis (npm run {build_script}) ...")
        rc2, o2, e2, to2 = run_proc(
            [npm_bin, "run", build_script],
            cwd=iso, env=nenv, timeout_s=150, log_file=log_dir / "npm_build.log",
        )
        for cand_sub in ("dist", "build", "out", ".output/public"):
            cand = iso / cand_sub
            if (cand / "index.html").exists():
                return True, str(cand), notes
        if rc2 != 0:
            tail2 = (o2 + "\n" + e2)[-1500:]
            notes.append(f"`npm run {build_script}` schlug fehl (rc={rc2}, timeout={to2}). Ende der Ausgabe: {tail2[-600:]}")
    else:
        notes.append("In package.json ist kein `scripts.build`-Eintrag vorhanden.")
    return False, "", notes


def _web_frame_changed(p_a: Path, p_b: Path, min_pct: float = 0.35) -> bool:
    """Prüft auf Grundlage zweier Viewport-Bilder (full_page=False!), ob sich das Bild sichtbar verändert hat."""
    try:
        from PIL import Image  # type: ignore
        with Image.open(p_a) as ia, Image.open(p_b) as ib:
            a = ia.convert("RGB").resize((64, 64))
            b = ib.convert("RGB").resize((64, 64))
            pa = list(a.get_flattened_data()) if hasattr(a, "get_flattened_data") else list(a.getdata())
            pb = list(b.get_flattened_data()) if hasattr(b, "get_flattened_data") else list(b.getdata())
            pa = list(pa)
            pb = list(pb)
            total = sum(abs(pa[i][k] - pb[i][k]) for i in range(len(pa)) for k in range(3))
            pct = total / (len(pa) * 3 * 255.0) * 100.0
            return pct >= min_pct
    except Exception:
        try:
            return p_a.read_bytes() != p_b.read_bytes()
        except Exception:
            return True  # im Zweifel nicht blind weiterspamamen


def _web_content_point(png_vp: Path, w: int, h: int, y_frac_of_content: float = 0.5) -> Optional[Tuple[int, int]]:
    """
    Bestimmt in einem Viewport-Screenshot (full_page=False -> Pixel (0,0) = Viewport-Koordinate (0,0)!)
    den nicht-hintergrundigen Bildbereich (z. B. blaues 800x450-Feld auf grauem Godot-Canvas-Rand).
    Liefert den Klickpunkt relativ zu diesem Bereich (x = 50% Mitte, y = y_frac_of_content).
    """
    try:
        from PIL import Image  # type: ignore
        with Image.open(png_vp) as im:
            iw, ih = im.size
            sx, sy = w / max(1, iw), h / max(1, ih)
            sm = im.convert("RGB").resize((88, 68))
            px = list(sm.get_flattened_data()) if hasattr(sm, "get_flattened_data") else list(sm.getdata())
            px = list(px)
            buckets: Dict[Tuple[int, int, int], int] = {}
            for r, g, b in px:
                key = (r // 16, g // 16, b // 16)
                buckets[key] = buckets.get(key, 0) + 1
            dom_k = max(buckets, key=lambda k: buckets[k])
            bg_r, bg_g, bg_b = dom_k[0] * 16 + 8, dom_k[1] * 16 + 8, dom_k[2] * 16 + 8
            xs, ys = [], []
            for idx, (r, g, b) in enumerate(px):
                if abs(r - bg_r) + abs(g - bg_g) + abs(b - bg_b) > 55:
                    xs.append(idx % 88)
                    ys.append(idx // 88)
            if len(xs) < 25:
                return None
            gx0, gx1 = min(xs), max(xs)
            gy0, gy1 = min(ys), max(ys)
            gw_px = max(20.0, (gx1 - gx0 + 1) / 88.0 * iw * sx)
            gh_px = max(20.0, (gy1 - gy0 + 1) / 68.0 * ih * sy)
            x0_px = (gx0 / 88.0) * iw * sx
            y0_px = (gy0 / 68.0) * ih * sy
            cx = x0_px + gw_px * 0.5
            cy = y0_px + gh_px * y_frac_of_content
            return int(max(4, min(w - 5, cx))), int(max(4, min(h - 5, cy)))
    except Exception:
        return None


def inspect_web(
    iso: Path,
    args: argparse.Namespace,
    out_dir: Path,
    work_base: Path,
    run_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    env = make_isolated_env(work_base, home_dir=(Path(run_dir) / "isolated_home") if run_dir else None)
    log_dir = out_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    shots_dir = out_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    # v1.4.32: Ein ausdrücklich angegebenes --chrome wird nicht still durch einen anderen Browser
    # ersetzt (vorher fiel ein unbrauchbarer Pfad einfach durch die Kandidatenliste).
    chrome_problem = explicit_chrome_problem(getattr(args, "chrome", "") or None)
    if chrome_problem:
        raise RuntimeError(f"{chrome_problem} — Game Sight ersetzt eine ausdrückliche Angabe nicht "
                           f"still: bitte Pfad korrigieren oder --chrome weglassen.")

    notes: List[str] = []
    warnings_report: List[str] = []
    tool_problems: List[str] = []
    build_info: Dict[str, Any] = {}

    # Prüfen, ob Vite/Build nötig ist, obwohl index.html im Root liegt:
    root_has_index = (iso / "index.html").is_file()
    pkg_json = iso / "package.json"
    needs_build = False
    if pkg_json.is_file():
        try:
            pj = json.loads(pkg_json.read_text(encoding="utf-8", errors="replace"))
            deps = {}
            deps.update(pj.get("dependencies", {}) or {})
            deps.update(pj.get("devDependencies", {}) or {})
            scripts = pj.get("scripts", {}) or {}
            is_vite = "vite" in deps or any("vite" in str(v) for v in scripts.values())
            if is_vite and not (iso / "dist" / "index.html").exists():
                needs_build = True
        except Exception:
            pass
    if not root_has_index:
        # Vielleicht liegt index.html in dist/ oder build/ (vorheriger Build im Repo!):
        for cand_sub in ("dist", "build", "out"):
            if (iso / cand_sub / "index.html").exists():
                log(f"Kein index.html im Root, aber fertiger Build in {cand_sub}/index.html -> nutze diesen Ordner.")
                break
        else:
            if pkg_json.is_file():
                needs_build = True

    served_dir: Optional[Path] = None
    served_rel = "."
    if needs_build:
        ok, bdir, bnotes = try_npm_build(iso, env, log_dir, work_base)
        notes.extend(bnotes)
        build_info = {"attempted": True, "succeeded": ok}
        if ok and bdir:
            served_dir = Path(bdir)
            served_rel = str(served_dir.relative_to(iso)) or "."
    if served_dir is None:
        fdir, frel = find_web_entry_in_copy(iso)
        served_dir = fdir
        served_rel = frel

    if served_dir is None:
        warnings_report.append(
            "Konnte im Projekt keine index.html finden (auch nicht in dist/, build/ oder Unterordnern) und es wurde kein Build erzeugt. "
            "Details siehe 'Hinweise / Build-Meldungen' und logs/."
        )
        return {
            "engine": "web", "work_base": str(work_base),
            "served_dir": str(iso), "served_subdir": "", "build_info": build_info,
            "warnings_report": warnings_report, "web_notes": notes, "records": [],
            "js_errors": [], "console_errors": [], "http_errors": [], "request_failures": [],
            "browser_backend": "kein Start möglich (keine index.html)",
            "logs": {}, "all_html_found": [str(p.relative_to(iso)) for p in iso.rglob("*.html")][:20],
            "tool_problems": ["Kein Web-Einstiegspunkt gefunden (index.html/build) — es konnte nichts aufgenommen werden."],
        }

    # Automatisch an, wenn Godot-Web-Export-Dateien direkt daneben liegen (SharedArrayBuffer/Threads):
    enable_coi = web_should_enable_coi(served_dir, bool(args.web_coop_coep))

    http_errors: List[Dict[str, Any]] = []
    handler = functools.partial(GameSightHTTPHandler, directory=str(served_dir))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    server.http_errors = http_errors  # type: ignore[attr-defined]
    server.enable_coi = enable_coi    # type: ignore[attr-defined]
    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
    srv_thread.start()
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/"
    log(f"Lokaler Webserver läuft auf {url} (Ordner: {served_dir})")

    try:
        w, h = 1280, 720
        if args.web_size and "x" in args.web_size.lower():
            try:
                wp, hp = args.web_size.lower().split("x")
                w, h = max(240, int(wp)), max(180, int(hp))
            except ValueError:
                pass

        chrome_bin = find_chromium_binary(args.chrome)
        records: List[Dict[str, Any]] = []
        js_errors: List[Dict[str, Any]] = []
        console_errors: List[Dict[str, Any]] = []
        req_failures: List[str] = []
        page_infos: Dict[str, Any] = {}
        browser_backend = ""
        logs_info: Dict[str, str] = {}

        use_pw = True
        pw_mod = None
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
            pw_mod = sync_playwright
        except Exception as e:
            use_pw = False
            notes.append(f"Python-Paket 'playwright' konnte nicht importiert werden ({e}) -> nutze Chromium-CLI-Fallback.")

        if use_pw and pw_mod is not None:
            browser_backend = "Playwright (Python) + Chromium (SwiftShader WebGL)"
            try:
                with pw_mod() as p:
                    launch_kwargs: Dict[str, Any] = {
                        "headless": True,
                        "args": [
                            "--no-sandbox",
                            "--disable-dev-shm-usage",
                            "--disable-gpu-sandbox",
                            "--use-gl=angle",
                            "--use-angle=swiftshader",
                            "--enable-unsafe-swiftshader",
                            "--ignore-gpu-blocklist",
                            "--autoplay-policy=no-user-gesture-required",
                        ],
                    }
                    if chrome_bin:
                        launch_kwargs["executable_path"] = chrome_bin
                    try:
                        browser = p.chromium.launch(**launch_kwargs)
                    except Exception as e_launch:
                        # Zweiter Versuch mit anderem gefundenen Chrome — aber nie, wenn eine
                        # Binary ausdrücklich per --chrome gewählt wurde (v1.4.32).
                        alt = find_chromium_binary(None) if not getattr(args, "chrome", "") else ""
                        if alt and launch_kwargs.get("executable_path") != alt:
                            launch_kwargs["executable_path"] = alt
                            browser = p.chromium.launch(**launch_kwargs)
                        else:
                            raise RuntimeError(
                                f"Chromium konnte nicht gestartet werden ({str(e_launch)[:600]}). "
                                f"Gefundener Pfad: {chrome_bin or 'keiner'}."
                            )
                    context = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=1, ignore_https_errors=True)
                    page = context.new_page()
                    page.set_default_timeout(15000)

                    def on_pageerror(exc: Any) -> None:
                        s = str(exc).strip()
                        if s and len(js_errors) < 60:
                            js_errors.append({"message": s[:450]})

                    def on_console(msg: Any) -> None:
                        try:
                            if msg.type == "error":
                                t = str(msg.text).strip()
                                if t and len(console_errors) < 80:
                                    loc_obj = msg.location
                                    loc_str = str(loc_obj.get("url", "")) if isinstance(loc_obj, dict) else str(loc_obj)
                                    console_errors.append({"text": t[:400], "location": loc_str[:200]})
                        except Exception:
                            pass

                    def on_reqfailed(req: Any) -> None:
                        try:
                            f = getattr(req, "failure", None)
                            s = f"{req.url} ({f})"
                            if s not in req_failures and len(req_failures) < 60:
                                req_failures.append(s[:400])
                        except Exception:
                            pass

                    def on_response(resp: Any) -> None:
                        try:
                            if resp.status >= 400:
                                item = {"status": resp.status, "url": resp.url[:300]}
                                if item not in http_errors and len(http_errors) < 80:
                                    http_errors.append(item)
                        except Exception:
                            pass

                    page.on("pageerror", on_pageerror)
                    page.on("console", on_console)
                    page.on("requestfailed", on_reqfailed)
                    page.on("response", on_response)

                    goto_note = "ok"
                    try:
                        page.goto(url, wait_until="domcontentloaded", timeout=args.web_nav_timeout * 1000)
                    except Exception as eg:
                        goto_note = f"page.goto meldete: {str(eg)[:300]} (Screenshots werden trotzdem versucht)"
                        notes.append(goto_note)

                    # Bei Godot-Web-Exporten: Warten bis der Ladewald-Schirm (#status) abgebaut wurde,
                    # sonst knipst man nur den Ladebalken und Klicks gehen ins Leere!
                    web_boot_s = 0.0
                    saw_status_overlay = False
                    boot_timed_out = False
                    boot_done_info = ""
                    t_boot = time.time()
                    boot_budget = max(0, int(getattr(args, "web_boot_timeout", 40) or 40))
                    while True:
                        try:
                            st_ov = page.evaluate("""() => {
                                const s = document.getElementById('status');
                                if (!s) return {exists: false, done: true, info: 'Ladeoverlay nicht im DOM'};
                                const cs = window.getComputedStyle(s);
                                const n = document.getElementById('status-notice');
                                const noticeTxt = (n && n.innerText) ? n.innerText.trim() : '';
                                if (cs.visibility === 'hidden' || cs.display === 'none') return {exists: true, done: true, info: 'Ladeoverlay verborgen'};
                                if (noticeTxt) return {exists: true, done: true, info: 'Godot-Startmeldung im Overlay: ' + noticeTxt.slice(0, 280)};
                                return {exists: true, done: false, info: 'Ladeoverlay sichtbar'};
                            }""")
                        except Exception:
                            st_ov = {"exists": False, "done": True, "info": "DOM-Prüfung nicht möglich"}
                        if st_ov.get("exists"):
                            saw_status_overlay = True
                        boot_done_info = st_ov.get("info", "")
                        if st_ov.get("done") or (time.time() - t_boot) >= boot_budget:
                            boot_timed_out = not bool(st_ov.get("done"))
                            break
                        time.sleep(0.5)
                    web_boot_s = round(time.time() - t_boot, 1)
                    if saw_status_overlay:
                        notes.append(
                            f"Web-Startoverlay (#status) wurde nach {web_boot_s}s verlassen ({boot_done_info}). "
                            + (f"ACHTUNG: Wartezeit-Limit (--web-boot-timeout {boot_budget}s) erreicht — Ladeschirm war noch da, Bilder zeigen evtl. nur Ladefortschritt!" if boot_timed_out else "Screenshots folgen jetzt erst nach dem Engine-Start.")
                        )
                        if boot_timed_out:
                            warnings_report.append(f"Godot-/Web-Ladeoverlay war nach {boot_budget}s noch nicht fertig abgebaut ({boot_done_info}).")
                    time.sleep(max(0.2, args.web_first_wait_ms / 1000.0))

                    prev_st_with_sig: List[Optional[Dict[str, Any]]] = [None]

                    def do_web_shot(idx: int, name: str, label: str, anlass: str) -> None:
                        fp = shots_dir / f"{idx:02d}_{name}.png"
                        title = ""
                        body_txt = ""
                        canvases = -1
                        try:
                            title = page.title()
                        except Exception:
                            pass
                        try:
                            body_txt = page.evaluate("() => (document.body && document.body.innerText) ? document.body.innerText.slice(0, 900) : ''")
                        except Exception:
                            pass
                        try:
                            canvases = len(page.query_selector_all("canvas"))
                        except Exception:
                            pass
                        try:
                            page.screenshot(path=str(fp), full_page=True, timeout=12000)
                            st = analyze_image(fp)
                            diff_p = sig_diff_pct(prev_st_with_sig[0], st) if prev_st_with_sig[0] is not None else None
                            prev_st_with_sig[0] = st
                            r = {
                                "tag": "web", "label": label, "shot_file": fp.name, "png_path": str(fp.resolve()),
                                "has_image": True, "width": st.get("width", w), "height": st.get("height", h),
                                "gruppe": label, "anlass": anlass,
                                "web_title": title, "web_body_text": body_txt, "web_canvas_count": canvases,
                                "image_stats": {k: v for k, v in st.items() if not k.startswith("_")},
                            }
                            if diff_p is not None:
                                r["web_diff_pct"] = diff_p
                            records.append(r)
                        except Exception as es:
                            notes.append(f"Screenshot '{name}' fehlgeschlagen: {str(es)[:250]}")
                            records.append({
                                "tag": "web", "label": label, "shot_file": "", "png_path": "",
                                "has_image": False, "loaded": False, "gruppe": label, "anlass": anlass + f" (Screenshot-Fehler: {str(es)[:120]})",
                            })

                    do_web_shot(1, "anfang", "Webseite geladen (früh)", f"Erster Screenshot kurz nach Laden von {url}.")

                    time.sleep(max(0.2, args.web_second_wait_ms / 1000.0))
                    do_web_shot(2, "nach_warten", "Nach weiterem Warten", "Zweiter Screenshot nach weiterer Laufzeit.")

                    # Interaktion mit echten Maus-/Tastaturereignissen (Playwright page.mouse / keyboard),
                    # und falls die ersten Eingaben das Bild NICHT verändern, folgt ein gezielter zweiter Versuch
                    # im tatsächlich gerenderten (nicht grauen) Inhaltsbereich!
                    clicked_desc_parts: List[str] = []
                    pre_vp = shots_dir / "_gs_web_pre_vp.png"
                    chk_vp = shots_dir / "_gs_web_chk_vp.png"
                    pre_taken = False
                    try:
                        page.screenshot(path=str(pre_vp), full_page=False, timeout=12000)
                        pre_taken = True
                    except Exception:
                        pass

                    dom_btn = None
                    try:
                        dom_btn = page.evaluate("""() => {
                            const els = Array.from(document.querySelectorAll('button, [role=button], a, input[type=button], input[type=submit], .btn'));
                            const words = ['start', 'play', 'spielen', 'starten', 'loslegen', 'continue', 'weiter', 'begin'];
                            let bestEl = null, bestSc = 0, bestTxt = '';
                            for (const el of els) {
                                const style = window.getComputedStyle(el);
                                if (style.display === 'none' || style.visibility === 'hidden') continue;
                                const r0 = el.getBoundingClientRect();
                                if (r0.width < 4 || r0.height < 4) continue;
                                const txt = (String(el.innerText || '') + ' ' + String(el.value || '') + ' ' + String(el.id || '')).toLowerCase();
                                let sc = 0;
                                for (const wd of words) { if (txt.includes(wd)) sc += 100; }
                                if (el.tagName === 'BUTTON' || el.getAttribute('role') === 'button') sc += 8;
                                if (sc > bestSc) {
                                    bestSc = sc; bestEl = el;
                                    bestTxt = (el.innerText || el.value || el.id || 'unbenannt').slice(0, 60);
                                }
                            }
                            if (!bestEl) return null;
                            bestEl.scrollIntoView({block: 'center', inline: 'center'});
                            const r = bestEl.getBoundingClientRect();
                            return {x: r.x, y: r.y, w: r.width, h: r.height, label: bestTxt};
                        }""")
                    except Exception:
                        dom_btn = None

                    acted_changed = False
                    try:
                        if dom_btn and dom_btn.get("w", 0) > 0:
                            bx = float(dom_btn["x"]) + float(dom_btn["w"]) / 2.0
                            by = float(dom_btn["y"]) + float(dom_btn["h"]) / 2.0
                            bx = max(2.0, min(float(w) - 2.0, bx))
                            by = max(2.0, min(float(h) - 2.0, by))
                            page.mouse.move(bx, by)
                            page.mouse.click(bx, by)
                            clicked_desc_parts.append(f"Echte Playwright-Maus auf Start-/Play-Element '{dom_btn['label']}' an ({int(bx)}, {int(by)}) geklickt (kein reines JS-el.click(), damit auch mousedown/pointerdown laeuft)")
                        else:
                            pt1 = _web_content_point(pre_vp, w, h, 0.5) if pre_taken else None
                            if pt1 is None:
                                try:
                                    cr = page.evaluate("""() => {
                                        const cs = Array.from(document.querySelectorAll('canvas'));
                                        for (const c of cs) {
                                            const r = c.getBoundingClientRect();
                                            if (r.width > 20 && r.height > 20) return [r.x, r.y, r.width, r.height];
                                        }
                                        return null;
                                    }""")
                                except Exception:
                                    cr = None
                                if cr:
                                    pt1 = (int(max(5, min(w - 5, cr[0] + cr[2] * 0.5))), int(max(5, min(h - 5, cr[1] + cr[3] * 0.5))))
                            if pt1 is None:
                                pt1 = (w // 2, int(h * 0.45))
                            page.mouse.click(pt1[0], pt1[1])
                            clicked_desc_parts.append(f"Kein beschrifteter DOM-Button gefunden -> Echte Maus auf Bild-/Canvasbereich bei {pt1} geklickt")
                        time.sleep(max(0.2, args.web_after_input_ms / 1000.0))
                        if pre_taken:
                            page.screenshot(path=str(chk_vp), full_page=False, timeout=12000)
                            acted_changed = _web_frame_changed(pre_vp, chk_vp)
                    except Exception as e_in1:
                        clicked_desc_parts.append(f"Schritt 1 Eingabe-Fehler: {str(e_in1)[:120]}")
                        acted_changed = True  # nicht noch blind draufklicken, wenn Playwright selbst Fehler wirft

                    if not acted_changed:
                        try:
                            ref_for_pt = chk_vp if chk_vp.exists() else pre_vp
                            pt2 = _web_content_point(ref_for_pt, w, h, 0.58) if ref_for_pt and ref_for_pt.exists() else None
                            if pt2 is None:
                                pt2 = (w // 2, int(h * 0.58))
                            page.mouse.click(pt2[0], pt2[1])
                            time.sleep(0.6)
                            page.keyboard.press("Space")
                            page.keyboard.press("ArrowUp")
                            clicked_desc_parts.append(f"Schritt 1 änderte Bild nicht -> 2. Klick bei {pt2} + Leertaste & Pfeil-hoch gesendet")
                            time.sleep(max(0.4, min(args.web_after_input_ms, 2000) / 1000.0))
                        except Exception as e_in2:
                            clicked_desc_parts.append(f"Schritt 2 Eingabe-Fehler: {str(e_in2)[:120]}")

                    for tmpf in (pre_vp, chk_vp):
                        try:
                            tmpf.unlink(missing_ok=True)
                        except Exception:
                            pass

                    clicked_desc = " | ".join(clicked_desc_parts) if clicked_desc_parts else "Keine Interaktion simuliert."
                    do_web_shot(3, "nach_input", "Nach Klick / Tastendruck", f"Nach simulierter Interaktion ({clicked_desc[:110]}).")
                    for r in records:
                        if r.get("gruppe", "").startswith("Nach Klick"):
                            r["klick_ergebnis"] = clicked_desc

                    try:
                        context.close()
                    except Exception:
                        pass
                    try:
                        browser.close()
                    except Exception:
                        pass
            except Exception as e_pw:
                notes.append(f"Playwright-Lauf brach ab ({str(e_pw)[:600]}). Versuche, soweit möglich, direkten Chromium-CLI-Fallback ...")
                log(f"Playwright-Fehler, wechsle in CLI-Fallback: {e_pw}")
                if not records:
                    use_pw = False

        if not use_pw:
            browser_backend = "Chromium-CLI-Fallback (--headless=new, ohne Playwright-Paket; keine echte Klick-Interaktion)"
            chrome_use = chrome_bin or find_chromium_binary(None)
            if not chrome_use:
                notes.append("Für Chromium-CLI-Fallback wurde kein Chrome/Chromium-Binary gefunden. Installiere 'playwright' und/oder Chromium (siehe README).")
                tool_problems.append(
                    "Kein Browser verfügbar (weder Playwright-Chromium noch Chrome/Chromium-Binary) — es wurden KEINE Web-Screenshots aufgenommen. "
                    "Das ist ein Umgebungsfehler von Game Sight, kein Befund über das Spiel."
                )
            else:
                for i, budget in enumerate((2000, 6000), start=1):
                    prof = work_base / f"chrome_prof_{i}_{os.getpid()}_{time.time_ns()}"
                    prof.mkdir(parents=True, exist_ok=True)
                    fp = shots_dir / f"cli_{i:02d}.png"
                    cmd = [
                        chrome_use, "--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
                        "--disable-gpu-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
                        "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist",
                        f"--user-data-dir={prof}", f"--window-size={w},{h}",
                        f"--virtual-time-budget={budget}", f"--screenshot={fp}", url,
                    ]
                    rc, out, err, to = run_proc(cmd, cwd=work_base, env=env, timeout_s=35, log_file=log_dir / f"chrome_cli_{i}.log")
                    if fp.exists() and fp.stat().st_size > 0:
                        st = analyze_image(fp)
                        records.append({
                            "tag": "web", "label": f"CLI-Budget {budget}ms", "shot_file": fp.name,
                            "png_path": str(fp.resolve()), "has_image": True, "loaded": True,
                            "gruppe": f"Web (CLI {budget}ms)", "anlass": f"Chromium --screenshot mit virtual-time-budget={budget}ms (timeout={to}, rc={rc}).",
                            "image_stats": {k: v for k, v in st.items() if not k.startswith("_")},
                        })
                    else:
                        # Hilfreiche stderr-Meldung sichern:
                        logf = log_dir / f"chrome_cli_{i}.log"
                        tail = logf.read_text(encoding="utf-8", errors="replace")[-500:] if logf.exists() else ""
                        notes.append(f"Chromium-CLI Screenshot {i} lieferte kein Bild (rc={rc}, timeout={to}): {tail[-300:]}")
            # Dedup html-Dateien aus Fällen mit 0 index.html nicht nötig hier
        # Server-404 und Playwright-Antworten in ein einheitliches, dedupliziertes Format bringen:
        normalized_http: List[Any] = []
        seen_paths = set()
        # Zuerst lokale Server-Einträge (präziser Pfad), dann Playwright-Antworten (falls Pfad neu):
        ordered_he = [x for x in http_errors if "path" in x] + [x for x in http_errors if "url" in x]
        for he in ordered_he:
            if "path" in he:
                p_part = he.get("path", "")
                code_n = he.get("code")
            else:
                p_part = he.get("url", "")
                code_n = he.get("status")
            clean_p = p_part.split("?", 1)[0]
            if clean_p.endswith("/favicon.ico"):
                # Browser fordern favicon.ico automatisch an — kein echtes Spielproblem:
                continue
            if clean_p in seen_paths:
                continue
            seen_paths.add(clean_p)
            normalized_http.append(f"HTTP {code_n} für Pfad/URL: {p_part}")

        # Sehr wichtig für Web-Spiele mit Pixi/Three: WebGL-Check
        warnings_report.extend(notes)

        all_html = [str(p.relative_to(iso)) for p in iso.rglob("*.html") if ".godot" not in str(p)][:20]
        return {
            "engine": "web", "served_dir": str(served_dir), "served_subdir": served_rel,
            "build_info": build_info, "warnings_report": warnings_report, "web_notes": notes,
            "records": records,
            "js_errors": js_errors, "console_errors": console_errors,
            "http_errors": normalized_http, "request_failures": req_failures,
            "browser_backend": browser_backend,
            "web_boot_s": locals().get("web_boot_s", 0.0),
            "chrome_binary_used": chrome_bin, "url_local": url,
            "resolution_used": [w, h], "all_html_found": all_html,
            "tool_problems": tool_problems, "work_base": str(work_base),
        }
    finally:
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass


# ============================================================================
# Berichte, Offline-Galerie und Hauptfunktion
# ============================================================================

def _img_data_uri(path_str: str, max_w: int = 900, quality: int = 80) -> str:
    import base64 as _b64
    p = Path(path_str)
    if not p.exists():
        return ""
    try:
        from PIL import Image  # type: ignore
        with Image.open(p) as im:
            im = im.convert("RGB")
            if im.width > max_w:
                nh = int(im.height * (max_w / float(im.width)))
                im = im.resize((max_w, max(1, nh)), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=quality)
            return "data:image/jpeg;base64," + _b64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        try:
            raw = p.read_bytes()
            if len(raw) > 1_200_000:
                return ""
            mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
            return f"data:{mime};base64," + _b64.b64encode(raw).decode("ascii")
        except Exception:
            return ""


import io  # noqa: E402  (für BytesIO in _img_data_uri)


def _html_esc(s: Any) -> str:
    t = str(s if s is not None else "")
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


SHEET_SUFFIXES = ("_kontaktblatt.jpg", "_kontaktblatt.jpeg", "_kontaktblatt.png")


def remove_stale_outputs(out_dir: Path, keep_shots: "set[Path]", keep_sheets: "set[Path]",
                         remove_sheets: bool) -> Dict[str, int]:
    """Entfernt Bilder eines **früheren** Laufs im selben Ausgabeordner (Standard-ordner wird wiederverwendet!).

    Ohne das blieb z. B. `02_kontaktblatt.jpg` eines Laufs mit 12 Bildern liegen, wenn der nächste Lauf nur
    ein Blatt erzeugt — ein Agent, der den Ordner zeigt, präsentierte dann **alte** Bilder als aktuell.
    Es werden ausschließlich eigene Bilddateien angefasst (nie `report.json`, `logs/`, die Sperre o. Ä.),
    und nur, wenn der aktuelle Lauf mindestens ein Bild/Blatt hat (sonst bleibt der alte Stand erhalten).
    """
    # v1.4.50: Was nicht gelöscht werden konnte (Rechte, gesperrte Datei unter Windows), wird gesammelt.
    # Vorher verschluckte `except OSError: continue` den Fehlschlag: der Bericht sagte „stale_removed: 0“
    # und die alten Bilder lagen weiter im Ordner — als wären sie das Ergebnis dieses Laufs.
    removed = {"shots": 0, "sheets": 0, "failed": []}
    shots_dir = out_dir / "shots"
    if keep_shots and shots_dir.is_dir():
        for p in list(shots_dir.iterdir()):
            try:
                if not p.is_file() or p.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                    continue
                if p.resolve() in keep_shots:
                    continue
                p.unlink()
                removed["shots"] += 1
            except OSError:
                removed["failed"].append(p.name)
                continue
    if remove_sheets and keep_sheets:
        for p in list(out_dir.iterdir()):
            try:
                if not p.is_file() or not p.name.lower().endswith(SHEET_SUFFIXES):
                    continue
                if p.resolve() in keep_sheets:
                    continue
                p.unlink()
                removed["sheets"] += 1
            except OSError:
                removed["failed"].append(p.name)
                continue
    return removed


# ---------------------------------------------------------------------------
# Berichtsdaten entschärfen (v1.4.17)
# ---------------------------------------------------------------------------
# `res` und `src_info` kommen aus dem Lauf selbst. Ein einzelnes unbrauchbares Feld
# (None statt Diktat, Zahl statt Pfad, Zeichenkette statt Liste) darf nicht den
# **gesamten** Bericht kosten: dann gäbe es kein Markdown, kein report.json, keine Galerie
# — obwohl die Screenshots längst auf der Platte liegen. Alles wird deshalb vor dem
# Schreiben normalisiert; jede Korrektur erscheint als Hinweis im Bericht.
_RECORD_STR_FIELDS = (
    "gruppe", "anlass", "label", "active_scene", "requested_scene", "web_title", "web_body_text",
    "cam_note", "error_msg", "klick_ergebnis", "rendering", "tag", "source", "suchbegriff",
)
_SOURCE_STR_FIELDS = ("source_type", "original_path", "found_at", "repo_url", "zip", "url", "ref", "demo")


def _r_str(value: Any) -> str:
    """Macht aus beliebigen Werten einen harmlosen Text (nie eine Ausnahme)."""
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    if isinstance(value, bool):
        return "ja" if value else "nein"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, Path):
        return str(value)
    return f"[unbrauchbarer Wert: {type(value).__name__}]"


def _r_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "ja", "yes", "ok")
    return bool(value)


def _r_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _r_str_list(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value] if value else []
    if not isinstance(value, (list, tuple)):
        return []
    return [x for x in (_r_str(v) for v in value) if x]


def _r_obj_list(value: Any, text_key: str = "message") -> List[Dict[str, Any]]:
    """Liste von Diktaten; ein Text/None an dieser Stelle wird zu einem Diktat mit `text_key`."""
    if isinstance(value, (str, int, float)):
        return [{text_key: _r_str(value)}]
    if not isinstance(value, (list, tuple)):
        return []
    out: List[Dict[str, Any]] = []
    for item in value:
        if isinstance(item, dict):
            out.append(dict(item))
        elif item is not None:
            out.append({text_key: _r_str(item)})
    return out


def _clean_record(rec: Any, note: Any) -> Dict[str, Any]:
    if not isinstance(rec, dict):
        note("Ein Eintrag der Aufnahme-Datensätze war kein Diktat und wird als „nicht aufgenommen“ geführt.")
        return {"has_image": False, "error_msg": f"Ungültiger Datensatz ({type(rec).__name__}) verworfen"}
    rec = dict(rec)
    png = rec.get("png_path")
    if png is not None and not isinstance(png, (str, Path)):
        note("Ein Bildpfad war kein Pfad — der Datensatz gilt als „nicht aufgenommen“.")
        rec["png_path"] = ""
        rec["has_image"] = False
    if png is not None:
        rec["png_path"] = _r_str(png)
    rec["has_image"] = _r_bool(rec.get("has_image"))
    for key in _RECORD_STR_FIELDS:
        if key in rec and not isinstance(rec[key], str):
            rec[key] = _r_str(rec[key])
    if "ui_texts" in rec:
        rec["ui_texts"] = _r_str_list(rec["ui_texts"])
    if "scene_errors" in rec:
        rec["scene_errors"] = _r_obj_list(rec["scene_errors"])
    if "image_stats" in rec:
        rec["image_stats"] = _r_dict(rec["image_stats"])
    return rec


def _clean_run(run: Any, note: Any) -> Dict[str, Any]:
    if not isinstance(run, dict):
        note("Ein Lauf-Eintrag (z. B. Start/Klick) war kein Diktat und wurde verworfen.")
        return {"tag": "", "log_analysis": {}}
    run = dict(run)
    for key in ("tag", "label", "scene", "requested_scene"):
        if key in run and not isinstance(run[key], str):
            run[key] = _r_str(run[key])
    la = run.get("log_analysis")
    if la is not None and not isinstance(la, dict):
        note("Die Log-Auswertung eines Laufs war kein Diktat und wurde verworfen.")
        la = {}
    la = dict(la or {})
    if la:
        la["errors"] = _r_obj_list(la.get("errors"))
        for err in la["errors"]:
            for key in ("kind", "message", "location"):
                err[key] = _r_str(err.get(key))
            try:
                err["count"] = int(err.get("count", 1))
            except (TypeError, ValueError):
                err["count"] = 1
            err["segments"] = _r_str_list(err.get("segments"))
        la["missing_resources"] = _r_str_list(la.get("missing_resources"))
    run["log_analysis"] = la
    return run


def sanitize_report_input(
    res: Any, src_info: Any, elapsed_s: Any
) -> Tuple[Dict[str, Any], Dict[str, Any], float, List[str]]:
    """Normalisiert die Rohdaten eines Laufs so, dass `write_reports` nie daran scheitert."""
    notes: List[str] = []

    def note(msg: str) -> None:
        if msg not in notes:
            notes.append(msg)

    if not isinstance(res, dict):
        note("Das Lauf-Ergebnis war kein Diktat — der Bericht wird leer aufgebaut.")
        res = {}
    else:
        res = dict(res)
    if not isinstance(src_info, dict):
        note("Die Quell-Information war kein Diktat — die Quelle wird als unbekannt gemeldet.")
        src_info = {}
    else:
        src_info = dict(src_info)

    try:
        elapsed = float(elapsed_s)
        if elapsed != elapsed or elapsed in (float("inf"), float("-inf")):
            raise ValueError("keine endliche Zahl")
    except (TypeError, ValueError):
        note("Die Laufzeit war keine sinnvolle Zahl — im Bericht steht 0 s.")
        elapsed = 0.0

    # Diktate, auf die sich der Bericht verlässt:
    for key in ("project_meta", "import_info", "csharp_info", "dry_run_info", "render_info"):
        value = res.get(key)
        if key not in res:
            res[key] = {}
        elif not isinstance(value, dict):
            if value is None:
                note(f"Feld „{key}“ war leer (None) — der Bericht arbeitet ohne diese Angaben.")
            else:
                note(f"Feld „{key}“ hatte einen unbrauchbaren Typ ({type(value).__name__}) und wurde verworfen.")
            res[key] = {}
    if res.get("env_for_tools") is not None and not isinstance(res.get("env_for_tools"), dict):
        note("Die Werkzeug-Umgebung war kein Diktat — sie wird neu gebaut.")
        res.pop("env_for_tools", None)

    wb = res.get("work_base")
    if wb is not None and not isinstance(wb, (str, Path)):
        note("Der Arbeitsordner war kein Pfad — es wird der System-Temp-Ordner genutzt.")
        res["work_base"] = None

    for key in ("godot_bin", "godot_version_str", "render_method_used", "browser_backend",
                "resolution_used", "engine"):
        if not isinstance(res.get(key), str):
            res[key] = _r_str(res.get(key))
    # Diese Listen liest der Bericht immer — fehlende Schlüssel wären ein KeyError.
    for key in ("warnings_report", "http_errors", "request_failures", "tool_problems"):
        res[key] = _r_str_list(res.get(key))
    for key in ("js_errors", "console_errors"):
        res[key] = _r_obj_list(res.get(key), "text" if key == "console_errors" else "message")

    recs = res.get("records")
    if recs is None:
        if "records" in res:
            note("Die Aufnahme-Datensätze waren leer (None) — der Lauf gilt als „nichts aufgenommen“.")
        res["records"] = []
    elif not isinstance(recs, (list, tuple)):
        note("Die Aufnahme-Datensätze waren keine Liste — der Lauf gilt als „nichts aufgenommen“.")
        res["records"] = []
    else:
        res["records"] = [_clean_record(r, note) for r in recs]
    runs = res.get("runs")
    if runs is not None and not isinstance(runs, (list, tuple)):
        note("Die Lauf-Einträge waren keine Liste — Start/Klick-Läufe fehlen im Bericht.")
        runs = []
    res["runs"] = [_clean_run(r, note) for r in _r_obj_list(runs, "tag")]

    for key in _SOURCE_STR_FIELDS:
        if key in src_info and not isinstance(src_info[key], str):
            src_info[key] = _r_str(src_info[key])
        if key in src_info and isinstance(src_info[key], str):
            # v1.4.29: Verteidigung in der Tiefe — auch ein roh übergebenes Feld verliert bekannte
            # Geheimnisse (z. B. wenn ein Aufrufer src_info selbst zusammenbaut).
            src_info[key] = scrub_secrets(src_info[key])
    if "copy_skipped_entries" in src_info:
        src_info["copy_skipped_entries"] = _r_str_list(src_info["copy_skipped_entries"])

    res["__report_notes__"] = notes
    return res, src_info, elapsed, notes


def write_reports(
    out_dir: Path,
    args: argparse.Namespace,
    src_info: Dict[str, Any],
    res: Dict[str, Any],
    elapsed_s: float,
) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    res, src_info, elapsed_s, _notes = sanitize_report_input(res, src_info, elapsed_s)
    engine = res.get("engine") or getattr(args, "engine", "godot") or "godot"
    if engine not in ("godot", "web"):
        engine = getattr(args, "engine", None) if getattr(args, "engine", None) in ("godot", "web") else "godot"
    records_all: List[Dict[str, Any]] = res["records"]
    with_img = [r for r in records_all if r.get("has_image") and r.get("png_path") and Path(r["png_path"]).exists()]
    # v1.4.55: Eine Datei, die es gibt, ist noch kein Bild. Ein mitten im Schreiben abgebrochener Lauf
    # (oder eine volle Platte) hinterlässt 0-Byte-PNGs. Sie wurden als „echte Screenshots“ gezählt und in
    # der Galerie angeboten — ein Agent, der sie öffnet, sieht nichts und hält es für ein leeres Spiel.
    broken_shots: List[str] = []
    _ok_shots = []
    for _r in with_img:
        try:
            if Path(str(_r.get("png_path"))).stat().st_size == 0:
                broken_shots.append(Path(str(_r.get("png_path"))).name)
                continue
        except OSError:
            broken_shots.append(Path(str(_r.get("png_path"))).name)
            continue
        _ok_shots.append(_r)
    with_img = _ok_shots
    without_img = [r for r in records_all if r not in with_img]
    # Alte Einzelbilder aus früheren Läufen im selben Ordner entfernen (nur wenn dieser Lauf Bilder hat).
    stale = remove_stale_outputs(
        out_dir,
        keep_shots={Path(str(r.get("png_path"))).resolve() for r in with_img if r.get("png_path")},
        keep_sheets=set(),
        remove_sheets=False,
    )

    # v1.4.48: Hat dieser Lauf keine Bilder, bleiben die Bilder eines früheren Laufs absichtlich liegen
    # (so war es gedacht — ein Lauf ohne Bilder soll den alten Stand nicht löschen). Bisher sagte der
    # Bericht dann „0 Screenshots“ und verwies trotzdem auf `shots/` als „alle Einzelbilder“: ein Agent
    # hätte fremde Bilder als Ergebnis dieses Laufs präsentiert. Jetzt wird der Unterschied benannt.
    # v1.4.50: Jetzt immer — auch ein Lauf **mit** eigenen Bildern kann alte Dateien dagelassen haben,
    # weil das Löschen scheiterte. „Alt“ heißt: nicht Teil dieses Laufs (Vergleich über aufgelöste Pfade).
    _keep_shot_paths = {Path(str(r.get("png_path"))).resolve() for r in with_img if r.get("png_path")}
    leftover_shots: List[str] = []
    try:
        leftover_shots = sorted(
            f.name for f in (out_dir / "shots").iterdir()
            if f.is_file() and f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
            and f.resolve() not in _keep_shot_paths)
    except OSError:
        leftover_shots = []
    stale_failed = list(stale.get("failed") or [])
    # v1.4.51: Gibt es überhaupt eine Logdatei? Der Bericht nannte `logs/` „vollständige Logs“ und
    # konnte zugleich „keine Fehler in den Läufen gefunden“ behaupten, ohne eine einzige Datei
    # ausgewertet zu haben (z. B. Web ohne Browser: `logs/` ist leer, `runs` ist leer).
    try:
        _log_entries = sorted((f.name, f.stat().st_size) for f in (out_dir / "logs").iterdir() if f.is_file())
    except OSError:
        _log_entries = []
    log_files = [name for name, _size in _log_entries]
    log_bytes = sum(size for _name, size in _log_entries)
    # v1.4.52: „Log vorhanden“ ist nicht dasselbe wie „Log ausgewertet“. Eine 0-Byte-Datei (oder ein
    # Satz davon) ist genauso beweislos wie ein leeres Verzeichnis — ein abgebrochener Lauf hinterlässt
    # genau das. Nur Dateien mit Inhalt zählen als auswertbar.
    log_files_empty = [name for name, size in _log_entries if size == 0]
    # v1.4.54: Endet eine Logdatei ohne Zeilenumbruch, wurde der Prozess womöglich mitten im Schreiben
    # abgebrochen — der letzte Eintrag kann abgeschnitten sein. Erkennbar ist nur das fehlende
    # Zeilenende (jedes andere Werkzeug kann genauso schreiben), deshalb wird es als *möglich* gemeldet.
    log_files_unterminated: List[str] = []
    for _name, _size in _log_entries:
        if _size == 0:
            continue
        try:
            with (out_dir / "logs" / _name).open("rb") as _fh:
                _fh.seek(-1, 2)
                if _fh.read(1) not in (b"\n", b"\r"):
                    log_files_unterminated.append(_name)
        except OSError:
            continue

    logs_usable = any(size > 0 for _name, size in _log_entries)
    # Nur behaupten, wenn wir wissen, was wir geschrieben haben (leere Registry = kein Lauf in diesem
    # Prozess, z. B. direkter Aufruf von write_reports in Tests).
    logs_foreign = ([n for n in log_files if n not in _LOG_FILES_WRITTEN]
                    if _RUN_ATTEMPTED else [])

    items_for_sheet: List[Dict[str, Any]] = []
    rec_to_num: Dict[int, int] = {}
    for idx, r in enumerate(with_img, start=1):
        rec_to_num[id(r)] = idx
        if engine == "godot":
            tag = r.get("tag", "")
            if tag == "start":
                cap = f"Start F{r.get('frame', 0)} · {short_scene_label(r.get('active_scene', ''), 17)}"
            elif tag == "click":
                pre = "vor Klick" if r.get("ist_vor_klick", "vor" in str(r.get("gruppe", "")).lower()) else "nach Klick"
                cap = f"{pre} F{r.get('frame', 0)}"
            else:
                sc = r.get("requested_scene") or r.get("active_scene") or ""
                cap = short_scene_label(sc, 25) or r.get("label", "Szene")
        else:
            cap = str(r.get("label", f"Bild {idx}"))[:28]
        items_for_sheet.append({"path": r["png_path"], "caption": cap})

    godot_bin_for_fb = res.get("godot_bin", "")
    env_fb = res.get("env_for_tools") or make_isolated_env(Path(res.get("work_base") or tempfile.gettempdir()))
    wb = Path(res.get("work_base") or tempfile.gettempdir())
    sheet_paths: List[str] = []
    sheet_problems: List[str] = []  # v1.4.34: Begründung landet im Bericht, nicht nur im Log
    legend: Dict[int, Dict[str, Any]] = {i: it for i, it in enumerate(items_for_sheet, 1)}
    if items_for_sheet:
        sheet_paths, legend = make_contact_sheets(items_for_sheet, out_dir, godot_bin_for_fb, env_fb, wb,
                                                  problems=sheet_problems)
        # Alte Kontaktblätter früherer Läufe wegräumen — nur wenn dieser Lauf selbst welche erzeugt hat.
        stale_sheets = remove_stale_outputs(out_dir, keep_shots=set(),
                                            keep_sheets={Path(p).resolve() for p in sheet_paths},
                                            remove_sheets=True)
        stale["shots"] += stale_sheets["shots"]
        stale["sheets"] += stale_sheets["sheets"]
        stale["failed"] = list(stale.get("failed") or []) + list(stale_sheets.get("failed") or [])

    # v1.4.49: Dasselbe für Kontaktblätter. Ein Blatt eines früheren Laufs bleibt liegen, wenn dieser
    # Lauf keins erzeugt (oder keins erzeugen kann, z. B. ohne Pillow) — im Ordner heißt es aber wie ein
    # Ergebnis dieses Laufs. Der Bericht nannte es bisher nirgends.
    _current_sheets = {Path(str(sp)).resolve() for sp in sheet_paths} if sheet_paths else set()
    leftover_sheets: List[str] = []
    try:
        for f in sorted(out_dir.iterdir()):
            if f.is_file() and f.name.lower().endswith(SHEET_SUFFIXES) \
                    and f.resolve() not in _current_sheets:
                leftover_sheets.append(f.name)
    except OSError:
        leftover_sheets = []

    legend_map: List[Dict[str, Any]] = []
    for r in with_img:
        rr = dict(r)
        rr["kachel_nr"] = rec_to_num[id(r)]
        legend_map.append(rr)

    # Fehler sammeln (sauber aufbereitet):
    all_problems: List[Dict[str, str]] = []

    def add_prob(cat: str, msg: str, loc: str = "") -> None:
        msg = (msg or "").strip()
        if not msg:
            return
        all_problems.append({"category": cat, "message": msg[:400], "location": (loc or "")[:240]})

    warnings_list: List[str] = list(res["warnings_report"])
    if leftover_shots:
        _own_txt = (f"dieser Lauf hat {len(with_img)} eigene(s) Bild(er) erzeugt — die genannten gehören "
                    f"nicht dazu" if with_img else "dieser Lauf hat 0 Screenshots erzeugt")
        _why = (" Sie konnten nicht gelöscht werden — vermutlich Rechte oder eine gesperrte Datei."
                if stale_failed else "")
        warnings_list.append(
            f"In `shots/` liegen {len(leftover_shots)} Bild(er) aus einem **früheren** Lauf, die NICHT "
            f"zu diesem Lauf gehören ({', '.join(leftover_shots[:3])}"
            f"{' …' if len(leftover_shots) > 3 else ''}) — {_own_txt}.{_why} Bitte nicht als Ergebnis "
            f"dieses Laufs zeigen.")
    # v1.4.60: Ein abgebrochener Fingerabdruck ist kein vollständiger Beleg.
    _fp_trunc = [bool((src_info.get(k) or {}).get("truncated"))
                 for k in ("original_fingerprint_before", "original_fingerprint_after")]
    if any(_fp_trunc):
        warnings_list.append(
            "Der Fingerabdruck deines Originalprojekts wurde bei 200 000 Dateien **abgebrochen** — der "
            "Beleg „unverändert“ deckt nur diesen Teil ab, der Rest des Ordners wurde NICHT verglichen.")
    if broken_shots:
        warnings_list.append(
            "**" + str(len(broken_shots)) + " aufgenommene Bilddatei(en) sind 0 Byte oder nicht lesbar** ("
            + ", ".join(broken_shots) + "). Sie zeigen nichts und zählen NICHT als Screenshots — behandle "
            "sie nicht als „das Spiel ist leer“, sondern als fehlgeschlagene Aufnahme (Platte voll, "
            "Prozess abgebrochen).")
    if log_files_unterminated:
        warnings_list.append(
            "Bei " + str(len(log_files_unterminated)) + " Logdatei(en) fehlt der abschließende "
            "Zeilenumbruch (" + ", ".join(log_files_unterminated) + "). Das ist typisch für einen hart "
            "beendeten Prozess — der letzte Eintrag kann abgeschnitten sein, und was danach kam, fehlt "
            "in der Auswertung.")
    if logs_foreign:
        warnings_list.append(
            "In `logs/` liegen " + str(len(logs_foreign)) + " Datei(en), die dieser Lauf NICHT "
            "geschrieben hat: " + ", ".join(logs_foreign) + ". Sie stammen aus einem früheren Lauf — "
            "wer darin liest, liest einen fremden Lauf und schreibt dessen Fehler diesem Spiel zu. "
            "Lösche sie oder nutze einen frischen `--out`-Ordner.")
    if not logs_usable:
        if log_files:
            warnings_list.append(
                "In `logs/` liegen nur **0-Byte-Datei(en)** (" + ", ".join(log_files_empty) + ") — sie "
                "wurden NICHT ausgewertet. Aussagen über Fehler in Engine-/Browser-Logs beruhen damit auf "
                "keiner Zeile Text — sie gelten nur für das, was die Engine selbst zurückgemeldet hat. "
                "Ein 0-Byte-Log ist typisch für einen Lauf, der beim Start abgebrochen ist.")
        else:
            warnings_list.append(
                "Es wurde **keine Logdatei** geschrieben (`logs/` ist leer). Aussagen über Fehler in "
                "Engine-/Browser-Logs beruhen damit auf keiner Datei — sie gelten nur für das, was die "
                "Engine selbst zurückgemeldet hat.")
    # Nur, was oben noch nicht genannt wurde (z. B. nicht löschbare Kontaktblätter) — sonst stünde
    # dieselbe Datei zweimal im Bericht.
    _failed_unlisted = [n for n in stale_failed if n not in leftover_shots and n not in leftover_sheets]
    if _failed_unlisted:
        warnings_list.append(
            f"{len(_failed_unlisted)} Datei(en) eines früheren Laufs konnten nicht entfernt werden "
            f"({', '.join(_failed_unlisted[:3])}{' …' if len(_failed_unlisted) > 3 else ''}). Sie liegen "
            f"weiter im Ausgabeordner, obwohl sie nicht zu diesem Lauf gehören.")
    if leftover_sheets:
        warnings_list.append(
            f"Im Ausgabeordner liegen {len(leftover_sheets)} Kontaktblatt-Datei(en) aus einem "
            f"**früheren** Lauf ({', '.join(leftover_sheets[:3])}"
            f"{' …' if len(leftover_sheets) > 3 else ''}). Sie zeigen NICHT diesen Lauf.")

    # v1.4.34: Der Bericht verweist bei fehlendem Kontaktblatt auf „Fehler/Hinweise“ — dort muss die
    # Begründung auch stehen. Vorher ging sie ausschließlich über log() an die Konsole (im JSON-Modus
    # nach stderr) und fehlte in report.json/galerie.html/BERICHT_FUER_AGENTEN.md.
    warnings_list.extend(sheet_problems)
    if _notes:
        warnings_list.append(
            "Der Bericht enthielt unbrauchbare Rohdaten (" + str(len(_notes)) + " Korrektur(en), z. B. "
            + _notes[0] + "). Der Bericht wurde trotzdem geschrieben — Details unter `report_notes`."
        )
    pg = res["project_meta"]
    if pg.get("low_processor_mode"):
        warnings_list.append(
            "Im Projekt ist 'application/run/low_processor_mode=true' eingetragen (typisch für UI-Tools!). "
            "Godot würde dann im Leerlauf keine neuen Frames zeichnen. Die Game-Sight-Probe hat dies im Testlauf automatisch deaktiviert (OS.set_low_processor_usage_mode(false))."
        )
    if engine == "godot" and str(pg.get("rendering_method", "")) != "gl_compatibility" and str(res["render_method_used"]).find("gl_compatibility") >= 0:
        warnings_list.append(
            f"Das Projekt ist ursprünglich für '{pg.get('rendering_method')}' konfiguriert. Damit es ohne echte GPU zuverlässig auf CPU (llvmpipe) rendert, "
            f"rendert Game Sight standardmäßig mit 'gl_compatibility' (OpenGL 3.3 / Mesa llvmpipe). Einzelne moderne Shader oder Beleuchtung können sich deshalb vom Zielrenderer unterscheiden."
        )

    # Haupt- und Klicklauf-Fehler deduplizieren:
    run_errs: Dict[str, Dict[str, Any]] = {}
    if engine == "godot":
        for run in res["runs"]:
            tname = run.get("tag", "")
            la = run.get("log_analysis") or {}
            for e in la.get("errors", []):
                kind_e = e.get("kind") or "Fehler"
                msg_e = e.get("message") or ""
                k = kind_e + "|" + msg_e[:180] + "|" + (e.get("location") or "")
                label_e = f"[Lauf '{tname}'] {kind_e}: {msg_e}"
                if k not in run_errs:
                    run_errs[k] = {"message": label_e, "loc": e.get("location", ""), "count": e.get("count", 1), "segs": list(e.get("segments", []))}
                else:
                    run_errs[k]["count"] += int(e.get("count", 1))
                    for sg in e.get("segments", []):
                        if sg not in run_errs[k]["segs"]:
                            run_errs[k]["segs"].append(sg)
            for mres in la.get("missing_resources", [])[:10]:
                add_prob("Nicht gefundene Ressourcen (im Lauf)", mres, tname)
        for v in run_errs.values():
            segs = [s for s in v["segs"] if s not in ("__start_oder_hauptszene__", "")]
            seg_note = f" (Log-Abschnitt: {', '.join(segs[:2])})" if segs else ""
            add_prob("Fehler im laufenden Spiel (Start/Klick)", v["message"] + seg_note, v["loc"])
        for im_err in _r_obj_list(res["import_info"].get("errors"))[:18]:
            add_prob("Fehler beim Import (--headless --import)", _r_str(im_err.get("message")), _r_str(im_err.get("location")))
        for mr in _r_str_list(res["import_info"].get("missing_resources"))[:10]:
            add_prob("Beim Import nicht gefundene Ressource", mr)
        for ce in _r_obj_list(res["csharp_info"].get("errors"))[:25]:
            add_prob("C#-Kompilierfehler (dotnet build auf Kopie)", ce.get("msg", ""), ce.get("file", ""))
    elif engine == "web":
        seen_msg = set()
        for e in res["js_errors"]:
            m = e.get("message", "")
            if m and m not in seen_msg:
                seen_msg.add(m)
                add_prob("JavaScript-Fehler (uncaught / pageerror)", m)
        for e in res["console_errors"]:
            m = e.get("text", "")
            # 'Failed to load resource' oft schon in http_errors:
            if m and m not in seen_msg:
                seen_msg.add(m)
                add_prob("Browser-Konsole: console.error", m, e.get("location", ""))
        for h in res["http_errors"]:
            add_prob("HTTP-Fehler / fehlende Datei (404 usw.)", h)
        for rf in res["request_failures"][:20]:
            add_prob("Netzwerk-Anfrage fehlgeschlagen", rf)
    else:
        for w in res["warnings_report"]:
            add_prob("Vorbereitung / Quelle", w)

    for tp in res["tool_problems"]:
        add_prob("Game Sight konnte nicht aufnehmen (Umgebung/Werkzeug)", tp)

    # Per-Szene Stichproben-Zusammenfassung (auch für scene_errors aus Batch):
    scene_table: List[Dict[str, Any]] = []
    for r in records_all:
        if r.get("tag") == "stichprobe":
            entry = {
                "requested_scene": r.get("requested_scene", ""),
                "loaded": bool(r.get("has_image")),
                "active_scene": r.get("active_scene", ""),
                "kachel": rec_to_num.get(id(r), 0),
                "ui_texts": [str(x).replace("\n", " ") for x in (r.get("ui_texts") or [])[:8]],
                "error_msg": r.get("error_msg", "") if not r.get("has_image") else "",
                "errors": (r.get("scene_errors") or [])[:6],
                "cam_note": r.get("cam_note", ""),
            }
            scene_table.append(entry)
            if r.get("scene_errors") and entry["errors"]:
                # Script-Fehler beim Laden genau dieser Szene sichtbar in Szenen-Tabelle UND im Fehlerblock markieren:
                pass

    proj_summary = {
        "version": VERSION,
        "elapsed_s": round(elapsed_s, 2),
        "engine": engine,
        "out_dir": str(out_dir.resolve()),
        "source_info": src_info,
        "source_hint_orig_path": _r_str(src_info.get("original_path") or src_info.get("found_at") or src_info.get("repo_url") or src_info.get("zip")) or "automatisch gesucht",
        "report_notes": list(res.get("__report_notes__") or []),
        "godot_binary": res.get("godot_bin", ""),
        "godot_version": res.get("godot_version_str", ""),
        "render_method": res.get("render_method_used") or f"Browser ({res.get('browser_backend', '')})",
        "resolution": res.get("resolution_used"),
        "screenshots_count": len(with_img),
        "contact_sheets": [str(Path(p).resolve()) for p in sheet_paths],
        "stale_removed": {"shots": stale.get("shots", 0), "sheets": stale.get("sheets", 0)},
        "stale_remove_failed": stale_failed,
        "log_files": log_files,
        "log_bytes": log_bytes,
        "log_files_empty": log_files_empty,
        "log_files_foreign": logs_foreign,
        "log_files_unterminated": log_files_unterminated,
        "broken_shots": broken_shots,
        "stale_shots_from_earlier_runs": {"count": len(leftover_shots),
                                          "files": leftover_shots[:20]},
        "stale_sheets_from_earlier_runs": {"count": len(leftover_sheets),
                                           "files": leftover_sheets[:20]},
        "warnings": warnings_list,
        "problems": all_problems,
        "problem_counts_by_cat": {},
        "records": legend_map,
        "not_rendered_records": [{k: v for k, v in r.items() if k != "image_stats"} for r in without_img],
        "scene_table": scene_table,
        "details": {k: v for k, v in res.items() if k not in ("records", "env_for_tools")},
    }
    pcats: Dict[str, int] = {}
    for pr in all_problems:
        pcats[pr["category"]] = pcats.get(pr["category"], 0) + 1
    proj_summary["problem_counts_by_cat"] = pcats

    # ---- Markdown-Bericht (primär für die KI, auch für Menschen lesbar) ----
    # Alle Texte aus dem untersuchten Spiel (Szenennamen, UI-Texte, Fehlermeldungen, Projektname)
    # sind NICHT vertrauenswürdig: ohne Entschärfung landet z. B. "<img onerror=…>" ungefiltert im
    # Markdown, das ein Mensch oder ein Viewer rendert (v1.4.6). `_md`/`_md_cell` entschärfen
    # spitze Klammern, Backticks (brechen Code-Spans auf) und Zeilenumbrüche.
    def _md(text: Any, max_len: int = 200) -> str:
        return md_plain(str(text if text is not None else "").replace("`", "'"), max_len)

    def _md_cell(text: Any, max_len: int = 200) -> str:
        return _md(text, max_len).replace("|", "/")

    md: List[str] = []
    _proj_name_md = md_plain(res["project_meta"].get("name") or Path(_r_str(proj_summary["source_hint_orig_path"]) or "Projekt").name, 120)
    md.append(f"# Game Sight — Sichtungsbericht ({_proj_name_md})")
    md.append("")
    md.append(f"- **Engine:** {('Godot ' + res.get('godot_version_str', '') if engine == 'godot' else ('Web/HTML5 (' + res.get('browser_backend', '') + ')'))}")
    md.append(f"- **Quelle:** `{proj_summary['source_hint_orig_path']}`")
    _orig_note = original_untouched_note(src_info)
    md.append(f"- **Wie untersucht:** Ausschließlich auf einer **isolierten Kopie** (`{src_info.get('original_path') and 'Kopie aus --project' or 'Arbeitskopie in /var/tmp'}`)! {_orig_note}")
    _src_txt = ("aus Logs (gruppiert siehe unten)" if logs_usable
                else ("aus der Engine-Rückmeldung — es gibt KEINE auswertbare Logdatei (nur 0 Byte; gruppiert siehe unten)"
                      if log_files else
                      "aus der Engine-Rückmeldung — es gibt KEINE Logdatei (gruppiert siehe unten)"))
    md.append(f"- **Ergebnis in Zahlen:** **{len(with_img)} echte Screenshots** auf **{len(sheet_paths)} Kontaktblatt/Blättern**, {len(all_problems)} gemeldete Fehlermeldung(en) {_src_txt}, Laufzeit **{round(elapsed_s, 1)} s**.")
    md.append(f"- **Render-Weg:** `{proj_summary['render_method']}` bei Auflösung `{res.get('resolution_used')}` (2D/3D-Echtzeil-Pixel aus dem laufenden Viewport, nicht simulierte Mockups!).")
    if stale.get("shots") or stale.get("sheets"):
        md.append(f"- **Aufgeräumt:** {stale.get('shots', 0)} veraltete(s) Einzelbild(er) und "
                  f"{stale.get('sheets', 0)} Kontaktblatt/Kontaktblätter aus **früheren Läufen** im selben "
                  f"Ausgabeordner entfernt — sonst hielte man alte Bilder für aktuelle. "
                  f"(Der Ordner `shots/` enthält jetzt ausschließlich Bilder **dieses** Laufs.)")
    md.append("")

    md.append("## 1. JETZT SEHEN — Anleitung für den KI-Agenten (unbedingt lesen!)")
    md.append("")
    if sheet_paths:
        md.append("Du hast das Spiel **nicht** als Code behandelt, sondern es gerendert. Jetzt musst du dir die Bilder auch wirklich **in deinen Kontext laden**:")
        md.append("")
        md.append("1. Rufe jetzt dein **Werkzeug zum Lesen von Dateien/Bildern (`read_file`)** auf den folgenden **absoluten Pfad(en)** auf:")
        for sp in sheet_paths:
            md.append(f"   - `read_file(path=\"{sp}\")`  ->  Dateipfad: `{sp}`")
        md.append("2. **Wichtig — Unterschied zwischen Werkzeugen:** `present_file` öffnet eine Datei nur im Fenster **für den Menschen** und schickt dir selbst **kein Bild** zurück. Damit **du selbst** die Pixel siehst, musst du `read_file` benutzen (oder das entsprechende Bild-Lese-Tool deiner Umgebung)!")
        md.append("3. Beschreibe dem Menschen danach in deiner Antwort **konkret und ehrlich**, was du auf den Bildern **wirklich** siehst — mit Bezug auf die Kachel-Nummern aus der Legende unten. Nicht raten, nicht erfinden!")
        md.append("4. **Ehrlicher Fallback (falls dein Modell/diese Session keine Bildpixel aus `read_file` bekommt):** Behaupte dann niemals, du hättest das Spiel „gesehen“! Sage stattdessen klar: „Das Tool hat mir die Bilddatei nicht als Bild in meinen Kontext geladen“, zeige dem Menschen die Dateien mit `present_file` an (Pfade unten bzw. `galerie.html`) und stütze deine Aussagen auf die unten aufgelisteten UI-Texte und Engine-Fehler.")
        if sheet_paths[0].endswith(".png"):
            md.append("5. Hinweis zu den Blättern im Format `.png` (ohne Pillow erstellt): Die Nummer einer Kachel steht als Anzahl weißer Striche im blauen Balken links (Kachel 1 = 1 Strich, Kachel 2 = 2 Striche, …). Die Zuordnung steht exakt in der Legende unten.")
    elif with_img:
        md.append("Es wurde kein zusammenhängendes Kontaktblatt erzeugt (siehe Begründung unter Fehler/Hinweise). Versuche für diese Einzelbilder `read_file`:")
        for k, r in enumerate(with_img[:12], start=1):
            md.append(f"- Bild {k}: `{r['png_path']}` (über `read_file`) — {_md(r.get('anlass', ''), 120)}")
        md.append("Falls gar keine Screenshots existieren: Verlasse dich auf die Fehlerliste unten und sage dem Menschen offen, dass kein Bild gerendert werden konnte — behaupte nichts Gesehenes!")
    else:
        # v1.4.56: Vorher stand hier „Versuche für diese Einzelbilder `read_file`:“ — und darunter nichts.
        # Ein Bericht, der eine Lese-Aufforderung ohne Pfad ausspricht, schickt den Agenten ins Leere.
        md.append("**Es wurden KEINE eigenen Einzelbilder erzeugt** — es gibt also nichts mit `read_file` zu "
                  "laden. Verlasse dich auf die Fehlerliste unten und sage dem Menschen offen, dass kein Bild "
                  "gerendert werden konnte — behaupte nichts Gesehenes!")

    if sheet_paths:
        md.append("")
        md.append("## 2. Legende zu den Kontaktblatt-Kacheln (Nummern 1 … " + str(len(with_img)) + ")")
        md.append("")
        ui_col_hdr = "UI-Texte (DOM; Canvas-Text steht nur im Bild!)" if engine == "web" else "Sichtbare UI-Texte (maschinell aus der Engine ausgelesen!)"
        md.append(f"| Kachel | Gruppe / Zeitpunkt | Aktive Szene / Motiv | {ui_col_hdr} | Bild-Analyse & Besonderheit | Einzelbild (falls Kachel zu klein) |")
        md.append("|---|---|---|---|---|---|")
        for r in legend_map:
            kn = r["kachel_nr"]
            grp = (r.get("gruppe") or r.get("anlass") or "") if engine == "web" else (r.get("anlass") or r.get("gruppe") or "")
            grp = _md_cell(grp, 90)
            sc = _md_cell(r.get("active_scene") or r.get("web_title") or (f"HTML-Seite ({r.get('web_canvas_count')} canvas-Element(e))" if engine == "web" else ""), 48)
            if engine == "web":
                bt = (r.get("web_body_text") or "").replace("\n", " ").strip()
                ui = ("Text auf Seite: " + bt) if bt else f"Canvas-Elemente auf der Seite: {r.get('web_canvas_count')}"
            else:
                uts = r.get("ui_texts") or []
                ui = (" / ".join(uts[:7])) if uts else "(keine sichtbaren Control-Textfelder gefunden)"
            ui = _md_cell(ui, 160)
            istat = r.get("image_stats") or {}
            notes_b = []
            if istat.get("visual_note"):
                notes_b.append(istat["visual_note"])
            notes_b.append(f"{istat.get('width', r.get('width', '?'))}x{istat.get('height', r.get('height', '?'))} px")
            if "diff_to_prev_start_pct" in r and r["diff_to_prev_start_pct"] is not None:
                notes_b.append(f"Pixeländerung zum vorherigen Bild: {r['diff_to_prev_start_pct']}%")
            if r.get("klick_ergebnis"):
                notes_b.append("Klick: " + str(r["klick_ergebnis"])[:140])
            if r.get("tree_paused"):
                notes_b.append("ACHTUNG: SceneTree war pausiert (get_tree().paused=true)")
            if r.get("web_diff_pct") is not None:
                notes_b.append(f"Bildänderung gegenüber dem vorherigen Shot: {r['web_diff_pct']}%")
            if r.get("cam_note"):
                notes_b.append("Kamera-Hinweis: Übersichtskamera von Game Sight ergänzt")
            nb_s = _md_cell("; ".join(notes_b), 180)
            pth = str(Path(r["png_path"]).resolve())
            md.append(f"| **{kn}** | {grp} | `{sc}` | {ui} | {nb_s} | `{pth}` |")

    if without_img:
        md.append("")
        md.append("## 2b. Szenen / Ansichten, die **kein** Bild liefern konnten")
        md.append("")
        for r in without_img[:30]:
            req = r.get("requested_scene") or r.get("label") or "?"
            errm = r.get("error_msg") or ""
            grund = _md(errm or r.get("anlass", "kein Screenshot erstellt (Timeout/Abbruch)"), 300)
            md.append(f"- **{_md(req, 120)}** — aktive Szene war `{_md(r.get('active_scene', '?'), 120)}`, Grund: {grund}.")

    md.append("")
    md.append("## 3. Auffälligkeiten & Warnungen für die Einschätzung")
    md.append("")
    if warnings_list:
        for w in warnings_list[:20]:
            md.append(f"- {_md(w, 400)}")
    else:
        md.append("- Keine besonderen Vorbehalte von Game Sight (im Zweifel siehst du Details in den Logs).")
    if engine == "godot":
        ci = res.get("csharp_info") or {}
        if ci.get("detected"):
            md.append(f"- **C#-Projekt:** Godot-Binary `{Path(res.get('godot_bin', '')).name}` mit .NET-Unterstützung. {ci.get('dotnet_note', '')} · C#-Build-Exit-Code `{ci.get('build_rc', 'n/a')}` (DLL erwartet unter `.godot/mono/temp/bin/Debug/{ci.get('assembly_name', '?')}.dll`, vorhanden: `{ci.get('assembly_dll_exists', False)}`). Für die Assembly-Zuordnung wurde auf der Kopie `project.godot` um `[dotnet] project/assembly_name` ergänzt (Original unverändert).")
        for run in res.get("runs", []):
            if run.get("timed_out"):
                md.append(f"- **Timeout im Lauf '{run.get('tag')}'** nach {args.main_timeout if run.get('tag') != 'stichprobe' else args.scene_timeout}s (externe Absicherung): Das Spiel hat sich nicht rechtzeitig von selbst beendet. Bilder, die bis dahin schon gespeichert wurden, sind oben **trotzdem** enthalten und sichtbar.")
        if res.get("records") and len(with_img) == 0:
            md.append("- **Kein einziges Bild** konnte aus dem Viewport gespeichert werden. Typische Gründe: Fehler schon im Autoload/der Hauptszene vor Frame 1, eine blockierende Schleife auf dem Haupt-Thread, fehlgeschlagener Import oder Fenster/Einstellung mit 0-Größe. Schau unten in die Logs/Fehler!")
    if engine == "web" and res.get("served_subdir"):
        md.append(f"- **Web-Ordner:** Ausgeliefert wurde `{res.get('served_subdir')}` (unter `{url_or_local(res)}`). `{len(res.get('all_html_found', []))}` HTML-Datei(en) im Projekt gefunden: `{', '.join(res.get('all_html_found', [])[:8])}`.")
        if any(str(r.get("web_body_text", "")).strip() == "" for r in with_img):
            md.append("- **Canvas-Spiel (z. B. Godot HTML5):** Diese Webseite zeichnet Texte und Buttons **direkt in das `<canvas>`** (DOM `innerText` ist leer, es gibt keine `<button>`-Elemente im DOM). Das ist normal! Deshalb werden Klicks mit **echten Mausereignissen (`page.mouse.click`)** in den sichtbaren Bildbereich und Tasten (`Space`, `ArrowUp`) gesendet. **Ob das Spiel auf den Klick reagiert hat, siehst du im echten Pixelvergleich der Kacheln 1/2 gegen Kachel 3 auf dem Kontaktblatt** (plus Bildänderung in % oben in der Tabelle) — nicht an DOM-Texten!")
            last_web = [r for r in with_img if r.get("label") == "Nach Klick / Tastendruck"]
            if last_web and last_web[-1].get("web_diff_pct") is not None and float(last_web[-1]["web_diff_pct"]) < 0.25:
                md.append(f"- **Hinweis zum Klick auf dieses Canvas-Spiel:** Das letzte Bild nach Klick/Taste unterscheidet sich nur um `{last_web[-1]['web_diff_pct']}%` vom direkt vorherigen Bild — möglicherweise ist das Spiel noch im Startmenü! Schau dir Kachel 2 und 3 mit `read_file` direkt an und klicke ggf. selbst nach, bevor du behauptest, das Spiel sei gestartet.")

    md.append("")
    md.append("## 4. Fehler aus Logs (zugeordnet — Script-/Parse-/Engine-Fehler, HTTP-404s, JS-Exceptions)")
    md.append("")
    if scene_table:
        md.append("### 4.1 Szenen-Stichprobe im Detail (welche Szene lädt und rendert wirklich?)")
        md.append("")
        for s in scene_table:
            stat = f"OK — Bild auf Kachel {s['kachel']}" if s["loaded"] else f"NICHT geladen / kein Bild ({s['error_msg'] or 'Fehler'})"
            md.append(f"- **`{_md(s['requested_scene'], 120)}`**: {_md(stat, 200)} · aktive Szene: "
                      f"`{_md(s['active_scene'], 120)}` · sichtbare Texte: `{_md(', '.join(s['ui_texts']) or 'keine', 200)}`")
            if s.get("cam_note"):
                md.append(f"    - Kamera-Hinweis: {_md(s['cam_note'], 200)}")
            for se in s["errors"][:5]:
                loc_s = f" ({_md(se.get('location'), 120)})" if se.get("location") else ""
                md.append(f"    - Fehler in diesem Abschnitt: `{_md(se.get('message'), 200)}`{loc_s}")
        md.append("")
    if all_problems:
        # Nach Kategorie gruppieren, Anzahl sichtbar machen
        by_cat: Dict[str, List[Dict[str, str]]] = {}
        for pr in all_problems:
            by_cat.setdefault(pr["category"], []).append(pr)
        for cat, plist in by_cat.items():
            md.append(f"### {cat} ({len(plist)})")
            for p in plist[:25]:
                loc_txt = f" — `{_md(p['location'], 160)}`" if p.get("location") else ""
                md.append(f"- `{_md(p['message'], 400)}`{loc_txt}")
            if len(plist) > 25:
                md.append(f"- … ({len(plist) - 25} weitere gleiche/ähnliche Einträge stehen in `report.json` und `logs/`.)")
            md.append("")
    elif not logs_usable:
        # v1.4.51/52: „keine Fehler gefunden“ ist eine Aussage über ausgewertete Logs. Ohne Inhalt wäre
        # sie erfunden — dann steht hier, dass nichts ausgewertet wurde (und warum).
        _why = (f"`logs/` enthält nur {len(log_files_empty)} 0-Byte-Datei(en), also keine Zeile Text"
                if log_files else "`logs/` enthält keine Datei")
        md.append(f"- **Es wurde KEIN Log ausgewertet:** {_why}. Daraus folgt "
                  "**nicht**, dass das Spiel fehlerfrei ist — geprüft wurde nur, was die Engine selbst "
                  "zurückgemeldet hat (siehe Auffälligkeiten/Probleme oben).")
        md.append("")
    else:
        md.append("- **Keine `SCRIPT ERROR`-, `Parse Error`-, `ERROR:`- oder JavaScript-Ausnahmen** in den Läufen gefunden! (Normale Godot-Aufräumhinweise beim Beenden wie `2 resources still in use at exit` werden bewusst nicht als Bugs aufgeblasen — sie stehen in `report.json` unter `details`.)")
        if log_files_unterminated:
            # v1.4.54: Der Freispruch gilt nur für das, was gelesen wurde — ein abgeschnittenes Log
            # kann Fehler verschluckt haben.
            md.append(f"- **Aber:** {len(log_files_unterminated)} Logdatei(en) enden ohne Zeilenumbruch "
                      f"({', '.join(log_files_unterminated)}) — der Lauf wurde möglicherweise hart beendet. "
                      f"Der letzte Eintrag (und alles danach) kann fehlen; der Satz oben gilt nur für den "
                      f"gelesenen Teil.")
        md.append("")

    # Andere gefundene Projekte im Repo/ZIP -> hilfreich gegen "falsches Projekt"
    others = (src_info.get("other_projects_in_source") or []) + (src_info.get("other_projects_in_zip") or []) + (src_info.get("other_projects_found") or []) + (src_info.get("other_web_projects_found") or [])
    others_clean = [o for o in others if o and o not in (".", "")]
    md.append("## 5. Weitere Projekte im Repo / ZIP und technische Pfade")
    md.append("")
    if others_clean:
        md.append("In derselben Quelle wurden **weitere Projekte/Spiele gefunden, die in diesem Bericht NICHT dargestellt sind**:")
        for o in others_clean[:15]:
            md.append(f"- `{o}`")
        md.append("Wenn dein eigentliches Spiel eines davon ist, starte Game Sight noch einmal gezielt mit `--project <Ordner>` oder `--engine web` bzw. `--engine godot`.")
    else:
        md.append("- Keine weiteren konkurrierenden Spielprojekte an prominenter Stelle gefunden.")

    skipped_copy = src_info.get("copy_skipped_entries") or []
    if skipped_copy:
        md.append("")
        md.append("Beim Anlegen der **isolierten Kopie** wurden folgende Einträge **übersprungen** "
                  "(Sonderdateien wie FIFO/Socket, kaputte Symlinks oder nicht lesbare Dateien):")
        for sk in skipped_copy[:15]:
            md.append(f"- `{md_inline_safe(sk)}`")
        md.append("")
        md.append("Das ist kein Fehler des Spiels — solche Einträge gehören nicht ins Spiel und hätten "
                  "die Kopie gesprengt (ein Symlink auf `/dev/zero` füllt sonst die ganze Platte).")

    script_abs = str(Path(__file__).resolve())
    md.append("")
    md.append("**Befehl zum erneuten Ausführen (in dieser Sandbox):**")
    md.append("```bash")
    cmd_hint = f"python3 {script_abs}"
    if src_info.get("original_path"):
        cmd_hint += f" --project {src_info['original_path']}"
    elif src_info.get("repo_url"):
        cmd_hint += f" --repo {src_info['repo_url']}"
    elif src_info.get("zip"):
        cmd_hint += f" --zip {src_info['zip']}"
    # v1.4.59: Der Befehl muss DENSELBEN Lauf erzeugen. Vorher fehlten `--engine` und `--quick` — wer ihn
    # kopierte, startete einen völlig anderen Lauf (z. B. Godot statt Web, ohne Schnellmodus).
    if getattr(args, "engine", None):
        cmd_hint += f" --engine {args.engine}"
    if getattr(args, "quick", False):
        cmd_hint += " --quick"
    cmd_hint += f" --out {str(out_dir.resolve())}"
    md.append(cmd_hint)
    md.append("```")
    md.append("")

    md.append("## 6. Was du dem Menschen zeigen / sagen kannst")
    md.append("")
    md.append(f"- **Galerie für den Menschen (zeigt alle Bilder hübsch an, Offline-HTML):** `{str((out_dir / 'galerie.html').resolve())}` — kannst du dem Menschen mit `present_file` öffnen.")
    if sheet_paths:
        md.append("- **Kontaktblatt-Dateien (zum Herunterladen oder erneuten Hochladen in einen anderen Chat — JPG/PNG sind offizielle Arena-Upload-Formate, Limit 25 MB/Datei):**")
        for sp in sheet_paths:
            md.append(f"  - `{sp}`")
    else:
        # v1.4.56: Die Überschrift versprach Dateien, die es nicht gab (0 Dateien, kein Grund).
        _why_sheet = ("es wurden keine Bilder aufgenommen" if not with_img
                      else "das Kontaktblatt konnte nicht erzeugt werden (Grund unter Auffälligkeiten)")
        md.append(f"- **Kontaktblätter:** keine — {_why_sheet}. Es gibt hier nichts herunterzuladen.")
    if leftover_shots:
        _own_txt = (f"Dieser Lauf hat {len(with_img)} eigene(s) Bild(er) — die genannten gehören nicht "
                    f"dazu." if with_img else "Dieser Lauf hat 0 Bilder erzeugt.")
        _why = (" Sie ließen sich nicht löschen (Rechte/gesperrte Datei)." if stale_failed else "")
        md.append(f"- **`shots/` ist NICHT der Stand dieses Laufs:** dort liegen {len(leftover_shots)} "
                  f"Bild(er), die nicht zu diesem Lauf gehören "
                  f"({', '.join(leftover_shots[:5])}{' …' if len(leftover_shots) > 5 else ''}). "
                  f"{_own_txt}{_why} Zeige keine dieser Dateien als Ergebnis.")
    elif with_img:
        # v1.4.58: Zahl dazu — „Alle Einzelbilder“ ohne Zahl verrät nicht, ob der Ordner voll oder leer ist.
        md.append(f"- **Alle Einzelbilder in Originalgröße ({len(with_img)} Datei(en)):** "
                  f"`{str((out_dir / 'shots').resolve())}`")
    else:
        # v1.4.58: Vorher stand hier „Alle Einzelbilder in Originalgröße: <shots>“ — bei einem Lauf ohne
        # ein einziges Bild behauptet das einen Ordner voller Bilder, den es nicht gibt.
        md.append(f"- **Keine eigenen Einzelbilder:** `{str((out_dir / 'shots').resolve())}` ist leer "
                  f"(bzw. existiert nicht) — es gibt hier nichts zu öffnen.")
    if leftover_sheets:
        md.append(f"- **Alte Kontaktblätter liegen im Ordner:** {', '.join(f'`{n}`' for n in leftover_sheets[:5])} "
                  f"{'… ' if len(leftover_sheets) > 5 else ''}stammen aus einem früheren Lauf und zeigen "
                  f"NICHT diesen Lauf.")
    if logs_usable:
        _own = len([n for n in log_files if n not in logs_foreign])
        _split = (f" — {_own} von diesem Lauf, {len(logs_foreign)} aus einem FRÜHEREN Lauf "
                  f"({', '.join(logs_foreign)})" if logs_foreign else "")
        _unterm = (f" — {len(log_files_unterminated)} davon ohne Zeilenende (evtl. abgeschnitten: "
                   f"{', '.join(log_files_unterminated)})" if log_files_unterminated else "")
        md.append(f"- **Logs ({len(log_files)} Datei(en), {log_bytes} Byte){_split}{_unterm} und JSON-Daten:** "
                  f"`{str((out_dir / 'logs').resolve())}` und `{str((out_dir / 'report.json').resolve())}`")
    elif log_files:
        md.append(f"- **KEINE auswertbare Logdatei:** `{str((out_dir / 'logs').resolve())}` enthält nur "
                  f"0-Byte-Datei(en) ({', '.join(log_files_empty)}) — es gibt nichts nachzulesen. "
                  f"JSON-Daten: `{str((out_dir / 'report.json').resolve())}`")
    else:
        md.append(f"- **KEINE Logdatei:** `{str((out_dir / 'logs').resolve())}` ist leer — es gibt "
                  f"nichts nachzulesen. JSON-Daten: `{str((out_dir / 'report.json').resolve())}`")
    md.append("")

    md_path = out_dir / "BERICHT_FUER_AGENTEN.md"
    # v1.4.47: Ein Schreibfehler hier hat den ganzen Lauf mitgerissen — inklusive der Bilder, die längst
    # auf der Platte lagen. Jetzt wird jeder der drei Teile einzeln geschrieben, gescheiterte Teile
    # werden gesammelt und im Bericht benannt; der Lauf entscheidet danach ehrlich über seinen Exit-Code.
    _write_errors: List[str] = []
    _write_notes: List[str] = []

    def _note_part(name: str, where: Optional[Path], primary: Path) -> None:
        """Nicht am Wunschort = Fehler (auch wenn ein Ausweichort gefunden wurde)."""
        if where is None:
            _write_errors.append(name)
            _write_notes.append(f"`{name}` konnte **nirgends** geschrieben werden.")
        elif Path(where) != Path(primary):
            _write_errors.append(name)
            _write_notes.append(f"`{name}` liegt ausweichlich hier: `{where}`")

    # ---- report.json ----
    _json_primary = out_dir / "report.json"
    _json_where = safe_write_report(
        _json_primary, json.dumps(proj_summary, ensure_ascii=False, indent=2, default=_r_str),
        label="report.json", near=out_dir)
    _note_part("report.json", _json_where, _json_primary)
    # Liegt `report.json` schon ausweichlich, gehören Galerie und Bericht daneben — nicht in einen
    # dritten Temp-Ordner (v1.4.47).
    _fallback_home: Optional[Path] = None
    if _json_where is not None and Path(_json_where) != _json_primary:
        _fallback_home = Path(_json_where).parent

    # ---- galerie.html (selbst-enthalten, ohne externes CSS/JS/Bilder -> funktioniert im Offline-Vorschau-iframe!) ----
    html: List[str] = []
    proj_name = _html_esc(res.get("project_meta", {}).get("name") or Path(proj_summary["source_hint_orig_path"]).name)
    html.append(f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Game Sight Galerie — {proj_name}</title>
<style>
body {{ margin:0; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; background:#111318; color:#e8ecf3; line-height:1.5; }}
.wrap {{ max-width: 1260px; margin: 0 auto; padding: 22px; }}
h1 {{ font-size: 24px; margin: 0 0 8px; }}
.meta {{ color:#9aa7bd; font-size: 14px; margin-bottom: 18px; }}
.badges {{ display:flex; flex-wrap:wrap; gap:10px; margin-bottom:20px; }}
.badge {{ background:#1d2330; border:1px solid #2f3b52; padding:6px 12px; border-radius:8px; font-size:13px; }}
.card {{ background:#181c25; border:1px solid #2b3345; border-radius:12px; padding:16px; margin-bottom:20px; }}
.card img {{ width:100%; height:auto; border-radius:8px; display:block; background:#000; }}
.grid {{ display:grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap:16px; }}
.gitem {{ background:#181c25; border:1px solid #2b3345; border-radius:10px; overflow:hidden; }}
.gitem .cap {{ padding:10px 12px; font-size:13px; background:#1d2638; font-weight:600; }}
.gitem img {{ width:100%; display:block; background:#000; }}
.gitem .info {{ padding:10px 12px; font-size:12.5px; color:#b9c3d4; word-break:break-word; }}
.warn {{ background:#3a2c14; border-color:#7a5a22; color:#f5d38c; padding:10px 12px; border-radius:8px; margin:6px 0; font-size:13.5px; }}
.err {{ background:#3a181c; border-color:#7c2b32; color:#ffb3b8; padding:10px 12px; border-radius:8px; margin:6px 0; font-size:13px; word-break:break-word; }}
details summary {{ cursor:pointer; font-weight:700; font-size:17px; padding:4px 0; }}
code {{ color:#b9d6ff; font-family: ui-monospace, monospace; font-size:12px; }}
a {{ color:#7cb8ff; }}
</style></head><body><div class="wrap">
<h1>Game Sight — Visuelle Galerie</h1>
<div class="meta">Projekt: <strong>{proj_name}</strong> · Quelle: <code>{_html_esc(proj_summary['source_hint_orig_path'])}</code><br>
Untersucht wurde eine isolierte Kopie — {_html_esc(md_plain(original_untouched_note(src_info) or "dein Originalprojekt wurde nicht verändert.", 400))} Laufzeit: {round(elapsed_s,1)}s.</div>
<div class="badges">
<span class="badge">Engine: {_html_esc(('Godot ' + res.get('godot_version','')) if engine == 'godot' else 'Web/HTML5')}</span>
<span class="badge">{len(with_img)} Screenshots auf {len(sheet_paths)} Kontaktblatt/Blättern</span>
<span class="badge">{len(all_problems)} gemeldete Fehlermeldungen</span>
</div>
""")
    if sheet_paths:
        html.append('<details class="card" open><summary>Kontaktblätter (alle Bilder zusammen, wie der Agent sie sieht)</summary>')
        for i, sp in enumerate(sheet_paths, start=1):
            uri = _img_data_uri(sp, max_w=1200, quality=84)
            html.append(f"<p style='color:#b9c3d4;font-size:13px'>Kontaktblatt {i}: <code>{_html_esc(sp)}</code></p>")
            if uri:
                html.append(f'<img src="{uri}" alt="Kontaktblatt {i}">')
        html.append("</details>")

    if with_img:
        html.append(f'<details class="card" open><summary>Einzelbilder in guter Qualität ({len(with_img)})</summary><div class="grid" style="margin-top:14px">')
        for r in legend_map:
            uri = _img_data_uri(r["png_path"], max_w=560, quality=80)
            kn = r["kachel_nr"]
            stxt = ", ".join(r.get("ui_texts", [])[:6]) if engine == "godot" else (r.get("web_body_text", "")[:160])
            html.append('<div class="gitem">')
            html.append(f'<div class="cap">Kachel {kn}: {_html_esc(str(r.get("anlass", r.get("label", "")))[:85])}</div>')
            if uri:
                html.append(f'<img src="{uri}" alt="Kachel {kn}">')
            info_line = f"Aktive Szene/Seite: {_html_esc(r.get('active_scene') or r.get('web_title') or '-')}"
            if stxt:
                info_line += "<br>Sichtbarer Text: " + _html_esc(stxt[:170])
            istat = r.get("image_stats") or {}
            if istat.get("visual_note"):
                info_line += "<br>⚠ " + _html_esc(istat["visual_note"])
            info_line += f"<br><code>{_html_esc(r['png_path'])}</code>"
            html.append(f'<div class="info">{info_line}</div></div>')
        html.append("</div></details>")

    if without_img:
        html.append(f'<details class="card" open><summary>Kein Bild erzeugt / nicht ladbar ({len(without_img)})</summary>')
        for r in without_img[:30]:
            html.append(f'<div class="err"><strong>{_html_esc(r.get("requested_scene") or r.get("label") or "?")}</strong>: {_html_esc(r.get("error_msg") or r.get("anlass") or "kein Bild")}</div>')
        html.append("</details>")

    html.append(f'<details class="card" open><summary>Warnungen &amp; Fehler ({len(warnings_list)} Hinweise, {len(all_problems)} Fehlermeldungen)</summary>')
    if leftover_shots:
        html.append(f'<div class="warn">Achtung: In <code>shots/</code> liegen {len(leftover_shots)} '
                    f'Bild(er) aus einem früheren Lauf. Dieser Lauf hat 0 Bilder erzeugt — diese Dateien '
                    f'gehören NICHT zu diesem Lauf.</div>')
    if leftover_sheets:
        html.append(f'<div class="warn">Achtung: {len(leftover_sheets)} Kontaktblatt-Datei(en) im '
                    f'Ausgabeordner stammen aus einem früheren Lauf und zeigen NICHT diesen Lauf.</div>')
    for w in warnings_list[:20]:
        # v1.4.55: Markdown-Fettung (`**…**`) ist in HTML sichtbarer Müll — dort wird sie entfernt.
        html.append(f'<div class="warn">{_html_esc(w.replace("**", ""))}</div>')
    if all_problems:
        by_cat = {}
        for pr in all_problems:
            by_cat.setdefault(pr["category"], []).append(pr)
        for cat, plist in by_cat.items():
            html.append(f"<h3 style='margin-top:16px;font-size:15px'>{_html_esc(cat)} ({len(plist)})</h3>")
            for p in plist[:25]:
                loc_t = f" ({p['location']})" if p.get("location") else ""
                html.append(f'<div class="err">{_html_esc(p["message"] + loc_t)}</div>')
    else:
        html.append('<div class="meta">Keine SCRIPT ERROR / Parse Error / HTTP 404 / JS-Exceptions im Bericht gefunden.</div>')
    html.append("</details>")
    html.append(f'<div class="meta">Maschinenlesbar: <code>{_html_esc(str((out_dir / "report.json").resolve()))}</code> · Bericht für Agenten: <code>{_html_esc(str(md_path.resolve()))}</code></div>')
    html.append("</div></body></html>")
    _gal_primary = out_dir / "galerie.html"
    _gal_where = safe_write_report(_gal_primary, "\n".join(html), label="galerie.html", near=out_dir,
                                   fallback_dir=_fallback_home)
    _note_part("galerie.html", _gal_where, _gal_primary)

    # v1.4.47: Was nicht geschrieben werden konnte, steht im Bericht — sonst zeigt er auf Dateien,
    # die es nicht gibt (dieselbe Regel wie v1.4.33: keinen Grund behaupten, den man nicht geschrieben hat).
    if _write_errors:
        md.append("")
        md.append("## 7. Hinweise zum Bericht selbst")
        md.append("")
        md.append("- Diese Teile stehen **nicht** am gewohnten Ort im Ausgabeordner: "
                  + ", ".join(f"`{e}`" for e in _write_errors) + ".")
        for note in _write_notes:
            md.append(f"- {note}")
        md.append("- Ursache steht im Log (`WARNUNG:` …). Die Bilder in `shots/` sind davon nicht betroffen.")
        md.append("")
    _md_where = safe_write_report(md_path, "\n".join(md) + "\n", label="Bericht", near=out_dir,
                                  fallback_dir=_fallback_home)
    _note_part("BERICHT_FUER_AGENTEN.md", _md_where, md_path)

    proj_summary["report_write_errors"] = _write_errors
    proj_summary["report_md_path"] = str(_md_where) if _md_where is not None else None
    proj_summary["report_json_path"] = str(_json_where) if _json_where is not None else None
    proj_summary["galerie_path"] = str(_gal_where) if _gal_where is not None else None
    # v1.4.47: `report.json` muss genau das enthalten, was `write_reports()` zurückgibt (Invariante aus
    # v1.4.24). Die neuen Felder entstehen aber erst hier — deshalb wird die Datei einmal aktualisiert,
    # wenn sie am Wunschort liegt. Liegt sie woanders, bleibt sie wie geschrieben (der Ausweichort und
    # der Grund stehen im Bericht und im Log).
    if _json_where is not None and Path(_json_where) == _json_primary:
        try:
            atomic_write_text(_json_primary, json.dumps(proj_summary, ensure_ascii=False, indent=2,
                                                         default=_r_str))
        except OSError as e:
            log(f"WARNUNG: report.json konnte nach dem Abschluss nicht aktualisiert werden ({e}).")
    return proj_summary


def url_or_local(res: Dict[str, Any]) -> str:
    return res.get("url_local") or "lokal"


# ============================================================================
# CLI
# ============================================================================

def _parse_frame_list(raw: str) -> Tuple[List[int], List[str]]:
    """Parst "--frames 8,40" robust; liefert (gültige Frames, verworfene Tokens)."""
    frames: List[int] = []
    bad: List[str] = []
    for token in re.split(r"[;,\s]+", str(raw or "").strip()):
        tok = token.strip()
        if not tok:
            continue
        if re.fullmatch(r"-?\d+", tok):
            frames.append(int(tok))
        else:
            bad.append(tok)
    return frames, bad


def _parse_wxh(raw: str) -> Optional[Tuple[int, int]]:
    m = re.fullmatch(r"\s*(\d+)\s*[xX]\s*(\d+)\s*", str(raw or ""))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def sanitize_args(args: argparse.Namespace) -> List[str]:
    """Prüft/entschärft grenzwertige CLI-Werte und meldet jede Korrektur als Warnung.

    Vorher wurden z. B. "--frames abc" oder "--main-timeout -5" stillschweigend akzeptiert und
    führten später zu einem Lauf ohne Bilder — ohne Hinweis, warum.
    """
    warnings: List[str] = []

    frames, bad = _parse_frame_list(args.frames)
    if bad:
        warnings.append(f"--frames: ungültige Einträge {bad} ignoriert (erwartet z. B. '8,40').")
    if not frames:
        frames = [8, 40]
        warnings.append(f"--frames ohne gültigen Wert -> Standard {frames} benutzt.")
    frames = [f for f in frames if f >= 0] or [8, 40]
    args.frames = ",".join(str(f) for f in frames)

    cframes, cbad = _parse_frame_list(args.click_frames)
    if cbad:
        warnings.append(f"--click-frames: ungültige Einträge {cbad} ignoriert.")
    if not cframes:
        cframes = [10, 50]
        warnings.append(f"--click-frames ohne gültigen Wert -> Standard {cframes} benutzt.")
    args.click_frames = ",".join(str(max(0, f)) for f in cframes)

    if args.click_frame < 0:
        warnings.append("--click-frame war negativ -> auf 0 gesetzt.")
        args.click_frame = 0

    for attr, minimum, label in (("main_timeout", 3, "--main-timeout"),
                                 ("scene_timeout", 3, "--scene-timeout"),
                                 ("import_timeout", 10, "--import-timeout"),
                                 ("csharp_timeout", 10, "--csharp-timeout"),
                                 ("web_nav_timeout", 3, "--web-nav-timeout"),
                                 ("web_boot_timeout", 1, "--web-boot-timeout"),
                                 ("per_scene_frames", 3, "--per-scene-frames"),
                                 ("per_scene_ms", 100, "--per-scene-ms"),
                                 ("scene_limit", 0, "--scene-limit")):
        val = getattr(args, attr, None)
        if isinstance(val, int) and val < minimum:
            warnings.append(f"{label} war {val} (< {minimum}) -> auf {minimum} gesetzt.")
            setattr(args, attr, minimum)

    res = str(args.resolution or "auto")
    if res.lower() != "auto" and _parse_wxh(res) is None:
        warnings.append(f"--resolution '{res}' ist kein 'BREITExHOCH' -> 'auto' benutzt.")
        args.resolution = "auto"
    elif res.lower() != "auto":
        w, h = _parse_wxh(res) or (1280, 720)
        if w < 64 or h < 64:
            warnings.append(f"--resolution {res} ist zu klein -> auf 160x120 gesetzt.")
            args.resolution = "160x120"

    wsize = str(args.web_size or "1100x850")
    if _parse_wxh(wsize) is None:
        warnings.append(f"--web-size '{wsize}' ist kein 'BREITExHOCH' -> '1100x850' benutzt.")
        args.web_size = "1100x850"

    if args.per_scene_ms > args.scene_timeout * 1000:
        warnings.append(f"--per-scene-ms ({args.per_scene_ms}) liegt über --scene-timeout ({args.scene_timeout}s) -> auf {args.scene_timeout * 800} ms reduziert.")
        args.per_scene_ms = args.scene_timeout * 800

    return warnings


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="see_game.py",
        description=(
            "Game Sight — rendert halbfertige Godot-4- und HTML5-Spiele ohne GPU zu echten Screenshots "
            "(Kontaktblätter + Bericht), damit ein KI-Agent in Arena Agent Mode sieht, was schon gebaut ist."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    src = p.add_argument_group("Quelle (eine davon — oder ganz ohne Angabe Auto-Suche im Workspace)")
    src.add_argument("--project", help="Ordner (oder project.godot-Datei) deines Spiels im Sandbox-Filesystem.")
    src.add_argument("--repo", help="Git-URL oder Kurzform OWNER/REPO (öffentliches Repo, oder mit GITHUB_TOKEN im ENV für private).")
    src.add_argument("--ref", help="Branch, Tag oder Commit für --repo.")
    src.add_argument("--zip", help="Pfad zu einem lokalen ZIP des Spiels ODER direkte https://-/file://-URL zu einem .zip (Game Sight lädt es selbst per curl auf die Festplatte — praktisch für Links statt Chat-Upload, da .zip nicht in Arenas offiziellen Upload-Formaten steht!). Akzeptiert auch lokale Textdateien mit Base64-ZIP.")

    opt = p.add_argument_group("Modus & Ausgabe")
    opt.add_argument("--engine", choices=["auto", "godot", "web"], default="auto", help="Engine erzwingen oder automatisch erkennen.")
    opt.add_argument("--out", default=str(default_out_dir()),
                     help="Ausgabeordner für Kontaktblätter, Bericht und Galerie (Default: /home/user/game_sight_out, wenn /home/user existiert — sonst ~/game_sight_out; auf Windows %%LOCALAPPDATA%%/game_sight_out — persistent, NICHT im flüchtigen /tmp!).")
    opt.add_argument("--work-dir", default=None, help="Temporärer Ordner für Arbeitskopien (Default: /var/tmp/game_sight_work auf Festplatte, nicht RAM-tmpfs).")
    opt.add_argument("--keep-work", action="store_true", help="Isolierte Arbeitskopien nach dem Lauf behalten (zum Debuggen).")
    opt.add_argument("--allow-parallel", action="store_true",
                     help="Sperre des Ausgabeordners ignorieren (zwei Läufe parallel in denselben Ordner — "
                          "Berichte/Screenshots können sich dann vermischen).")

    g = p.add_argument_group("Godot 4 Einstellungen")
    g.add_argument("--godot-bin", default=None, help="Pfad zu einer vorhandenen Godot-Binary (sonst passende Version automatisch von GitHub laden / Cache nutzen).")
    g.add_argument("--godot-version", default=None, help="Z. B. '4.7' oder '4.7.2-stable', wenn Auto-Version nicht stimmt.")
    g.add_argument("--rendering-method", choices=["gl_compatibility", "forward_plus", "mobile"], default="gl_compatibility",
                   help="Default 'gl_compatibility' rendert über OpenGL3/Mesa llvmpipe am schnellsten und stabilsten ohne GPU. 'forward_plus' nutzt Vulkan (lavapipe kann langsam sein).")
    g.add_argument("--rendering-driver", default="", help="Optionaler Godot --rendering-driver Override (z. B. 'opengl3' oder 'vulkan').")
    g.add_argument("--resolution", default="auto", help="Fenstergröße WxH (z. B. '960x540'). Default 'auto' = Projektauflösung (Seitenverhältnis bleibt erhalten), maximal 1280px Breite.")
    g.add_argument("--import-timeout", type=int, default=180, help="Timeout in Sekunden für godot --headless --import.")
    g.add_argument("--csharp-timeout", type=int, default=180, help="Timeout in Sekunden für den C#-Build (dotnet build) auf der isolierten Kopie.")
    g.add_argument("--no-dotnet-install", action="store_true", help="Bei C#-Projekten ohne dotnet im PATH nicht automatisch ein rootless .NET SDK 8 (via dotnet-install.sh) nach work-dir installieren.")
    g.add_argument("--skip-import", action="store_true", help="Schritt --headless --import überspringen (nur sinnvoll, wenn .godot schon da ist).")
    g.add_argument("--frames", default="8,40", help="Komma-getrennte Frame-Nummern für Screenshots ohne Klick.")
    g.add_argument("--main-timeout", type=int, default=50, help="Maximale echte Laufzeit (Sekunden) pro Hauptspiel-Durchlauf.")
    g.add_argument("--no-click", action="store_true", help="Zweiten Durchlauf mit simuliertem Start-Button-Klick überspringen.")
    g.add_argument("--click-frame", type=int, default=16, help="Frame, in dem auf einen sichtbaren Button geklickt wird (bevorzugt Start/Play).")
    g.add_argument("--click-frames", default="10,50", help="Frame-Nummern für Screenshots im Klick-Durchlauf (Default '10,50' = vor und nach Klick).")
    g.add_argument("--no-scenes", action="store_true", help="Szenen-Stichprobe komplett abschalten.")
    g.add_argument("--scene-limit", type=int, default=5, help="Wie viele weitere .tscn-Szenen zusätzlich direkt geladen und fotografiert werden (Default 5).")
    g.add_argument("--scene-timeout", type=int, default=80, help="Maximale echte Laufzeit der gesamten Szenen-Stichprobe in Sekunden.")
    g.add_argument("--per-scene-frames", type=int, default=22, help="Nach wie vielen Frames eine Stichproben-Szene fotografiert wird.")
    g.add_argument("--per-scene-ms", type=int, default=3200, help="Spätestens nach so vielen Millisekunden wird eine Stichproben-Szene fotografiert (gut bei langsamem 3D!).")

    w = p.add_argument_group("Web / HTML5 Einstellungen")
    w.add_argument("--web-size", default="1100x850", help="Browser-Viewportgröße WxH (Screenshots werden mit full_page aufgenommen, damit auch längere Seiten komplett sichtbar sind).")
    w.add_argument("--web-nav-timeout", type=int, default=20, help="Timeout in Sekunden beim Laden der Webseite.")
    w.add_argument("--web-first-wait-ms", type=int, default=1500, help="Wartezeit (ms) vor dem ersten Web-Screenshot.")
    w.add_argument("--web-second-wait-ms", type=int, default=2500, help="Zusätzliche Wartezeit (ms) vor dem zweiten Web-Screenshot.")
    w.add_argument("--web-after-input-ms", type=int, default=2000, help="Wartezeit (ms) nach Klick/Tastendruck vor dem dritten Web-Screenshot.")
    w.add_argument("--web-boot-timeout", type=int, default=40, help="Maximale Wartezeit (Sekunden) auf den Engine-Ladeschirm (#status) bei Web-Exporten wie Godot HTML5, bevor der 1. Screenshot kommt.")
    w.add_argument("--web-coop-coep", action="store_true", help="Cross-Origin-Isolation-Header erzwingen (wird bei Godot-Web-Exporten mit .wasm/.pck automatisch erkannt).")
    w.add_argument("--chrome", default="", help="Pfad zur Chromium/Chrome-Binary (findet sonst /opt/playwright/browsers/... automatisch).")

    gitg = p.add_argument_group("Private Repositories")
    gitg.add_argument("--token-env", default=None, help="Name der Umgebungsvariablen mit einem GitHub-Token (Default: GITHUB_TOKEN, Fallback GH_TOKEN; wird niemals geloggt, nur im git-HTTP-Header verwendet).")
    gitg.add_argument("--no-token", action="store_true", help="Keinen vorhandenen GITHUB_TOKEN verwenden (anonymes git clone).")

    misc = p.add_argument_group("Verbesserte Nutzung für KI-Agenten")
    misc.add_argument("--check", action="store_true",
                      help="Umgebungs-Health-Check ausführen (Godot/dotnet/Chromium/Pillow/Playwright) und ausdrucken, was fehlt — ohne Spiel zu starten. Empfohlen als ERSTES Schritt vor einem Lauf.")
    misc.add_argument("--guide", action="store_true",
                      help="Nach dem Lauf eine strukturierte, nummerierte Anweisung an den Agenten ausdrucken (was mit read_file/present_file zu tun ist).")
    misc.add_argument("--quick", action="store_true",
                      help="Schneller Lauf: weniger Frames (1,20), keine Szenen-Stichprobe, kürzere Timeouts — ideal für erste Einblicke.")
    misc.add_argument("--list-projects", action="store_true",
                      help="Alle im Workspace/Repo/ZIP gefundenen Projekte auflisten und abbrechen (damit --project das richtige gewählt wird).")
    misc.add_argument("--json-summary", action="store_true",
                      help="Nach dem Lauf eine kompakte Machine-Readable-Zusammenfassung (JSON) in die Konsole ausgeben.")
    misc.add_argument("--version", action="store_true", help="Version ausgeben und abbrechen.")
    misc.add_argument("--dry-run", action="store_true",
                      help="QUELLE PRÜFEN OHNE AUFNAHME: Quellen-Vorbereitung, Engine-Erkennung und Start-Check — aber KEINE Screenshots. "
                           "Ideal, um vor dem eigentlichen Lauf zu prüfen, ob das Projekt startklar ist (schnell, preiswert).")
    misc.add_argument("--no-home-search", action="store_true",
                      help="Auto-Suche ohne den zusätzlichen Blick nach /home/user (nur aktuelles Arbeitsverzeichnis) — "
                           "schneller in großen Workspaces.")
    misc.add_argument("--json-check", action="store_true",
                      help="Health-Check als Machine-Readable JSON ausgeben (statt Tabelle) — für Agenten, die den Umgebungsstatus programmatisch verarbeiten.")
    return p


_JSON_CHECK_ACTIVE = False


def prepare_out_dir(out_dir: Path, create: bool = True) -> None:
    """Legt den Ausgabeordner an und beweist, dass er wirklich beschreibbar ist (v1.4.30).

    Wirft bei jedem Problem eine Ausnahme — der Aufrufer entscheidet dann **sichtbar**, was passiert.
    Vorher wurde ein unbrauchbarer `--out` still durch `./game_sight_out` ersetzt: der ganze Lauf
    (inklusive Godot-Download) lief dann im **falschen** Ordner, typischerweise mitten im
    Spiel-Repo, und `game_sight_out/` wurde bei jedem Aufruf neu dort angelegt.

    `create=False` ist die Auskunfts-Variante für `--dry-run`/`--list-projects` (v1.4.39): es wird
    **nichts** angelegt, aber genauso streng geprüft (Pfad ist keine Datei, nächster vorhandener
    Ordner ist beschreibbar). Vorher hinterließ ein `--dry-run` einen leeren Ausgabeordner samt
    `logs/`, obwohl er keinen Bericht schreibt.
    """
    out_dir = Path(out_dir)
    if out_dir.exists() and not out_dir.is_dir():
        raise NotADirectoryError(f"{out_dir} existiert, ist aber eine Datei — kein Ausgabeordner")
    if not create:
        target = out_dir if out_dir.is_dir() else nearest_existing_dir(out_dir)
        if target is None:
            raise NotADirectoryError(
                f"{out_dir} liegt in keinem vorhandenen Ordner — Ausgabeordner wäre nicht anlegbar")
        probe = target / f".gs_out_probe_{os.getpid()}"
        probe.write_bytes(b"x")
        probe.unlink()
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "logs").mkdir(parents=True, exist_ok=True)
    probe = out_dir / f".gs_out_probe_{os.getpid()}"
    probe.write_bytes(b"x")
    probe.unlink()


def emergency_out_dir(prefer_near: Optional[Path] = None) -> Optional[Path]:
    """Sicherer Ort für den Notfallbericht, wenn `--out` unbrauchbar ist (nicht das cwd!).

    v1.4.40: Die Wahl ist jetzt **robust und benannt**. Vorher war es ein einzelnes
    `mkdtemp(prefix="game_sight_notfall_")` — schlug das fehl (kein Platz im `/tmp`, read-only
    gemountetes Temp, volle Platte), starb `main()` mit einem nackten Traceback statt mit einem
    Bericht. Reihenfolge: System-Temp → neben dem gewünschten `--out` → aktuelles Verzeichnis.
    Keiner dieser Orte beschreibbar -> `None` (der Aufrufer sagt das im Klartext).
    """
    candidates: List[Tuple[Path, str]] = []
    try:
        candidates.append((Path(tempfile.gettempdir()), "game_sight_notfall_"))
    except Exception:  # pragma: no cover - defensiv
        pass
    if prefer_near is not None:
        near = nearest_existing_dir(Path(str(prefer_near)))
        if near is not None:
            candidates.append((near, ".game_sight_notfall_"))
    try:
        candidates.append((Path.cwd(), ".game_sight_notfall_"))
    except Exception:  # pragma: no cover - defensiv
        pass
    for parent, prefix in candidates:
        try:
            parent.mkdir(parents=True, exist_ok=True)
            d = Path(tempfile.mkdtemp(prefix=prefix, dir=str(parent)))
            probe = d / f".probe_{os.getpid()}"
            probe.write_bytes(b"x")
            probe.unlink()
            return d
        except Exception:
            continue
    return None


def emergency_dir_is_temporary(path: Optional[Path]) -> bool:
    """Liegt der Notfallordner im flüchtigen Temp-Verzeichnis (verschwindet ggf. beim Neustart)?"""
    if path is None:
        return False
    try:
        p = Path(str(path)).resolve()
        t = Path(tempfile.gettempdir()).resolve()
        return p == t or t in p.parents
    except Exception:  # pragma: no cover - defensiv
        return False


def write_emergency_report(target: Path, error: BaseException, requested_out: Optional[Path] = None,
                           *, requested: Optional[Path] = None,
                           requested_key: str = "requested_out_dir",
                           requested_label: str = "Ausgabeordner",
                           title: str = "Ausgabeordner unbrauchbar",
                           flag: str = "--out",
                           example: str = "/home/user/game_sight_out",
                           hints: Sequence[str] = (),
                           component: str = "Ausgabeordner-Sperre",
                           target_note: Optional[str] = None,
                           temporary: bool = False) -> None:
    """Schreibt Bericht + report.json, wenn gar kein Lauf möglich war.

    v1.4.31: derselbe Mechanismus für beide Pflicht-Ordner — vorher galt er nur für `--out`,
    ein unbrauchbares `--work-dir` blieb dagegen still und ohne Bericht.
    """
    requested_path = requested if requested is not None else requested_out
    if not hints:
        hints = (
            f"`{flag}` auf einen Ordner zeigen lassen, der existiert oder angelegt werden darf "
            f"(z. B. `{flag} {example}`).",
            "Prüfen, ob dort eine **Datei** mit demselben Namen liegt, oder ob Schreibrechte fehlen.",
        )
    md = (
        f"# Game Sight — kein Lauf gestartet ({title})\n\n"
        f"Der angeforderte {requested_label} `{md_inline_safe(requested_path)}` ist nicht nutzbar.\n\n"
        f"**Fehlermeldung:** `{md_inline_safe(error)}`\n\n"
        "Es wurde **nichts** gesichtet und **kein** Screenshot erzeugt.\n\n"
        "## Was jetzt zu tun ist\n"
        + "".join(f"- {h}\n" for h in hints)
        + f"- Mit `--check` vorab prüfen: die Komponente `{component}` meldet genau das.\n\n"
        + (target_note or f"Dieser Notfallbericht liegt außerhalb des gewünschten Ordners: `{target}`") + "\n"
        + ("**Hinweis:** dieser Ordner ist **temporär** (System-Temp). Er kann beim nächsten Neustart "
           "oder durch Aufräumdienste verschwinden — bitte den Bericht jetzt lesen oder kopieren.\n"
           if temporary else "")
    )
    atomic_write_text(target / "BERICHT_FUER_AGENTEN.md", md)
    info: Dict[str, Any] = {
        "version": VERSION,
        "fatal_error": str(error),
        "out_dir": str(target),
        "out_dir_is_fallback": True,
        "out_dir_temporary": bool(temporary),
        "best_effort_report": True,
    }
    if requested_path is not None:
        info[requested_key] = str(requested_path)
    atomic_write_text(target / "report.json", _json_text(info))


def _check_work_root() -> Optional[str]:
    """--work-dir aus der CLI, damit `--check` denselben Ordner prüft, den ein Lauf nutzen würde."""
    return getattr(_GS_ARGS, "work_dir", None) if "_GS_ARGS" in globals() else None


def diagnose_module(label: str, module: str, fallback_hint: str) -> Tuple[str, bool, str]:
    """Sagt ehrlich, WARUM ein Python-Modul nicht nutzbar ist (v1.4.34).

    Vorher stand bei jeder Ausnahme „nicht installiert“ — auch wenn das Paket installiert war und
    beim Import an einer fehlenden Systembibliothek scheiterte (z. B.
    `ImportError: libjpeg.so.62: cannot open shared object file`). Wer dann das Paket einfach
    aktualisiert, kommt nie weiter, weil die Ursache nie genannt wird.
    """
    try:
        mod = importlib.import_module(module)
        return label, True, str(getattr(mod, "__version__", "installiert"))
    except ModuleNotFoundError as e:
        missing = (getattr(e, "name", "") or "").strip()
        top = module.split(".")[0]
        if not missing or missing == top:
            return label, False, f"nicht installiert -> {fallback_hint}"
        return label, False, (f"unvollständig installiert (fehlt: {missing}) -> {fallback_hint}; "
                              f"Paket {module} neu installieren statt nur zu aktualisieren")
    except Exception as e:
        return label, False, (f"installiert, aber defekt ({type(e).__name__}: {e}) -> {fallback_hint}; "
                              f"Ursache beheben statt neu installieren")


def godot_download_target_row(work_base: Path) -> Tuple[str, bool, str]:
    """`--check`-Zeile für das Ziel eines Godot-Downloads (v1.4.35).

    Sagt auch dann die Wahrheit, wenn kein Kandidat genug Platz hat und der Download in einen
    temporären Ausweichordner ginge — vorher geschah das ohne jede Zeile in `--check`.
    """
    try:
        cdir, is_temp = godot_cache_dir(work_base, create=False)
        # v1.4.38: der Cache-Ordner existiert bei `--check` meist noch nicht — dann den Platz des
        # nächsten vorhandenen Ordners messen, statt „nicht prüfbar: [Errno 2]“ zu melden.
        probe = cdir if cdir.is_dir() else nearest_existing_dir(cdir)
        if probe is None:
            return ("Godot-Download-Ziel", False,
                    f"{cdir} liegt in keinem vorhandenen Ordner -> --work-dir prüfen")
        free = shutil.disk_usage(probe).free / (1024 ** 3)
        planned = "" if cdir.is_dir() else " — wird beim ersten Godot-Lauf angelegt"
        if is_temp:
            return ("Godot-Download-Ziel", False,
                    f"kein Kandidat mit >= 1,2 GB frei -> Ausweichordner {cdir} ({free:.1f} GB frei); "
                    f"Abhilfe: --work-dir auf ein größeres Laufwerk zeigen lassen")
        return "Godot-Download-Ziel", True, f"{cdir} ({free:.1f} GB frei){planned}"
    except Exception as e:
        return "Godot-Download-Ziel", False, f"nicht prüfbar: {e}"


def run_check() -> int:
    """Environment health-check: tells the agent what is ready and what is missing."""
    global _JSON_CHECK_ACTIVE
    _JSON_CHECK_ACTIVE = getattr(_GS_ARGS, "json_check", False) if "_GS_ARGS" in globals() else False
    if _JSON_CHECK_ACTIVE:
        _human(f"[GameSight] Health-Check (v{VERSION}) — Prüfe Umgebung (JSON-Modus) ...")
    else:
        _human(f"[GameSight] Health-Check (v{VERSION}) — Prüfe Umgebung ...\n")
    results: List[Tuple[str, bool, str]] = []

    # Python version
    pyv = sys.version_info
    results.append(("Python", True, f"{pyv.major}.{pyv.minor}.{pyv.micro}"))

    _pn = platform_support_note()
    if _pn:
        results.append(("Plattform", False, _pn))
    else:
        results.append(("Plattform", True, f"Linux ({platform.machine()}), voll unterstützt"))

    # Pillow — ehrliche Diagnose: fehlt / unvollständig / installiert aber defekt (v1.4.34)
    results.append(diagnose_module("Pillow", "PIL", "Godot-Image-Fallback für Kontaktblätter"))
    # Playwright
    results.append(diagnose_module("Playwright", "playwright", "Chromium-CLI-Fallback für Web-Screenshots"))

    # Chromium / Chrome — ein ausdrückliches --chrome wird geprüft, nicht ignoriert (v1.4.32)
    chrome_arg = getattr(_GS_ARGS, "chrome", "") if "_GS_ARGS" in globals() else ""
    chrome_problem = explicit_chrome_problem(chrome_arg or None)
    chromium = ""
    if not chrome_problem:
        try:
            chromium = find_chromium_binary(chrome_arg or None)
        except Exception:
            chromium = ""
    if chrome_problem:
        results.append(("Chromium/Chrome", False,
                        f"{chrome_problem} -> ein Lauf würde mit Exit-Code 2 abbrechen; "
                        f"Pfad korrigieren oder --chrome weglassen"))
    elif chromium:
        results.append(("Chromium/Chrome", True, chromium))
    else:
        results.append(("Chromium/Chrome", False, "nicht gefunden -> Web-Modus ohne Browser nicht möglich"))

    # GitHub-Token: nur wenn --token-env ausdrücklich genannt wurde (v1.4.32)
    token_name = (getattr(_GS_ARGS, "token_env", None) or "").strip() if "_GS_ARGS" in globals() else ""
    if token_name:
        if os.environ.get(token_name, "").strip():
            results.append(("GitHub-Token (--token-env)", True,
                            f"${token_name} ist gesetzt (Inhalt wird nie ausgegeben)"))
        else:
            fallback = " $GH_TOKEN ist gesetzt (Fallback)" if os.environ.get("GH_TOKEN", "").strip() else " $GH_TOKEN fehlt ebenfalls"
            results.append(("GitHub-Token (--token-env)", False,
                            f"${token_name} ist nicht gesetzt -> private Repos scheitern mit "
                            f"'Repository not found';{fallback}"))

    # Ausdrücklich gewählte Godot-Binary (--godot-bin / GODOT_BIN) — v1.4.33
    _gpath, _gsrc, _gproblem = explicit_godot_binary(_GS_ARGS) if "_GS_ARGS" in globals() else (None, "", None)
    if _gsrc:
        if _gproblem:
            results.append(("Godot (ausdrücklich)", False,
                            f"{_gsrc} {_gproblem} -> ein Lauf würde mit Exit-Code 2 abbrechen; "
                            f"Pfad korrigieren oder {_gsrc} weglassen"))
        else:
            results.append(("Godot (ausdrücklich)", True, f"{_gsrc}: {_gpath}"))

    # Godot in PATH
    godot_path = ""
    for cand in ("godot", "godot4", "godot4.7"):
        w = shutil.which(cand)
        if w:
            godot_path = w
            break
    if godot_path:
        results.append(("Godot in PATH", True, godot_path))
    else:
        results.append(("Godot in PATH", False, "nicht in PATH -> Game Sight lädt die passende Version automatisch von GitHub (beim ersten Lauf)"))

    # dotnet
    dotnet = shutil.which("dotnet")
    if dotnet:
        results.append((".NET SDK (dotnet)", True, dotnet))
    else:
        results.append((".NET SDK (dotnet)", False, "nicht in PATH -> Game Sight installiert rootless .NET SDK 8 automatisch (beim ersten C#-Projekt)"))

    # git
    git = shutil.which("git")
    results.append(("git", bool(git), git or "nicht installiert -> --repo/--zip-Download nicht möglich"))

    # Disk space + echter Schreibtest im work-dir
    # v1.4.31: hier stand vorher safe_work_root() — mit unbrauchbarem `--work-dir` erfand das
    # stillfallend einen /tmp/game_sight_fb_*-Ordner und meldete den als OK. Jetzt wird der
    # angeforderte Ordner selbst geprüft, und der Abbruch (Exit-Code 2) steht in der Zeile.
    work: Optional[Path] = None
    work_problem = ""
    try:
        # v1.4.38: `--check` legt nichts an — Ordnerwahl im Auskunfts-Modus (create=False).
        work = work_root_choice(_check_work_root(), create=False)[0]
    except WorkDirUnusable as e:
        work_problem = f"{e} -> ein Lauf würde mit Exit-Code 2 abbrechen"
    except Exception as e:  # pragma: no cover - unerwartete Pfadfehler
        work_problem = str(e)
    if work is not None:
        try:
            # v1.4.38: bei noch nicht existierendem Ordner den Platz des nächsten vorhandenen messen
            # (vorher stand hier „FEHLT [Errno 2] No such file or directory“ für einen Ordner, den
            # ein Lauf einfach anlegen würde).
            probe_work = work if work.is_dir() else nearest_existing_dir(work)
            if probe_work is None:
                results.append(("Festplatte (work-dir)", False,
                                f"{work} liegt in keinem vorhandenen Ordner -> --work-dir prüfen"))
                probe_work = None
            planned = "" if work.is_dir() else " — wird beim Lauf angelegt"
            if probe_work is not None:
                free_gb = shutil.disk_usage(probe_work).free / (1024 ** 3)
                if free_gb < 3.0:
                    results.append(("Festplatte (work-dir)", False,
                                    f"{work} ({free_gb:.1f} GB frei){planned} -> unter 3 GB: Godot-Download (~90 MB) + Kopie + C#-Build können scheitern"))
                else:
                    results.append(("Festplatte (work-dir)", True,
                                    f"{work} ({free_gb:.1f} GB frei){planned}"))
        except Exception as e:
            results.append(("Festplatte (work-dir)", False, str(e)))
    else:
        results.append(("Festplatte (work-dir)", False,
                        f"{work_problem}; --work-dir auf ein beschreibbares Verzeichnis zeigen lassen"))

    # Läuft gerade ein anderer Lauf in den Ausgabeordner? (v1.4.10 sperrt ihn)
    try:
        out_for_check = Path(getattr(_GS_ARGS, "out", "") or "").expanduser()
        # v1.4.30: erst die Nutzbarkeit — vorher meldete `--check` einen Pfad, der eine Datei ist,
        # als „frei" (OK), und der nächste Lauf brach ab.
        if out_for_check.exists() and not out_for_check.is_dir():
            results.append(("Ausgabeordner-Sperre", False,
                            f"{out_for_check} ist eine Datei, kein Ordner -> ein Lauf würde mit "
                            f"Exit-Code 2 abbrechen; --out auf einen Ordner zeigen lassen"))
            out_for_check = None  # Sperrprüfung entfällt, der Ordner ist ohnehin unbrauchbar
        else:
            parent = out_for_check if out_for_check.is_dir() else out_for_check.parent
            if parent.exists() and not os.access(str(parent), os.W_OK):
                results.append(("Ausgabeordner-Sperre", False,
                                f"{parent} ist nicht beschreibbar -> --out auf einen beschreibbaren "
                                f"Ordner zeigen lassen (ein Lauf würde mit Exit-Code 2 abbrechen)"))
                out_for_check = None
        if out_for_check is None:
            pass
        else:
            lock_path = out_for_check / LOCK_FILE_NAME
            usage = lock_usage(lock_path)
            state = str(usage.get("state"))
            info = usage.get("info") or {}
            if state == "free":
                results.append(("Ausgabeordner-Sperre", True, f"{out_for_check} frei"))
            elif state == "busy":
                results.append(("Ausgabeordner-Sperre", False,
                                f"{out_for_check} ist von PID {info.get('pid')} belegt (seit {info.get('started', '?')}) "
                                f"-> dieser Lauf würde mit Exit-Code {EXIT_ALREADY_RUNNING} abbrechen; "
                                f"entweder warten oder --allow-parallel/anderes --out nutzen"))
            elif state == "foreign":
                # v1.4.41: vorher stand hier „frei“, wenn die fremde PID lokal nicht existierte.
                results.append(("Ausgabeordner-Sperre", False,
                                f"{out_for_check} ist von einem **anderen Rechner** gesperrt "
                                f"(Host {info.get('host')}, PID {info.get('pid')}, seit {info.get('started', '?')}) "
                                f"-> von hier nicht prüfbar; ein Lauf würde mit Exit-Code "
                                f"{EXIT_ALREADY_RUNNING} abbrechen. Sicher löschen: rm '{lock_path}'"))
            elif state == "stale":
                results.append(("Ausgabeordner-Sperre", True,
                                f"{out_for_check} frei (alte Sperre von PID {info.get('pid')} wird "
                                f"übernommen: {usage.get('reason') or 'Prozess läuft nicht mehr'})"))
            else:  # unreadable
                if usage.get("stale"):
                    results.append(("Ausgabeordner-Sperre", True,
                                    f"{out_for_check} frei (unlesbare Sperre älter als "
                                    f"{LOCK_STALE_SECONDS:.0f} s gilt als Karteileiche)"))
                else:
                    results.append(("Ausgabeordner-Sperre", False,
                                    f"{lock_path} ist gerade nicht lesbar (ein anderer Lauf schreibt "
                                    f"sie evtl.) -> gleich erneut prüfen"))
    except Exception as e:
        results.append(("Ausgabeordner-Sperre", False, f"nicht prüfbar: {e}"))

    if work is None:
        results.append(("work-dir beschreibbar", False, f"{work_problem}"))
    else:
        try:
            probe = work / f".gs_write_probe_{os.getpid()}"
            probe.write_bytes(b"x" * 65536)
            probe.unlink()
            results.append(("work-dir beschreibbar", True, str(work)))
        except Exception as e:
            results.append(("work-dir beschreibbar", False, f"{e} -> --work-dir auf ein beschreibbares Verzeichnis setzen"))

    # Web-Export-Templates (nötig für eigene HTML5-Exporte / Suite-Gruppe 10)
    try:
        cands: List[Path] = []
        env_t = os.environ.get("GODOT_EXPORT_TEMPLATES_DIR", "")
        if env_t:
            cands.append(Path(env_t).expanduser())
        cands += [Path("/var/tmp/gs_web_templates"), Path("/var/tmp/game_sight_work/export_templates")]
        share = Path.home() / ".local" / "share" / "godot" / "export_templates"
        if share.is_dir():
            cands += sorted(share.glob("*"))
        hit = ""
        for c in cands:
            try:
                if c.is_dir() and (any((c / n).is_file() for n in ("web_nothreads_release.zip", "web_release.zip"))
                                   or any(c.glob("web*_release.zip"))):
                    hit = str(c)
                    break
            except OSError:
                continue
        if hit:
            results.append(("Web-Export-Templates", True, hit))
        else:
            results.append(("Web-Export-Templates", False,
                            "keine gefunden -> nur für eigene HTML5-Exporte/Test-Gruppe 10 nötig (holen mit: python3 tests/fetch_export_templates.py)"))
    except Exception as e:
        results.append(("Web-Export-Templates", False, str(e)))

    # Offizielle Godot-Demos im Test-Cache (Suite-Gruppe 12)
    try:
        demos = work_base_for_inspection().parent / "godot_demos"
        if not demos.is_dir():
            demos = Path("/var/tmp/godot_demos")
        found = sorted(p.name for p in demos.iterdir() if p.is_dir() and (p / "project.godot").is_file()) if demos.is_dir() else []
        if found:
            results.append(("Godot-Demos (Cache)", True, ", ".join(found[:6])))
        else:
            results.append(("Godot-Demos (Cache)", False,
                            "keine -> optional für Test-Gruppe 12 (holen mit: python3 tests/fetch_godot_demo.py --demo 2d/dodge_the_creeps)"))
    except Exception as e:
        results.append(("Godot-Demos (Cache)", False, str(e)))

    # Bereits geladene Godot-Binaries (Cache) inkl. Prüfsummen-Status
    try:
        cached = [p for p in (work_base_for_inspection() / "godot_cache").glob("*/**/Godot_v*") if p.is_file()]
        if cached:
            notes = []
            for c in cached[:3]:
                status, _verified = cached_binary_integrity(Path(c))
                notes.append(f"{Path(c).name} — {status}")
            results.append(("Godot im Cache", True, ", ".join(notes)))
        else:
            results.append(("Godot im Cache", False, "noch kein Binary geladen -> wird beim ersten Godot-Lauf geholt"))
    except Exception as e:
        results.append(("Godot im Cache", False, str(e)))

    # Wo würde gearbeitet, und reicht der Platz dort? (v1.4.37 — vorher schwieg die Ordnerwahl)
    try:
        # create=False: `--check` legt keine Ordner an (v1.4.38) — auch keinen Ausweichordner.
        results.append(work_root_row(work_root_choice(_check_work_root(), create=False)[1]))
    except WorkDirUnusable as e:
        results.append(("Arbeitsordner", False, f"nicht nutzbar: {e}"))

    # Wohin würde ein Godot-Download gehen? (v1.4.35 — vorher schwieg der Ausweichordner)
    results.append(godot_download_target_row(work_base_for_inspection()))

    try:
        rss = current_rss_mb()
        if rss is None:
            results.append(("Speicher (RSS)", True, "nicht messbar auf dieser Plattform"))
        elif rss >= 2048.0:
            results.append(("Speicher (RSS)", False,
                            f"{rss:.0f} MB — sehr hoch; ein Lauf braucht normalerweise < 500 MB "
                            f"(parallele Läufe beenden oder --work-dir prüfen)"))
        else:
            results.append(("Speicher (RSS)", True, f"{rss:.0f} MB aktuell verbraucht"))
    except Exception as e:
        results.append(("Speicher (RSS)", True, f"nicht prüfbar: {e}"))

    _human(f"{'Komponente':<28} {'Status':<8} Info")
    _human("-" * 90)
    all_ok = True
    for name, ok, info in results:
        status = "OK" if ok else "FEHLT"
        if not ok:
            all_ok = False
        _human(f"{name:<28} {status:<8} {info}")
    _human("-" * 90)
    if all_ok:
        _human("[GameSight] Alle Kern-Komponenten sind bereit. Game Sight kann direkt ausgeführt werden.")
    else:
        _human("[GameSight] Einige Komponenten fehlen — Game Sight hat eingebaute Fallbacks, siehe oben.")
        _human("[GameSight] Für C#-Projekte wird dotnet beim ersten Lauf automatisch installiert (~200 MB, einmalig).")

    if _JSON_CHECK_ACTIVE:
        payload = {
            "version": VERSION,
            "all_ok": all_ok,
            "components": [
                {"name": name, "ok": ok, "info": info} for name, ok, info in results
            ],
        }
        print(_json_text(payload))
    return 0


def md_plain(text: Any, max_len: int = 200) -> str:
    """Einzeiliger Klartext für Markdown-Überschriften (Zeilenumbrüche/Tabs zusammengefasst).

    `<`/`>` werden entschärft: Der Projektname kommt aus dem (potenziell fremden) `project.godot`.
    Ungefiltert könnte `<img onerror=…>` in einem Markdown-Viewer ausgeführt werden (v1.4.6).
    Bewusst nur spitze Klammern — `&` bleibt lesbar ("Härte & Mut").
    """
    flat = re.sub(r"\s+", " ", str(text)).strip()[:max_len]
    return flat.replace("<", "&lt;").replace(">", "&gt;")


def md_inline_safe(text: Any, max_len: int = 600) -> str:
    """Macht beliebigen Text sicher für eine Markdown-Inline-Code-Spanne."""
    s = str(text).replace("`", "'").replace("\r", " ").replace("\n", " ⏎ ")
    return s[:max_len]


def original_path_hint(rel: str, src_info: Dict[str, Any]) -> str:
    """Übersetzt einen Pfad INNERHALB der isolierten Kopie zurück in die Originalquelle.

    Wichtig für --list-projects/--dry-run: die Kopie liegt unter /var/tmp und wird am Ende
    des Laufs gelöscht — Pfade daraus sind für den Nutzer wertlos.
    """
    rel = "" if rel in (".", "./") else rel
    st = str(src_info.get("source_type") or "")
    if st in ("local_project", "auto_discovered"):
        base = str(src_info.get("original_path") or src_info.get("found_at") or "")
        if not base:
            return rel or "."
        return str(Path(base) / rel) if rel else base
    if st == "zip":
        sub = src_info.get("used_subdir_in_zip") or ""
        inner = "/".join([x for x in (sub, rel) if x and x != "."])
        return f"{src_info.get('zip', 'ZIP')}" + (f"  (im ZIP: {inner or '.'})" if inner else "")
    if st == "repo":
        sub = src_info.get("used_subdir_in_repo") or ""
        inner = "/".join([x for x in (sub, rel) if x and x != "."])
        return f"{src_info.get('repo_url', 'Repo')} @ {src_info.get('ref', 'default')}" + (f"  (im Repo: {inner})" if inner else "")
    return rel or "."


def run_list_projects(args: argparse.Namespace, work_base: Path) -> int:
    """Alle gefundenen Projekte auflisten und beenden.

    Arbeitet bewusst OHNE Projektkopie (nur Lesen) — bei großen Repos kostet das sonst
    unnötig Zeit und Plattenplatz, und es wird hier nichts verändert.
    """
    _human(f"[GameSight] Suche alle Projekte (v{VERSION}) ...\n")
    # v1.4.39: kein mkdir — `prepare_source` legt nur an, was es für --repo/--zip wirklich braucht.
    run_dir = work_base / f"run_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"
    out_dir = Path(args.out).expanduser().resolve()
    try:
        try:
            iso, src_info = prepare_source(args, run_dir, out_dir, copy_source=False)
        except Exception as e:
            log(f"FEHLER beim Quellen-Vorbereiten: {e}")
            return 2

        copied = not src_info.get("copy_skipped")
        godots = find_project_godots(iso, max_depth=7, extra_skip=[out_dir])
        webs = find_web_roots(iso, max_depth=5, extra_skip=[out_dir])

        def show(p: Path) -> None:
            try:
                rel = str(p.relative_to(iso)) if p != iso else "."
            except Exception:
                rel = str(p)
            hint = original_path_hint(rel, src_info) if copied else str(p)
            _human(f"  - {hint}")
            if copied and hint != rel:
                _human(f"      (in der isolierten Arbeitskopie: {p})")

        _human("Gefundene Godot-Projekte (project.godot):")
        if godots:
            for g in godots:
                show(g.parent)
        else:
            _human("  (keine)")
        _human()
        _human("Gefundene Web-Projekte (index.html / package.json):")
        if webs:
            for w in webs:
                show(w)
        else:
            _human("  (keine)")
        _human()
        _human("Nutze --project <oben genannter Originalpfad> um ein spezifisches Projekt zu sichten, oder --engine godot/web.")
        if copied:
            _human("Hinweis: Pfade in der isolierten Arbeitskopie werden nach dem Lauf gelöscht — nutze immer die Originalpfade.")
        return 0
    finally:
        cleanup_run_dir(run_dir, getattr(args, "keep_work", False))


def run_dry_run(args: argparse.Namespace, work_base: Path, out_dir: Path,
                work_info: Optional[Dict[str, Any]] = None) -> int:
    """Prepare source, detect engine, verify startability — WITHOUT screenshots."""
    _human(f"[GameSight] Dry-Run (v{VERSION}) — Quelle prüfen ohne Aufnahme ...\n")
    # v1.4.39: für lokale Projekte wird hier nichts angelegt (kein Arbeits-, kein Lauf-Ordner).
    run_dir = work_base / f"run_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"
    problems: List[str] = []
    # v1.4.37: eine zu kleine oder erfundene Arbeitsablage gehört in die Startbarkeits-Diagnose.
    if work_root_note(work_info):
        problems.append(work_root_note(work_info))
    try:
        iso, src_info = prepare_source(args, run_dir, out_dir, copy_source=False)
        if src_info.get("copy_skipped"):
            log(f"Dry-Run arbeitet direkt auf der Quelle (keine Kopie nötig): {iso}")
        else:
            log(f"Quelle vorbereitet: {src_info.get('desc', 'unbekannt')} -> {iso}")
    except Exception as e:
        log(f"FEHLER beim Quellen-Vorbereiten: {e}")
        _human(f"[GameSight] DRY-RUN FEHLGESCHLAGEN: {e}")
        cleanup_run_dir(run_dir, getattr(args, "keep_work", False))
        return 2

    try:
        # Engine-Erkennung (wie im Hauptlauf, aber ohne Inspektions-Lauf)
        chosen_engine = args.engine
        if chosen_engine == "auto":
            if (iso / "project.godot").exists():
                chosen_engine = "godot"
            else:
                subs_g = find_project_godots(iso, max_depth=3, extra_skip=[out_dir])
                idx_p, _ = find_web_entry_in_copy(iso)
                if subs_g and not idx_p:
                    chosen_engine = "godot"
                elif subs_g and (iso / "project.godot").exists():
                    chosen_engine = "godot"
                elif idx_p:
                    chosen_engine = "web"
                elif (iso / "package.json").exists():
                    chosen_engine = "web"
                else:
                    deep_g = find_project_godots(iso, max_depth=7, extra_skip=[out_dir])
                    chosen_engine = "godot" if deep_g else "web"
        args.engine = chosen_engine
        log(f"Erkannter Modus: {chosen_engine}.")

        # Start-Check (ohne Screenshots)
        if chosen_engine == "godot":
            godot_iso = iso
            if not (godot_iso / "project.godot").exists():
                gs = find_project_godots(iso, max_depth=6, extra_skip=[out_dir])
                if not gs:
                    problems.append("project.godot nicht gefunden")
                    _human("[GameSight] DRY-RUN: KEIN Godot-Projekt gefunden.")
                else:
                    godot_iso = gs[0].parent
                    log(f"Godot-Projektordner in Kopie: {godot_iso}")
                    _human("[GameSight] DRY-RUN: Godot-Projekt erkannt.")
            else:
                _human("[GameSight] DRY-RUN: Godot-Projekt erkannt.")
        else:
            idx_p, _ = find_web_entry_in_copy(iso)
            if idx_p:
                _human("[GameSight] DRY-RUN: Web-Projekt erkannt (Einstiegspunkt gefunden).")
            else:
                problems.append("Web-Einstiegspunkt (index.html / package.json) nicht gefunden")
                _human("[GameSight] DRY-RUN: Web-Modus, aber Einstiegspunkt nicht sicher gefunden.")

        # Render-Voraussetzungen der Umgebung prüfen — sonst ist "Start ist möglich" eine falsche Zusage:
        hints: List[str] = []
        if chosen_engine == "godot":
            if not shutil.which("xvfb-run") and not os.environ.get("DISPLAY"):
                problems.append(
                    "Kein 'xvfb-run'/Xvfb und kein DISPLAY gefunden — Godot kann ohne virtuellen Bildschirm keine echten Pixel rendern "
                    "(Installation: apt-get install xvfb)."
                )
            # v1.4.33: --godot-bin **und** GODOT_BIN werden wirklich geprüft. Vorher zählte ein
            # gesetztes GODOT_BIN schon als "Godot vorhanden" (auch wenn der Pfad ins Leere zeigte),
            # und ein Ordner als --godot-bin galt als brauchbare Binary.
            gpath, gsrc, gproblem = explicit_godot_binary(args)
            if gproblem:
                problems.append(f"{gsrc} {gproblem} — ein Lauf würde mit Exit-Code 2 abbrechen")
            has_godot = bool(gpath) or bool(shutil.which("godot")) or bool(shutil.which("godot4"))
            if not has_godot and gproblem:
                # Kein Widerspruch: der Lauf bricht ab, also wird hier auch nichts geladen.
                hints.append(f"Ohne {gsrc} würde Game Sight die passende Version selbst von GitHub laden (Netz nötig).")
            elif not has_godot:
                try:
                    cached = [p for p in (work_base / "godot_cache").glob("*/**/Godot_v*") if p.is_file()]
                except Exception:
                    cached = []
                if cached:
                    hints.append(f"Godot-Binary im Cache gefunden: {cached[0]}")
                else:
                    hints.append("Godot-Binary ist lokal nicht vorhanden — beim echten Lauf lädt Game Sight sie automatisch von GitHub (Netz nötig).")
        else:
            chrome_bin = ""
            _chrome_problem = explicit_chrome_problem(getattr(args, "chrome", "") or None)
            if _chrome_problem:
                # v1.4.32: vorher meldete der Dry-Run still irgendeinen anderen Browser als Hinweis.
                problems.append(f"{_chrome_problem} — ein Lauf würde mit Exit-Code 2 abbrechen")
                try:
                    _sub = find_chromium_binary(None)
                except Exception:
                    _sub = ""
                if _sub:
                    hints.append(f"Ohne --chrome würde Game Sight {_sub} nutzen.")
            else:
                try:
                    chrome_bin = find_chromium_binary(getattr(args, "chrome", "") or None)
                except Exception:
                    chrome_bin = ""
            pw_found = False
            try:
                import importlib.util as _ilu
                pw_found = _ilu.find_spec("playwright") is not None
            except Exception:
                pw_found = False
            _problem, _hint = web_browser_status(chrome_bin, pw_found)
            if _problem and not _chrome_problem:
                problems.append(_problem)
            if _hint:
                hints.append(_hint)

        for h in hints:
            log(f"Hinweis: {h}")

        # v1.4.36: „original_untouched“ ist auch im Dry-Run ein Messwert, keine Zusage.
        _dry_warn = verify_original_untouched(src_info, out_dir, work_base)
        if _dry_warn:
            problems.append(_dry_warn)
            log("WARNUNG: " + _dry_warn)

        if args.json_summary:
            payload = {
                "version": VERSION,
                "mode": "dry-run",
                "engine": args.engine,
                "out_dir": str(out_dir),
                "problems_count": len(problems),
                "problems": problems,
                "hints": hints,
                "source_info": src_info,
            }
            print(_json_text(payload))
        else:
            _human("-" * 78)
            if problems:
                _human("[GameSight] DRY-RUN: Probleme gefunden — siehe oben.")
            else:
                _human("[GameSight] DRY-RUN: Projektstart ist möglich. Starte den vollen Lauf ohne --dry-run.")
            _human("-" * 78)
        return 0 if not problems else 1
    finally:
        cleanup_run_dir(run_dir, getattr(args, "keep_work", False))


def print_agent_guide(out_dir: Path, summary: Dict[str, Any]) -> None:
    """Print structured, numbered instructions for the agent after the run."""
    _human()
    _human("=" * 78)
    _human("ANWEISUNG FÜR DEN KI-AGENTEN (Game Sight — direkt ausführen)")
    _human("=" * 78)
    _human("1. Prüfe vor dem Lauf die Umgebung mit --check (und --json-check für JSON).")
    _human("   Vor dem vollen Lauf kann --dry-run die Projekt-Startbarkeit prüfen (ohne Screenshots).")
    _human(f"2. Lies den Bericht: {(out_dir / 'BERICHT_FUER_AGENTEN.md').resolve()}")
    sheets = summary.get("contact_sheets", [])
    if sheets:
        _human("3. Lade JEDES Kontaktblatt mit deinem Werkzeug `read_file` in den Kontext:")
        for s in sheets:
            _human(f"   - {s}")
    _human("4. `present_file` zeigt Bilder nur dem MENSCHEN — nicht dir!")
    _human("5. Beschreibe dem Menschen ehrlich, was du WIRKLICH auf den Bildern siehst.")
    _human("   Wenn read_file dir keine Pixel liefert, sage das offen — erfinde nichts.")
    _human(f"6. Zeige dem Menschen die Galerie mit: {(out_dir / 'galerie.html').resolve()}")
    _human("7. Wichtig bei verbundenem GitHub-Repo: Erledige das VOR Merge/Close des PRs!")
    _human("=" * 78)
    _human()


def main(argv: Optional[List[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)

    # Sofort global setzen: `_json_stdout()` entscheidet damit für JEDEN Pfad (dry-run, Lauf,
    # --check), ob Menschen-Ausgaben auf stderr gehören. Vorher wurde `_GS_ARGS` nur im
    # --check-Zweig gesetzt — deshalb blieb stdout bei `--json-summary` weiter verunreinigt (v1.4.28).
    global _GS_ARGS
    _GS_ARGS = args

    if args.version:
        print(f"Game Sight v{VERSION}")
        return 0

    if args.check:
        return run_check()

    _plat_note = platform_support_note()
    if _plat_note:
        log(f"Plattform-Hinweis: {_plat_note}")

    for w in sanitize_args(args):
        if getattr(args, "json_summary", False):
            print(f"[GameSight] Parameter-Hinweis: {w}", file=sys.stderr, flush=True)
        else:
            log(f"Parameter-Hinweis: {w}")

    t_start = time.time()
    out_dir = Path(args.out).expanduser().resolve()
    # v1.4.39: `--dry-run` und `--list-projects` beantworten nur eine Frage — sie legen weder
    # Ausgabeordner noch Arbeitsordner an. Vorher blieben nach einem Dry-Run ein leerer
    # Ausgabeordner (mit logs/) und ein leerer Arbeitsordner zurück.
    _info_mode = bool(args.dry_run or args.list_projects)
    try:
        prepare_out_dir(out_dir, create=not _info_mode)
    except Exception as e:
        # v1.4.30: klarer Abbruch statt stiller Umleitung. Früher lief der komplette Lauf
        # (inklusive Godot-Download) in ./game_sight_out — mitten im Repo des Nutzers.
        # v1.4.40: der Notfallort wird gesucht (Temp -> neben --out -> cwd) und im JSON als
        # Ausweichort gekennzeichnet; scheitert alles, gibt es eine klare Meldung statt Traceback.
        target = emergency_out_dir(prefer_near=out_dir)
        log(f"FEHLER: Ausgabeordner {out_dir} ist nicht nutzbar ({e}).")
        log("Es wird KEIN Lauf gestartet — kein Screenshot, kein Download.")
        _tmp_report = False
        if target is None:
            log("WARNUNG: Es wurde kein beschreibbarer Ort für einen Notfallbericht gefunden "
                "(Temp-Verzeichnis, Umgebung von --out und Arbeitsverzeichnis sind unbrauchbar) — "
                "es gibt daher KEINEN Bericht. Bitte Platz schaffen und erneut starten.")
        else:
            _tmp_report = emergency_dir_is_temporary(target)
            try:
                write_emergency_report(target, e, requested_out=out_dir, temporary=_tmp_report)
                log(f"Notfall-Bericht geschrieben: {target / 'BERICHT_FUER_AGENTEN.md'}")
                if _tmp_report:
                    log("Achtung: dieser Ordner ist temporär (System-Temp) — er kann beim nächsten "
                        "Neustart verschwinden. Bericht bitte jetzt lesen oder kopieren.")
            except Exception as e2:  # pragma: no cover - letzte Rückfalllinie
                log(f"Notfall-Bericht konnte nicht geschrieben werden: {e2}")
        if getattr(args, "json_summary", False):
            print(_json_text({"version": VERSION, "fatal_error": str(e),
                              "requested_out_dir": str(out_dir),
                              "out_dir": str(target) if target is not None else None,
                              "out_dir_is_fallback": True,
                              "out_dir_temporary": _tmp_report,
                              "report_md": str(target / "BERICHT_FUER_AGENTEN.md") if target else None}))
        return 2
    aborted_by = install_abort_handlers()
    if aborted_by:
        log("Abbruch-Signale " + ", ".join(signal.Signals(n).name for n in aborted_by)
            + " werden aufgeräumt behandelt (Kindprozesse beendet, Bericht geschrieben).")
    _work_warn = ""
    try:
        work_base, work_info = work_root_choice(args.work_dir, create=not _info_mode)
        _work_warn = work_root_note(work_info)
        if _work_warn:
            log("WARNUNG: " + _work_warn)
        else:
            log(f"Arbeitsordner: {work_base}")
    except WorkDirUnusable as e:
        # v1.4.31: gleiche Regel wie beim Ausgabeordner — sichtbar abbrechen statt still umleiten.
        # Früher landeten Godot-Download und Projektkopie in einem erfundenen Temp-Ordner.
        requested_work = Path(args.work_dir or os.environ.get("GAME_SIGHT_WORK_DIR", "")).expanduser()
        log(f"FEHLER: Arbeitsordner ist nicht nutzbar: {e}.")
        log("Es wird KEIN Lauf gestartet — kein Screenshot, kein Download.")
        try:
            write_emergency_report(out_dir, e, requested=requested_work,
                                   requested_key="requested_work_dir", requested_label="Arbeitsordner",
                                   title="Arbeitsordner unbrauchbar", flag="--work-dir",
                                   example="/var/tmp/game_sight_work", component="work-dir beschreibbar",
                                   temporary=False,
                                   target_note=f"Der Notfallbericht liegt im nutzbaren Ausgabeordner: `{out_dir}`")
            log(f"Notfall-Bericht geschrieben: {out_dir / 'BERICHT_FUER_AGENTEN.md'}")
        except Exception as e2:  # pragma: no cover - letzte Rückfalllinie
            log(f"Notfall-Bericht konnte nicht geschrieben werden: {e2}")
        if getattr(args, "json_summary", False):
            print(_json_text({"version": VERSION, "fatal_error": str(e),
                              "requested_work_dir": str(requested_work),
                              "out_dir": str(out_dir), "out_dir_is_fallback": False,
                              "out_dir_temporary": False}))
        return 2
    # v1.4.45: `--dry-run` und `--list-projects` beantworten nur eine Frage — sie haben nichts
    # gelöscht. Vorher lief das Aufräumen davor und entfernte dabei Rest-Ordner (samt Projektkopie).
    _stale = prune_stale_run_dirs(work_base, delete=not _info_mode)
    if _info_mode:
        if _stale:
            log(f"Auskunftsmodus: es wird nichts gelöscht — {len(_stale)} Rest-Ordner aus früheren "
                f"Läufen bleiben liegen ({', '.join(_stale[:3])}"
                f"{' …' if len(_stale) > 3 else ''}); ein echter Lauf räumt sie auf.")
    else:
        for stale in _stale:
            log(f"Aufgeräumt: Rest-Ordner {stale} aus einem früheren, hart abgebrochenen Lauf "
                f"(leer ab 24 h, mit Inhalt ab 72 h — Kopien alter Läufe werden nicht ewig aufbewahrt).")
    run_dir = work_base / f"run_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"

    if args.list_projects:
        rc_lp = run_list_projects(args, work_base)
        cleanup_temp_work_root(work_base, work_info, getattr(args, "keep_work", False))
        return rc_lp

    if args.dry_run:
        rc_dry = run_dry_run(args, work_base, out_dir, work_info)
        cleanup_temp_work_root(work_base, work_info, getattr(args, "keep_work", False))
        return rc_dry

    if args.quick:
        args.frames = "1,20"
        args.click_frames = "10"
        args.scene_limit = 0
        args.main_timeout = 25
        args.import_timeout = 120
        args.scene_timeout = 30
        log("Schnellmodus aktiviert: reduzierte Frames, keine Szenen-Stichprobe, kürzere Timeouts.")

    # v1.4.53: Jetzt beginnt der echte Lauf (`--version`, `--check`, `--list-projects` und `--dry-run`
    # sind oben schon zurückgekehrt). Registry frisch — sonst gelten Logs eines früheren Laufs im selben
    # Prozess (Tests, Fallback) als „eigene“ — und merken, dass überhaupt ein Lauf stattfand.
    global _RUN_ATTEMPTED
    _LOG_FILES_WRITTEN.clear()
    _RUN_ATTEMPTED = True
    # v1.4.39: erst der echte Lauf braucht einen Lauf-Ordner (`prepare_source` legt ihn bei
    # --repo/--zip selbst an; die Auskunfts-Zweige oben kehren vorher zurück).
    run_dir.mkdir(parents=True, exist_ok=True)
    mark_run_dir(run_dir)
    try:
        lock_path = acquire_run_lock(out_dir, allow_parallel=bool(getattr(args, "allow_parallel", False)))
    except RunAlreadyActive as e:
        log(str(e))
        # v1.4.48: Im Ausgabeordner kann der Bericht eines FRÜHEREN Laufs liegen. Er beschreibt diesen
        # Lauf nicht — ohne diesen Satz hielt ein Agent ihn für das Ergebnis seines Aufrufs.
        _old_md = out_dir / "BERICHT_FUER_AGENTEN.md"
        if _old_md.exists():
            log(f"Der dort liegende Bericht ({_old_md}) stammt von einem früheren Lauf und wurde NICHT "
                f"überschrieben — er beschreibt diesen Aufruf nicht.")
        cleanup_run_dir(run_dir, False)
        cleanup_temp_work_root(work_base, work_info, getattr(args, "keep_work", False))
        return EXIT_ALREADY_RUNNING

    log(f"Starte Game Sight v{VERSION} — Arbeitsbasis: {work_base}, Ausgabe: {out_dir}")
    try:
        iso, src_info = prepare_source(args, run_dir, out_dir)
        chosen_engine = args.engine
        if chosen_engine == "auto":
            if (iso / "project.godot").exists():
                chosen_engine = "godot"
            else:
                # Unterordner mit project.godot vorhanden? Dann trotzdem godot; sonst web suchen:
                subs_g = find_project_godots(iso, max_depth=3, extra_skip=[out_dir])
                idx_p, _ = find_web_entry_in_copy(iso)
                if subs_g and not idx_p:
                    chosen_engine = "godot"
                elif subs_g and (iso / "project.godot").exists():
                    chosen_engine = "godot"
                elif idx_p:
                    chosen_engine = "web"
                elif (iso / "package.json").exists():
                    chosen_engine = "web"
                else:
                    # Auch eine tiefere Suche versuchen, bevor wir aufgeben:
                    deep_g = find_project_godots(iso, max_depth=7, extra_skip=[out_dir])
                    if deep_g:
                        chosen_engine = "godot"
                    else:
                        chosen_engine = "web"
        args.engine = chosen_engine
        log(f"Modus: {chosen_engine}. Isolierte Projektkopie: {iso}")

        if chosen_engine == "godot":
            godot_iso = iso
            if not (godot_iso / "project.godot").exists():
                gs = find_project_godots(iso, max_depth=6, extra_skip=[out_dir])
                if not gs:
                    raise RuntimeError(f"--engine godot angefordert, aber in der isolierten Kopie {iso} wurde keine project.godot gefunden.")
                godot_iso = gs[0].parent
                log(f"Nutze Godot-Projektordner in Kopie: {godot_iso}")
            res = inspect_godot(godot_iso, args, out_dir, work_base, run_dir)
        else:
            res = inspect_web(iso, args, out_dir, work_base, run_dir)

        elapsed = time.time() - t_start
        # v1.4.37: eine zu kleine/erfundene Arbeitsablage ist ein Befund, keine Nebensache.
        if _work_warn:
            res.setdefault("warnings_report", []).append(_work_warn)
            res["work_dir_info"] = work_info
        # v1.4.36: „Original unverändert“ wird gemessen, nicht behauptet.
        _orig_warn = verify_original_untouched(src_info, out_dir, work_base)
        if _orig_warn:
            res.setdefault("warnings_report", []).append(_orig_warn)
            log("WARNUNG: " + _orig_warn)
        elif src_info.get("original_fingerprint_before") is not None:
            log(f"Original unverändert (geprüft: {src_info.get('original_fingerprint_after', {}).get('files')} Dateien, "
                f"Fingerabdruck vor/nach identisch).")
        summary = write_reports(out_dir, args, src_info, res, elapsed)
        _rw_errors = summary.get("report_write_errors") or []
        if _rw_errors:
            log("WARNUNG: Teile des Berichts konnten nicht am gewünschten Ort geschrieben werden: "
                + ", ".join(_rw_errors) + ".")
            _md_seen = summary.get("report_md_path")
            if _md_seen and Path(_md_seen) != (out_dir / "BERICHT_FUER_AGENTEN.md"):
                log(f"Der Bericht liegt ausweichlich hier: {_md_seen}")

        if args.json_summary:
            jsum = {
                "version": VERSION,
                "engine": args.engine,
                "out_dir": str(out_dir),
                "screenshots_count": summary.get("screenshots_count", 0),
                "contact_sheets": summary.get("contact_sheets", []),
                "problems_count": len(summary.get("problems", [])),
                "elapsed_s": round(elapsed, 1),
                "report_md": summary.get("report_md_path") or str(out_dir / "BERICHT_FUER_AGENTEN.md"),
                "report_write_errors": _rw_errors,
                "galerie_html": str(out_dir / "galerie.html"),
                # v1.4.57: Die Maschinen-Zusammenfassung verschwieg alle Vorbehalte, die der Bericht
                # ausspricht. Wer nur `--json-summary` liest, sah „problems_count: 0“ und hielt den Lauf
                # für unauffällig — obwohl z. B. keine Logdatei existierte oder Rest-Bilder dalagen.
                "warnings_count": len(summary.get("warnings") or []),
                "warnings": list(summary.get("warnings") or [])[:20],
                "broken_shots": list(summary.get("broken_shots") or []),
            }
            print(_json_text(jsum))

        if args.guide:
            print_agent_guide(out_dir, summary)

        if int(summary.get("screenshots_count") or 0) == 0:
            log("ACHTUNG: Es wurde KEIN einziger Screenshot erzeugt — der Lauf gilt als fehlgeschlagen (Exit-Code 3). "
                "Ursachen stehen im Bericht unter 'Auffälligkeiten' bzw. 'Fehler aus Logs'.")
        log(f"FERTIG in {round(elapsed,1)}s! {summary['screenshots_count']} Screenshots, {len(summary['contact_sheets'])} Kontaktblatt/Blätter.")
        for sp in summary["contact_sheets"]:
            log(f"Kontaktblatt (bitte mit read_file ansehen!): {sp}")
        if summary.get("report_md_path"):
            log(f"Bericht für den Agenten: {Path(summary['report_md_path']).resolve()}")
        else:
            # v1.4.47: ohne Bericht ist der Lauf kein Erfolg — der Agent bekäme sonst nur Bilder ohne
            # jede Erklärung. Exit-Code 2 heißt genau das: Bericht nötig, Bericht nicht da.
            log("FEHLER: Der Bericht konnte NIRGENDS geschrieben werden (kein Platz, keine Rechte) — "
                "Exit-Code 2. Die Bilder in shots/ bleiben, wo sie sind.")
            return 2
        log(f"Galerie für den Menschen (mit present_file zeigbar): {(out_dir / 'galerie.html').resolve()}")
        return 3 if int(summary.get("screenshots_count") or 0) == 0 else 0
    except KeyboardInterrupt as e:
        kill_active_children()
        elapsed = time.time() - t_start
        rc = signal_exit_code(e)
        if rc == 130:
            reason = "Strg-C"
            how = "manuell abgebrochen"
        else:
            signum = getattr(e, "signum", 0) or 0
            try:
                sname = signal.Signals(int(signum)).name
            except (ValueError, TypeError):
                sname = f"Signal {signum}"
            reason = f"{sname} von außen (Timeout/Cancel)"
            how = f"von außen beendet ({sname})"
        _imgs = count_output_images(out_dir)
        _img_note = (f"Bereits erzeugte Screenshots liegen in `shots/` ({_imgs})." if _imgs
                     else "Es liegt noch kein Screenshot in `shots/`.")
        safe_write_report(
            out_dir / "BERICHT_FUER_AGENTEN.md",
            f"# Game Sight — abgebrochen ({md_inline_safe(reason)})\n\nDer Lauf wurde nach "
            f"{round(elapsed, 1)} s {how}. {_img_note} Godot/Xvfb-Prozesse wurden beendet.\n",
            label="Abbruchbericht", near=out_dir,
        )
        log(f"Abgebrochen ({reason}) — Kindprozesse beendet.")
        return rc
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        elapsed = time.time() - t_start
        _imgs = count_output_images(out_dir)
        _img_note = (f"Es liegen {_imgs} bereits erzeugte Bild(er) in `shots/`."
                     if _imgs else "Es liegt noch kein Screenshot in `shots/`.")
        err_md = (
            "# Game Sight — Bericht (Abbruch vor/bei der Sichtung)\n\n"
            f"Game Sight ist nach {round(elapsed,1)} s mit einem Fehler abgebrochen. {_img_note}\n"
            "Ein vollständiger Lauf war nicht möglich.\n\n"
            f"**Fehlermeldung:** `{md_inline_safe(e)}`\n\n"
            "## Hinweise für den KI-Agenten\n"
            "- Sage dem Menschen ehrlich, dass dieser Lauf **kein fertiges Bildset** erzeugt hat (behalte dir keine erfundenen Szenen aus!).\n"
            f"- Schau im Ordner `{str(out_dir)}` bzw. `{str(out_dir / 'logs')}` nach vorhandenen Teil-Ergebnissen oder Logs.\n"
            "- Wenn die Quelle nicht gefunden wurde: Prüfe den Pfad und rufe Game Sight erneut mit `--project <Ordner>`, `--repo OWNER/REPO` oder `--zip <datei.zip>` auf.\n"
            "- Falls Python-Pakete fehlen (z. B. Pillow für schöne JPG-Kontaktblätter, playwright für Web): Game Sight hat eingebaute Fallbacks, aber meldet exakt, was fehlte.\n\n"
            "## Technische Fehlerdetails (Traceback)\n```\n" + tb[-3000:] + "\n```\n"
        )
        _md_where = safe_write_report(out_dir / "BERICHT_FUER_AGENTEN.md", err_md,
                                      label="Notfallbericht", near=out_dir)
        _json_where = safe_write_report(
            out_dir / "report.json",
            _json_text({"fatal_error": str(e), "out_dir": str(out_dir),
                        "screenshots_in_shots": _imgs,
                        "report_md": str(_md_where) if _md_where else None}),
            label="report.json", near=out_dir,
            fallback_dir=(_md_where.parent if _md_where else None))
        log(f"FEHLER (Abbruch): {e}")
        if _md_where:
            log(f"Notfall-Bericht geschrieben: {_md_where}")
        else:
            log("Notfall-Bericht konnte NIRGENDS geschrieben werden — es gibt keinen Bericht für diesen Lauf.")
        if _json_where is None:
            log("report.json konnte NIRGENDS geschrieben werden.")
        return 2
    finally:
        release_run_lock(lock_path)
        if _ACTIVE_PGIDS:
            log(f"Räume {len(_ACTIVE_PGIDS)} noch laufende Kindprozessgruppe(n) auf.")
            kill_active_children()
        unmark_run_dir(run_dir)
        if args.keep_work and run_dir.exists():
            mark_kept_run_dir(run_dir)
        cleanup_run_dir(run_dir, args.keep_work)
        cleanup_temp_work_root(work_base, work_info, getattr(args, "keep_work", False))


if __name__ == "__main__":
    sys.exit(main())
