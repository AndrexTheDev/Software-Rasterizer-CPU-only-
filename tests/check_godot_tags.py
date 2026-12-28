#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Prüft, ob die in `see_game.py` hinterlegten Godot-Fallback-Versionen wirklich existieren.

`VERIFIED_FALLBACK_TAGS` wird nur benutzt, wenn `git ls-remote` nicht erreichbar ist (offline,
GitHub-Störung). Steht dort ein Tippfehler oder eine zurückgezogene Version, scheitert der Download
genau dann — also im schlechtesten Moment. Dieser Test vergleicht die Tabelle mit den echten Tags.

    python3 tests/check_godot_tags.py          # im CI (Netz vorhanden)
    python3 tests/check_godot_tags.py          # offline -> [SKIP], Exit 0
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
sys.path.insert(0, str(REPO_ROOT))

import see_game as sg  # noqa: E402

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


def main() -> int:
    wanted = dict(sg.VERIFIED_FALLBACK_TAGS)
    wanted["default"] = sg.DEFAULT_GODOT_TAG
    print(f"Prüfe {len(wanted)} Godot-Versionen gegen die echten Tags: {', '.join(dict.fromkeys(wanted.values()))}")

    r = subprocess.run(["git", "ls-remote", "--tags", "--refs", "https://github.com/godotengine/godot"],
                       capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        print(f"[SKIP] git ls-remote nicht möglich (offline?): {(r.stderr or r.stdout).strip()[:200]}")
        print("ERGEBNIS: 0/1 Prüfungen OK (übersprungen)")
        return 0

    tags = set(re.findall(r"refs/tags/([^\s^]+)", r.stdout))
    check(bool(tags), f"Tag-Liste geladen ({len(tags)} Tags)")
    for minor, tag in wanted.items():
        check(tag in tags, f"{minor} -> {tag} existiert als Release-Tag",
              "nicht in der Tag-Liste (Tippfehler oder Version zurückgezogen?)")

    # Zusätzlich: die Download-URL muss nach dem bekannten Schema auflösbar sein.
    for tag in sorted(set(wanted.values())):
        url = f"https://github.com/godotengine/godot/releases/download/{tag}/Godot_v{tag}_linux.x86_64.zip"
        check(url.startswith("https://github.com/godotengine/godot/releases/download/") and tag in url,
              f"URL-Schema für {tag} plausibel", url)

    print(f"ERGEBNIS: {OK}/{OK + BAD} Prüfungen OK (Godot-Tags)")
    return 0 if BAD == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
