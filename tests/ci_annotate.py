#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Hilfsskript für GitHub Actions: macht Testergebnisse über die GitHub-API lesbar.

Roh-Logs/Artifacts von GitHub Actions liegen auf Azure-Blob-Storage — eine Agenten-Sandbox
mit Netzwerk-Allowlist (nur github.com/api.github.com) kommt dort nicht heran. Check-Run-
Annotationen sind dagegen über api.github.com lesbar:

    gh api /repos/OWNER/REPO/check-runs/<job-id>/annotations

Aus dem Log werden kompakt veröffentlicht: Ergebniszeilen, alle [FAIL]-Zeilen, alle
[SKIP]-Zeilen sowie (als zweite Annotation) der Log-Schluss als Kontext.

    CI_LOG=/tmp/ci-godot.log python tests/ci_annotate.py
"""

from __future__ import annotations

import os
import pathlib

# GitHub akzeptiert Annotationen bis 64 KB; wir bleiben deutlich darunter, wollen aber
# vollständige Tracebacks sehen (die ersten Windows-Läufe wurden abgeschnitten).
MAX_ANNOTATION = 20000


def _emit(level: str, title: str, text: str) -> None:
    escaped = text[:MAX_ANNOTATION].replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    print(f"::{level} title={title}::{escaped}")


def main() -> int:
    log_path = pathlib.Path(os.environ.get("CI_LOG", "/tmp/ci.log"))
    text = log_path.read_text(errors="replace") if log_path.is_file() else ""
    lines = text.splitlines()

    results = [ln.strip() for ln in lines if ln.startswith("ERGEBNIS:")]
    fails = [ln.strip() for ln in lines if "[FAIL]" in ln or ln.strip().startswith(("FAIL:", "ERROR:"))]
    skips = [ln.strip() for ln in lines if ln.strip().startswith("[SKIP]")]
    groups = [ln.strip() for ln in lines if ln.strip().startswith("===")]
    unittest_stats = [ln.strip() for ln in lines if ln.strip().startswith(("Ran ", "OK (", "OK", "FAILED (", "FAILED"))]
    ok_count = sum(1 for ln in lines if "[OK]" in ln)

    if not text:
        _emit("error", "Testsuite-Ergebnis", f"KEIN LOG unter {log_path} — Testschritt lief nicht oder brach vorher ab.")
        return 0

    summary = results[-1] if results else "kein 'ERGEBNIS:' im Log (reine unittest-Suite, z. B. Plattform-Matrix)"
    compact = [summary, f"[OK]-Zeilen: {ok_count} · [FAIL]-Zeilen: {len(fails)} · Log: {len(lines)} Zeilen", ""]
    compact += ["--- GRUPPEN ---"] + groups
    compact += ["", "--- FEHLER ---"] + (fails or ["keine"])
    compact += ["", "--- ÜBERSPRUNGEN ---"] + (skips or ["keine"])
    if unittest_stats:
        compact += ["", "--- UNITTEST ---"] + unittest_stats
    coverage = [ln.strip() for ln in lines if ln.strip().startswith("TOTAL")]
    if coverage:
        compact += ["", "--- COVERAGE (see_game.py) ---"] + coverage
    _emit("error" if fails else "notice", "Testsuite-Ergebnis", "\n".join(compact))

    tail = "\n".join(lines[-45:])
    _emit("notice", "Testsuite-Log-Ende", tail)

    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as f:
            f.write("### " + summary + "\n\n```\n" + "\n".join(compact) + "\n```\n")
            f.write("\n<details><summary>Log-Ende</summary>\n\n```\n" + tail + "\n```\n</details>\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
