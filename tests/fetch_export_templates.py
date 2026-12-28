#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Holt die offiziellen Godot-**Web-Export-Templates** für den Live-HTML5-Export-Test (Suite-Gruppe 10).

Warum das nötig ist: Godot veröffentlicht Export-Templates nur als ein großes Paket
(`Godot_v<version>_export_templates.tpz`, ~1,28 GB). Für den Web-Test brauchen wir daraus nur
`templates/web_nothreads_release.zip` und `templates/web_release.zip` (~20–40 MB).

Dieses Skript lädt das `.tpz` einmal in einen **Cache außerhalb des Repos** (Default
`/var/tmp/gs_templates_cache/<tag>.tpz`, wiederverwendbar/abbrechbar) und entpackt nur die
Web-Templates in einen Zielordner. Nichts davon gehört ins Git-Repo.

Beispiele:
    python3 tests/fetch_export_templates.py --dry-run
    python3 tests/fetch_export_templates.py                     # Cache + /var/tmp/gs_web_templates
    python3 tests/fetch_export_templates.py --dest /pfad --tag 4.7.2-stable
    python3 tests/run_tests.py --groups 10 --web-templates-dir /var/tmp/gs_web_templates

Exit-Codes: 0 = ok, 1 = Download/Entpacken fehlgeschlagen, 2 = Templates unvollständig.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

DEFAULT_TAG = "4.7.2-stable"
RELEASE_URL = "https://github.com/godotengine/godot/releases/download/{tag}/Godot_v{tag}_export_templates.tpz"
DEFAULT_CACHE = Path("/var/tmp/gs_templates_cache")
DEFAULT_DEST = Path("/var/tmp/gs_web_templates")
WEB_TEMPLATE_NAMES = ("web_nothreads_release.zip", "web_release.zip")
MAX_TPZ_BYTES = 2 * 1024 ** 3  # 2 GB Sicherheitsnetz


def tpz_url(tag: str = DEFAULT_TAG) -> str:
    return RELEASE_URL.format(tag=tag)


def tpz_cache_path(tag: str = DEFAULT_TAG, cache_dir: Path = DEFAULT_CACHE) -> Path:
    return cache_dir / f"Godot_v{tag}_export_templates.tpz"


def download_tpz(url: str, dest: Path, timeout_s: float = 1800) -> Path:
    """Lädt das .tpz (curl mit Resume, sonst urllib). Bricht bei >2 GB ab."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    curl = shutil.which("curl")
    if curl:
        cmd = [curl, "-fSL", "--retry", "2", "-C", "-", url, "-o", str(dest)]
        rc = subprocess.run(cmd, capture_output=True, text=True).returncode
        if rc != 0 or not dest.is_file() or dest.stat().st_size < 1024:
            raise RuntimeError(f"Download fehlgeschlagen (curl rc={rc}) für {url}")
    else:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "GameSight/1.0"}),
                                    timeout=timeout_s) as r, open(dest, "wb") as f:
            shutil.copyfileobj(r, f)
    size = dest.stat().st_size
    if size > MAX_TPZ_BYTES:
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"Template-Paket ist mit {size / 1e9:.1f} GB unerwartet groß — verworfen.")
    return dest


def web_member_pairs(tpz_path: Path) -> List[tuple]:
    """(Originalname im Archiv, Ziel-Dateiname) für alle Web-Templates im .tpz.

    Wichtig: Der Originalname wird zum Öffnen gebraucht — Archive von Windows-Rechnern
    enthalten Backslash-Pfade, die `zipfile` nicht normalisiert.
    """
    pairs: List[tuple] = []
    with zipfile.ZipFile(tpz_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            base = info.filename.replace("\\", "/").rsplit("/", 1)[-1]
            if base in WEB_TEMPLATE_NAMES:
                pairs.append((info.filename, base))
    return pairs


def list_web_members(tpz_path: Path) -> List[str]:
    """Nennt die Web-Template-Einträge im .tpz (Originalnamen, z. B. 'templates/web_release.zip')."""
    return [orig for orig, _base in web_member_pairs(tpz_path)]


def extract_web_templates(tpz_path: Path, dest: Path) -> Dict[str, Path]:
    """Entpackt nur die Web-Templates flach nach `dest` und liefert {name: pfad}."""
    dest.mkdir(parents=True, exist_ok=True)
    out: Dict[str, Path] = {}
    with zipfile.ZipFile(tpz_path) as zf:
        for orig, base in web_member_pairs(tpz_path):
            target = dest / base
            with zf.open(orig) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
            out[base] = target
    return out


def have_web_templates(dest: Path) -> bool:
    return any((dest / name).is_file() for name in WEB_TEMPLATE_NAMES)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Lädt die offiziellen Godot-Web-Export-Templates (nur Web-Teil entpackt).")
    ap.add_argument("--tag", default=os.environ.get("GODOT_TAG", DEFAULT_TAG))
    ap.add_argument("--dest", default=str(DEFAULT_DEST))
    ap.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    ap.add_argument("--dry-run", action="store_true", help="Nur zeigen, was geladen würde")
    ap.add_argument("--force", action="store_true", help="Auch wenn im Ziel schon Templates liegen")
    args = ap.parse_args(argv)

    dest = Path(args.dest).expanduser()
    cache = Path(args.cache_dir).expanduser()
    url = tpz_url(args.tag)
    tpz = tpz_cache_path(args.tag, cache)

    if have_web_templates(dest) and not args.force:
        print(f"[Templates] Schon vorhanden in {dest}: "
              + ", ".join(sorted(p.name for p in dest.glob('web*.zip'))))
        return 0

    print(f"[Templates] Godot {args.tag}: {url}")
    if args.dry_run:
        print(f"[Templates] Cache: {tpz} (existiert: {tpz.is_file()}), Ziel: {dest}")
        return 0

    if not tpz.is_file():
        print(f"[Templates] Lade ~1,3 GB nach {tpz} (einmalig, wird zwischengespeichert) ...")
        try:
            download_tpz(url, tpz)
        except Exception as e:
            print(f"[Templates] FEHLER beim Download: {e}", file=sys.stderr)
            return 1
    else:
        print(f"[Templates] Cache-Treffer: {tpz} ({tpz.stat().st_size / 1e6:.0f} MB)")

    try:
        members = list_web_members(tpz)
    except zipfile.BadZipFile as e:
        print(f"[Templates] FEHLER: {tpz} ist kein gültiges ZIP ({e}) — Cache löschen und erneut versuchen.", file=sys.stderr)
        return 1
    if not members:
        print("[Templates] FEHLER: Keine web*_release.zip im Paket gefunden (falsche Version?).", file=sys.stderr)
        return 2

    print("[Templates] Enthalten: " + ", ".join(members))
    try:
        written = extract_web_templates(tpz, dest)
    except Exception as e:
        print(f"[Templates] FEHLER beim Entpacken: {e}", file=sys.stderr)
        return 1

    total = sum(p.stat().st_size for p in written.values())
    print(f"[Templates] OK: {len(written)} Datei(en), {total / 1e6:.0f} MB in {dest}")
    for name, p in sorted(written.items()):
        print(f"  - {name} ({p.stat().st_size / 1e6:.1f} MB)")
    return 0 if have_web_templates(dest) else 2


if __name__ == "__main__":
    sys.exit(main())
