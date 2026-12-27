#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Härtetests für den Web-Modus (laufen auf dem CI-Runner mit Playwright + Chromium).

Prüft Fehlererkennung und Robustheit an kleinen, absichtlich fehlerhaften Seiten:
JS-Ausnahme, HTTP-404, Canvas ohne DOM-Button, index.html im Unterordner, unsinnige Argumente.

    python3 tests/test_edge_web.py -v
"""

from __future__ import annotations

import hashlib
import json
import shutil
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

OUT_BASE = Path("/var/tmp/game_sight_edge_web_out")


def playwright_ready() -> bool:
    try:
        import playwright  # noqa: F401
        from playwright.sync_api import sync_playwright  # noqa: F401
    except Exception:
        return False
    try:
        sys.path.insert(0, str(SCRIPT.parent))
        import see_game as sg
        return bool(sg.find_chromium_binary(None))
    except Exception:
        return False


def sha_tree(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(root)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def run_cli(args: list[str], cwd: Path, timeout_s: int = 200) -> dict:
    out_dir = Path(args[args.index("--out") + 1])
    t0 = time.time()
    cp = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(cwd),
                        capture_output=True, text=True, timeout=timeout_s)
    md = out_dir / "BERICHT_FUER_AGENTEN.md"
    js = out_dir / "report.json"
    data = {}
    if js.is_file():
        try:
            data = json.loads(js.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    return {"rc": cp.returncode, "stdout": cp.stdout, "stderr": cp.stderr, "wall_s": time.time() - t0,
            "out_dir": out_dir, "md": md.read_text(encoding="utf-8") if md.is_file() else "", "json": data}


def mark(ok: bool, label: str, detail: str = "") -> bool:
    print(f"  [{'OK' if ok else 'FAIL'}] {label}" + (f" -> {detail[:400]}" if (detail and not ok) else ""), flush=True)
    return ok


PAGE_JS_ERROR = """<!doctype html><html><head><meta charset="utf-8"><title>Fehlerseite</title></head>
<body style="background:#123">
<h1 style="color:#fff">Spiel lädt ...</h1>
<script>setTimeout(() => { throw new Error("EdgeTestBoom: absichtliche JS-Ausnahme"); }, 200);</script>
<script>console.error("EdgeTestConsoleError");</script>
</body></html>
"""

PAGE_404 = """<!doctype html><html><head><meta charset="utf-8"><title>404-Test</title></head>
<body style="background:#210"><h1 style="color:#fff">Fehlende Datei</h1>
<img src="assets/gibt_es_nicht.png"><script src="fehlt.js"></script>
</body></html>
"""

PAGE_CANVAS_ONLY = """<!doctype html><html><head><meta charset="utf-8"><title>Nur Canvas</title>
<style>html,body{margin:0;background:#000}canvas{display:block}</style></head>
<body><canvas id="c" width="900" height="600"></canvas>
<script>
const c = document.getElementById('c').getContext('2d');
let t = 0;
// Kein DOM-Button, nur Klick in den Canvas -> Start
document.getElementById('c').addEventListener('pointerdown', () => { window.__started = true; });
function draw() {
  t += 1;
  c.fillStyle = window.__started ? '#053' : '#310';
  c.fillRect(0, 0, 900, 600);
  c.fillStyle = '#fc0';
  c.beginPath(); c.arc(450, 300, 40 + Math.sin(t / 10) * 20, 0, 6.3); c.fill();
  c.fillStyle = '#fff'; c.font = '28px sans-serif';
  c.fillText(window.__started ? 'SPIEL LAEUFT' : 'KLICK ZUM START', 260, 80);
  requestAnimationFrame(draw);
}
draw();
</script></body></html>
"""


@unittest.skipUnless(playwright_ready(), "Braucht Playwright + Chromium (CI-Runner)")
class TestEdgeWeb(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="gs_edge_web_", dir="/var/tmp"))
        OUT_BASE.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _site(self, name: str, html: str, subdir: str = "") -> Path:
        d = self.tmp / name / subdir if subdir else self.tmp / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(html, encoding="utf-8")
        return d

    def test_plain_js_exception_is_reported(self):
        site = self._site("jserr", PAGE_JS_ERROR)
        r = run_cli(["--project", str(site), "--out", str(OUT_BASE / "jserr")], self.tmp)
        probs = json.dumps(r["json"].get("problems", []), ensure_ascii=False)
        ok = r["rc"] == 0 and "EdgeTestBoom" in probs and r["json"].get("screenshots_count", 0) >= 2
        self.assertTrue(mark(ok, "JS-Ausnahme (pageerror) landet als Problem im Bericht", probs[:200]))

    def test_missing_assets_are_reported(self):
        site = self._site("err404", PAGE_404)
        r = run_cli(["--project", str(site), "--out", str(OUT_BASE / "err404")], self.tmp)
        probs = json.dumps(r["json"].get("problems", []), ensure_ascii=False).lower()
        ok = r["rc"] == 0 and ("404" in probs) and ("gibt_es_nicht" in probs or "fehlt.js" in probs)
        self.assertTrue(mark(ok, "Fehlende Dateien (HTTP 404) werden erkannt", probs[:250]))

    def test_canvas_without_dom_button(self):
        site = self._site("canvas", PAGE_CANVAS_ONLY)
        r = run_cli(["--project", str(site), "--out", str(OUT_BASE / "canvas")], self.tmp)
        j = r["json"]
        recs = [x for x in j.get("records", []) if x.get("has_image")]
        ok = r["rc"] == 0 and len(recs) >= 3 and (j.get("screenshots_count", 0) >= 3)
        self.assertTrue(mark(ok, "Canvas ohne DOM-Button: Screenshots + Klick in den Bildbereich",
                             f"rc={r['rc']}, shots={j.get('screenshots_count')}"))

    def test_index_html_in_subfolder(self):
        site = self._site("sub", PAGE_404, subdir="web")
        r = run_cli(["--project", str(site.parent), "--engine", "web", "--out", str(OUT_BASE / "sub")], self.tmp)
        j = r["json"]
        ok = r["rc"] == 0 and j.get("screenshots_count", 0) >= 2
        self.assertTrue(mark(ok, "index.html in Unterordner wird gefunden", f"rc={r['rc']}, shots={j.get('screenshots_count')}"))

    def test_silly_arguments(self):
        site = self._site("weird", PAGE_CANVAS_ONLY)
        r = run_cli(["--project", str(site), "--out", str(OUT_BASE / "weird"), "--engine", "web",
                     "--web-size", "abc", "--web-nav-timeout", "5", "--web-first-wait-ms", "100",
                     "--web-second-wait-ms", "100", "--web-after-input-ms", "100"], self.tmp)
        self.assertTrue(mark(r["rc"] in (0, 3) and r["md"] != "", "Unsinnige Web-Parameter beenden sich definiert",
                             f"rc={r['rc']}"))

    def test_original_untouched(self):
        site = self._site("untouched", PAGE_CANVAS_ONLY)
        before = sha_tree(site)
        r = run_cli(["--project", str(site), "--out", str(OUT_BASE / "untouched")], self.tmp)
        self.assertTrue(mark(r["rc"] == 0 and sha_tree(site) == before,
                             "Web-Projekt bleibt unverändert (keine Build-/Node-Reste im Original)", f"rc={r['rc']}"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
