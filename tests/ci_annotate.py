#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Hilfsskript für GitHub Actions: macht die Testausgabe über die GitHub-API lesbar.

Hintergrund: Die Sandbox eines KI-Agenten darf oft nur api.github.com/github.com erreichen —
Roh-Logs und Artifacts liegen aber auf Azure-Blob-Storage und sind dann unlesbar.
Deshalb wird die komplette Suite-Ausgabe als Check-Run-Annotation veröffentlicht
(`gh api /repos/OWNER/REPO/check-runs/<job-id>/annotations`) und zusätzlich in die
Step-Summary geschrieben.

Nutzung in CI:
    CI_LOG=/tmp/ci-godot.log python tests/ci_annotate.py
"""

from __future__ import annotations

import os
import pathlib

MAX_CHARS = 55_000


def main() -> int:
    log_path = pathlib.Path(os.environ.get("CI_LOG", "/tmp/ci.log"))
    text = log_path.read_text(errors="replace") if log_path.is_file() else ""
    if not text:
        text = f"(kein Log unter {log_path} gefunden)"

    results = [ln.strip() for ln in text.splitlines() if ln.startswith("ERGEBNIS:")]
    fails = [ln.strip() for ln in text.splitlines() if "[FAIL]" in ln]
    skips = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("[SKIP]")]
    ok_count = sum(1 for ln in text.splitlines() if "[OK]" in ln)

    head = text
    if len(head) > MAX_CHARS:
        keep = MAX_CHARS // 2
        head = head[:keep] + "\n… (Mitte gekürzt) …\n" + text[-keep:]

    level = "error" if (fails or not results) else "notice"
    summary = results[-1] if results else "KEIN 'ERGEBNIS:' gefunden — Suite abgebrochen?"
    msg = f"{summary} | [OK]-Zeilen: {ok_count} | [FAIL]-Zeilen: {len(fails)}\n\n--- VOLLSTÄNDIGE AUSGABE ---\n{head}"
    escaped = msg.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    # GitHub begrenzt Annotationen auf 65535 Zeichen.
    print(f"::{level} title=Testsuite-Ergebnis::{escaped[:65000]}")

    step_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as f:
            f.write(f"### {summary}\n\n")
            if fails:
                f.write("**Fehlgeschlagene Prüfungen:**\n\n```\n" + "\n".join(fails[:60]) + "\n```\n")
            if skips:
                f.write("**Übersprungen:**\n\n```\n" + "\n".join(skips[:30]) + "\n```\n")
            f.write("\n<details><summary>Vollständige Ausgabe</summary>\n\n```\n" + head[-20000:] + "\n```\n</details>\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
