#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lädt ein *einzelnes* offizielles Godot-Demo spärlich aus `godotengine/godot-demo-projects`.

Warum nicht einfach `git clone`? Das Demo-Repo ist mehrere hundert MB groß (alle Demos, alle
Plattformen). Für einen Live-Test brauchen wir aber nur ein Projekt (~2–20 MB). Dieses Skript
holt deshalb über die GitHub-Content-API genau die Dateien des gewünschten Demo-Ordners.

Die Demo-Assets bleiben **außerhalb dieses Repos** (Standardziel unter /var/tmp); ihre Lizenzen
stehen in der jeweiligen Demo (MIT für Code, CC-BY für Assets) und in THIRD_PARTY_NOTICES.md.

Beispiele:
    python3 tests/fetch_godot_demo.py --demo 2d/dodge_the_creeps
    python3 tests/fetch_godot_demo.py --demo gui/control_gallery --dest /var/tmp/ext_games/control_gallery
    python3 tests/fetch_godot_demo.py --demo 3d/squash_the_creeps --dry-run   # nur zeigen, was käme

Optionen:
    --repo OWNER/REPO   Quelle (Default: godotengine/godot-demo-projects)
    --ref REF           Branch/Tag/SHA (Default: master)
    --dest PFAD         Zielordner (Default: /var/tmp/godot_demos/<letzter Pfadteil>)
    --max-bytes N       Sicherheitslimit für den Gesamtdownload (Default: 80 MB)
    --dry-run           Nichts schreiben, nur die Dateiliste ausgeben
    --token-env NAME    Umgebungsvariable mit GitHub-Token (Default: GITHUB_TOKEN; optional)

Exit-Codes: 0 = ok, 1 = Fehler (Netz/API), 2 = Demo unbrauchbar (kein project.godot).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

API_ROOT = "https://api.github.com"
DEFAULT_REPO = "godotengine/godot-demo-projects"
DEFAULT_REF = "master"
DEFAULT_DEST_ROOT = Path("/var/tmp/godot_demos")
MAX_BYTES_DEFAULT = 80 * 1024 * 1024
SKIP_SUFFIXES = (".uid",)          # Godot-4-UID-Dateien: nicht nötig, spart Requests
SKIP_DIRS = (".git", ".github", ".godot")


class FetchError(RuntimeError):
    """Netz-/API-Fehler beim Holen des Demos."""


class GitHubAPI:
    """Minimaler GitHub-API-Client (stdlib). Token ist optional, hebt nur das Rate-Limit."""

    def __init__(self, token: Optional[str] = None, timeout_s: float = 60.0) -> None:
        self.token = token or ""
        self.timeout_s = timeout_s
        self.requests = 0

    def _headers(self, raw: bool = False) -> Dict[str, str]:
        h = {"User-Agent": "GameSight-DemoFetch/1.0"}
        h["Accept"] = "application/vnd.github.raw" if raw else "application/vnd.github+json"
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def get_json(self, url: str) -> object:
        self.requests += 1
        req = urllib.request.Request(url, headers=self._headers())
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            hint = " (Rate-Limit? Token über --token-env/GITHUB_TOKEN setzen)" if e.code in (403, 429) else ""
            raise FetchError(f"GitHub-API {e.code} für {url}{hint}") from e
        except urllib.error.URLError as e:
            raise FetchError(f"Netzwerkfehler für {url}: {e.reason}") from e

    def get_blob(self, repo: str, sha: str) -> bytes:
        """Holt einen Git-Blob (base64) — bleibt auf api.github.com, folgt keinen raw-Redirects."""
        import base64
        payload = self.get_json(f"{API_ROOT}/repos/{repo}/git/blobs/{sha}")
        if not isinstance(payload, dict) or "content" not in payload:
            raise FetchError(f"Blob {sha[:8]} konnte nicht gelesen werden")
        raw = str(payload.get("content", "")).replace("\n", "")
        return base64.b64decode(raw)

    def get_bytes(self, url: str) -> bytes:
        self.requests += 1
        req = urllib.request.Request(url, headers=self._headers(raw=True))
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise FetchError(f"GitHub-API {e.code} beim Laden von {url}") from e
        except urllib.error.URLError as e:
            raise FetchError(f"Netzwerkfehler beim Laden von {url}: {e.reason}") from e


def collect_plan(api: GitHubAPI, repo: str, demo_path: str, ref: str = DEFAULT_REF) -> List[Dict[str, object]]:
    """Listet rekursiv alle Dateien des Demo-Ordners (ohne .uid/.git u. ä.)."""
    plan: List[Dict[str, object]] = []

    def walk(path: str) -> None:
        url = f"{API_ROOT}/repos/{repo}/contents/{path}?ref={ref}"
        entries = api.get_json(url)
        if not isinstance(entries, list):
            raise FetchError(f"Unerwartete API-Antwort für {path}: {type(entries).__name__}")
        for e in entries:
            name = str(e.get("name", ""))
            kind = str(e.get("type", ""))
            if name in SKIP_DIRS or kind == "submodule":
                continue
            if kind == "dir":
                walk(str(e.get("path", f"{path}/{name}")))
            elif kind == "file":
                if any(name.endswith(sfx) for sfx in SKIP_SUFFIXES):
                    continue
                plan.append({
                    "path": str(e.get("path", f"{path}/{name}")),
                    "size": int(e.get("size") or 0),
                    "download_url": str(e.get("download_url") or ""),
                    "sha": str(e.get("sha") or ""),
                })

    walk(demo_path.strip("/"))
    plan.sort(key=lambda x: str(x["path"]))
    return plan


def rel_target(demo_path: str, file_path: str) -> str:
    """Pfad innerhalb des Zielordners (Demo-Präfix wird abgeschnitten, Unterordner bleiben)."""
    prefix = demo_path.strip("/")
    p = file_path.strip("/")
    if p.startswith(prefix + "/"):
        return p[len(prefix) + 1:]
    return p.split("/")[-1]


def fetch_demo(api: GitHubAPI, demo_path: str, dest: Path, repo: str = DEFAULT_REPO,
               ref: str = DEFAULT_REF, max_bytes: int = MAX_BYTES_DEFAULT,
               dry_run: bool = False) -> Dict[str, object]:
    """Holt das Demo nach `dest` und liefert einen kleinen Bericht."""
    plan = collect_plan(api, repo, demo_path, ref)
    total = sum(int(p["size"]) for p in plan)
    if not plan:
        raise FetchError(f"Keine Dateien unter '{demo_path}' in {repo}@{ref} gefunden.")
    if total > max_bytes:
        raise FetchError(f"Demo '{demo_path}' ist {total / 1e6:.1f} MB groß — über dem Limit "
                         f"von {max_bytes / 1e6:.1f} MB (--max-bytes erhöhen?).")

    report = {"demo": demo_path, "repo": repo, "ref": ref, "dest": str(dest),
              "files": len(plan), "bytes": total, "written": 0, "dry_run": dry_run}
    if dry_run:
        for p in plan:
            print(f"  {int(p['size']):>9} B  {rel_target(demo_path, str(p['path']))}")
        return report

    dest.mkdir(parents=True, exist_ok=True)
    written = 0
    for p in plan:
        target_rel = rel_target(demo_path, str(p["path"]))
        target = dest / target_rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if p.get("sha"):
            data = api.get_blob(repo, str(p["sha"]))
        else:  # Notnagel, falls die API keinen Blob-Hash liefert
            data = api.get_bytes(f"{API_ROOT}/repos/{repo}/contents/{p['path']}?ref={ref}")
        target.write_bytes(data)
        written += len(data)

    report["written"] = written
    (dest / "FETCH_INFO.txt").write_text(
        "Quelle: https://github.com/{repo}/tree/{ref}/{demo}\n"
        "Herkunft: offizielles Godot-Demo-Projekt (Code MIT, Assets teils CC-BY — siehe LICENSE/README.md im Demo).\n"
        "Nur für Live-Tests geladen; dieses Verzeichnis gehört NICHT ins Game-Sight-Repo.\n"
        "Dateien: {files}, Bytes: {written}\n".format(repo=repo, ref=ref, demo=demo_path,
                                                      files=report["files"], written=written),
        encoding="utf-8",
    )
    return report


def has_godot_project(dest: Path) -> bool:
    return (dest / "project.godot").is_file()


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Lädt ein offizielles Godot-Demo spärlich über die GitHub-API.")
    ap.add_argument("--demo", required=True, help="Pfad im Demo-Repo, z. B. 2d/dodge_the_creeps")
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--ref", default=DEFAULT_REF)
    ap.add_argument("--dest", default="", help=f"Zielordner (Default: {DEFAULT_DEST_ROOT}/<demo-name>)")
    ap.add_argument("--max-bytes", type=int, default=MAX_BYTES_DEFAULT)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--token-env", default="GITHUB_TOKEN")
    args = ap.parse_args(argv)

    demo = args.demo.strip("/")
    dest = Path(args.dest) if args.dest else (DEFAULT_DEST_ROOT / demo.split("/")[-1])
    token = os.environ.get(args.token_env or "GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    api = GitHubAPI(token)

    print(f"[DemoFetch] {args.repo}@{args.ref}: {demo} -> {dest}"
          + (" (dry-run)" if args.dry_run else "") + f" [Token: {'ja' if token else 'nein'}]")
    try:
        report = fetch_demo(api, demo, dest, args.repo, args.ref, args.max_bytes, args.dry_run)
    except FetchError as e:
        print(f"[DemoFetch] FEHLER: {e}", file=sys.stderr)
        return 1

    print(f"[DemoFetch] {report['files']} Dateien, {int(report['bytes']) / 1e6:.1f} MB, "
          f"{api.requests} API-Aufrufe")
    if args.dry_run:
        return 0
    if not has_godot_project(dest):
        print(f"[DemoFetch] WARNUNG: {dest}/project.godot fehlt — Demo ist so nicht startbar.", file=sys.stderr)
        return 2
    print(f"[DemoFetch] OK: {dest} (project.godot vorhanden)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
