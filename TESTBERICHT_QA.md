# QA-Bericht — Game Sight (`see_game.py`) „auf Herz und Nieren"

**Stand:** v1.4.49 · **Geprüfte Anwendung:** `see_game.py` (Game Sight) + Testsuite `tests/run_tests.py` + `pyproject.toml`
**Status nach der Finalisierung:** alle 13 Fehler (F1–F14) und alle 9 Rest-Risiken (N1–N9) **behoben** (v1.4.0),
zusätzlich **v1.4.1**: atomare Berichts-Dateien, Plattform-Hinweise (Windows/macOS), echtes `repo_templates/`+
`examples/`, aufgeräumte Ablage, 97 Kern-Tests — Änderungsliste in `CHANGELOG.md`
**Getestet auf:** Arena-Sandbox (Dateisystem/CLI/Netz) **und** echter GitHub-Actions-Runner (Xvfb + Mesa llvmpipe + Godot 4.7.2 + Chromium/SwiftShader + .NET 8)

---

## 1. Kurzfazit

Die Anwendung **funktioniert im Kern sehr gut** — sobald sie lauffähig ist. Der Godot- und Web-Modus liefern echte Pixel, erkennen Start-Buttons per Maus/Touch/Leertaste, retten Bilder aus hängenden Spielen und berichten Fehler ehrlich.

**Aber:** Das Repo war in dem Zustand, in dem es hier lag, **nicht testbar und in einem zentralen Bedienfall defekt**:

| Kennzahl | Vorher | Nachher |
|---|---|---|
| Testsuite startbar? | ❌ Absturz (`IndexError`), 0 echte E2E-Läufe | ✅ läuft |
| Test-Fixtures vorhanden? | ❌ komplett fehlend | ✅ rekonstruiert (8 Fixtures) |
| Grüne Prüfungen in CI | – | ✅ **1149 Prüfungen bei jedem Push + 523 im macOS-Leg (auf Abruf und wöchentlich, bestätigt)** (v1.4.49) — Lint 539 (509 Kern-Tests, Coverage **61 %** mit Schwelle 55 % – nicht mitgezählt, Suite 14/14 gemessen, Disk-voll 16), Godot 52 (5 offizielle Demos + Härtetests), Godot-Kompatibilität 23 (echter Lauf mit 4.3-stable, **3 parallele Läufe** mit 10 Prüfungen, 12 Tag-Prüfungen), Web 20 (echter HTML5-Export), C# 6, **Windows-Portabilität 509/509 (28 POSIX-Skips)**, **macOS 509/509 (2 Skips) + Suite 14/14** |
| Echte Defekte gefunden | – | **17 — alle behoben** (+3 Härtungen) |
| Rest-Risiken aus Abschnitt 4 | 9 dokumentiert | **9 — alle in v1.4.0 geschlossen** (mit Regressionstests) |
| Kern-Tests (`tests/test_core.py`) | 0 (fehlten) | **509** (v1.4.49) |

---

## 2. Wie getestet wurde

### 2.1 Sandbox (lokal)
Nur hier möglich: CLI-Vertrag, Fehlerpfade, Dateisystem-Verhalten, Zip-Sicherheit, Parser, Report-Aufbau, Bild-Bausteine.
Nicht möglich: echte Godot-/Browser-Renderings (Sandbox hat **kein** Xvfb, **kein** Mesa, **kein** Chromium; `apt` und die Godot-Release-CDN sind durch die Netzwerk-Allowlist blockiert).

### 2.2 GitHub-Actions-Runner (der entscheidende Teil)
`.github/workflows/ci.yml` (neu) startet vier parallele Jobs auf `ubuntu-latest`:

| Job | Umgebung | Inhalt |
|---|---|---|
| `lint-and-core` | Python 3.11 | `compileall`, `ruff --select E9,F`, 40 `unittest`-Kern-Tests, Suite-Gruppen 1+1b |
| `godot-e2e` | + Xvfb, Mesa llvmpipe, Godot 4.7.2, Pillow | Suite-Gruppen 2,3,4,6,7,9 **+ 13 Härtetests** |
| `godot-compat` | + Xvfb, Mesa llvmpipe, Pillow | **älteste unterstützte Godot-Version (4.3-stable)** auf offizieller Demo + Tag-Tabelle gegen die echten Godot-Release-Tags |
| `web-e2e` | + Playwright/Chromium (SwiftShader) | Suite-Gruppen 5,11 (inkl. echtem GitHub-Repo 2048) **+ 6 Härtetests** |
| `csharp-e2e` | + Mono-Godot, .NET 8 | Suite-Gruppe 8 (C#) |

**Trick, damit ein Agent die Ergebnisse lesen kann:** GitHub-CI-Rohlogs und Artifacts liegen auf Azure-Blob-Storage — aus der Agenten-Sandbox nicht erreichbar. `tests/ci_annotate.py` veröffentlicht die Ergebnisse deshalb als **Check-Run-Annotation**, die über `api.github.com` lesbar ist:
`gh api /repos/OWNER/REPO/check-runs/<job-id>/annotations`.

Aktuellen Stand live abfragen (statt eine Run-Nummer einzufrieren, die morgen veraltet ist):
`gh run list --branch main --limit 3` · die konkreten Läufe dieses Releases stehen in **Abschnitt 8**.

### 2.3 Ergebniszahlen des QA-Laufs (Commit `2ebd820`, alles grün)

> Nach der Finalisierung auf v1.4.0 (`68f5c0d`) sind es **143 Prüfungen** — Aufschlüsselung in Abschnitt 8.

| Block | Prüfungen |
|---|---|
| Suite Gruppe 1+1b (Unit, CLI, dry-run) | 11/11 (+1 dokumentierter Skip) |
| Suite Gruppe 2–4, 6, 7, 9 (Godot E2E) | 29/29 |
| Suite Gruppe 5+11 (Web E2E) | 8/8 |
| Suite Gruppe 8 (C#/.NET) | 6/6 |
| Kern-`unittest` (`tests/test_core.py`) | 40/40 |
| Härtetests Godot (`tests/test_edge_godot.py`) | 13/13 |
| Härtetests Web (`tests/test_edge_web.py`) | 6/6 |
| **Summe** | **113 Prüfungen grün** |

**Ab v1.4.3 laufen auch die vorher offenen Zusatz-Gruppen in der CI:** Gruppe 10 (echter Godot-HTML5-Export im Browser, Templates per `tests/fetch_export_templates.py` gecacht) und Gruppe 12 (drei offizielle Godot-Demos, spärlich geladen) — Zahlen in Abschnitt 8.

---

## 3. Befunde — Fehler (alle mit Reproduktion)

### 🔴 F1 — Repo war nicht lauffähig: Testsuite und Fixtures fehlten (behoben)
- `run_tests.py` lag im Repo-Root statt in `tests/`, erwartete aber `tests/../see_game.py` → **alle** CLI-Aufrufe scheiterten mit `can't open file '/home/user/see_game.py'`.
- `tests/fixtures/` existierte **nicht**; die Fixture-Dateien lagen verstreut im Root (z. B. `project.godot` vom WebExportProbe, `menu.gd` vom Touch-Fixture) — mit kollidierenden Dateinamen.
- Folge: von 11 Gruppen liefen effektiv 0 E2E-Gruppen, die Suite brach zusätzlich mit `IndexError` ab (Gruppe 5), Exit-Code 1.
- **Reproduktion (vorher):** `python3 run_tests.py --skip-external` → Traceback.
- **Fix:** Layout auf `tests/` + rekonstruierte Fixtures umgestellt; `SCRIPT`/`FIXTURES` werden jetzt relativ und mit Fallback aufgelöst.

### 🔴 F2 — Auto-Erkennung fand das Spiel nicht, wenn es neben `see_game.py` liegt (behoben)
Der Ordner des Skripts wurde pauschal von der Suche ausgeschlossen. Genau so liegt dieses Repo (Tool + Spiel im Root) → `python3 see_game.py` meldete „Kein Spiel im Workspace gefunden", obwohl `project.godot` direkt daneben lag.
- **Fix:** Ordner wird nur noch ausgeschlossen, wenn er selbst **kein** Projekt ist. Regressionstest: `TestCliContract.test_autodiscovery_finds_game_next_to_script`.

### 🔴 F3 — Nur-Lese-Projekte brachen den Lauf (auf dem Runner entdeckt, behoben)
`shutil.copytree`/`copy2` übernehmen Dateirechte. Bei `chmod 444` / Verzeichnissen `555` (read-only Checkout, Docker-Mounts, gehärtete CI) war auch die **Arbeitskopie** schreibgeschützt → Godot-Import und Probe-Autoload scheiterten, **rc=2, 0 Screenshots**.
- **Fix:** Die Kopie wird nach dem Kopieren für den Nutzer beschreibbar gemacht (Original bleibt unangetastet). Regressionstest in `test_core.py` + Härtetest.

### 🟠 F4 — `--godot-bin` mit falschem Pfad wurde stillschweigend ignoriert (behoben)
Statt eines Fehlers nutzte das Tool eine andere Binary aus PATH/Cache/Download. Ein Nutzer glaubt dann, seine Binary sei verwendet worden — bei C#-/Mono-Fällen fatal (falsche Warnungen, keine C#-Ausführung).
- **Fix:** klarer Abbruch mit Erklärung; `--dry-run` meldet es ebenfalls als Problem.

### 🟠 F5 — Web-Modus ohne Browser: „0 Screenshots, 0 Probleme, rc=0" (behoben)
Fehlte Playwright **und** Chromium, lief der Lauf „erfolgreich" durch: `problems: []`, Bericht Abschnitt 4 sagte wörtlich „Keine … Fehler gefunden!". Ein Agent hätte dem Menschen berichtet, das Spiel sei in Ordnung, obwohl **nichts** gerendert wurde — der gefährlichste Befund für den eigentlichen Einsatzzweck.
- **Fix:** eigener Problemlisteneintrag („Game Sight konnte nicht aufnehmen (Umgebung/Werkzeug)") **und** neuer Exit-Code **3** bei 0 Screenshots.

### 🟠 F6 — `--dry-run` versprach Startbarkeit ohne jede Renderer-Prüfung (behoben)
In der Sandbox ohne Xvfb/Browser meldete `--dry-run`: „Projektstart ist möglich" — jeder echte Lauf scheiterte danach.
- **Fix:** Preflight prüft jetzt `xvfb-run`/`DISPLAY` (Godot) bzw. Playwright/Chromium (Web) und die angegebene `--godot-bin`; bei Problemen Exit-Code 1. Godot-Download wird als Hinweis (kein Fehler) ausgegeben.

### 🟠 F7 — Temp-Leak: `--dry-run` / `--list-projects` ließen Projektkopien liegen (behoben)
Beide Zweige kehrten aus `main()` zurück, **bevor** das Aufräum-`finally` griff. In einer Sitzung sammelten sich 31 `run_*`-Ordner mit vollständigen Projektkopien in `/var/tmp` an. Bei großen Repos bzw. wiederholten Aufrufen ein reales Disk-Fill-Risiko.
- **Fix:** zentrale `cleanup_run_dir()` (respektiert `--keep-work`) + Regressionstests.

### 🟠 F8 — `--list-projects` gab Pfade aus, die Sekunden später gelöscht waren (behoben)
Ausgegeben wurden Pfade **innerhalb der isolierten Kopie** (`/var/tmp/game_sight_work/run_…/isolated_copy/…`) — als `--project`-Argument unbrauchbar.
- **Fix:** `original_path_hint()` übersetzt zurück auf Originalpfad, ZIP- oder Repo-Referenz; Kopie-Pfad nur als Zusatzinfo.

### 🟡 F9 — Auflösungs-Automatik konnte auf 1280×8 schrumpfen (behoben)
`compute_project_resolution({"vp_width":10000,"vp_height":10})` → `(1280, 8)`. Solche Screenshots sind unbrauchbar (und Godot lehnt Mini-Viewports gern ab).
- **Fix:** Mindestgröße 64 px nach der Skalierung.

### 🟡 F10 — Testsuite meldete „OK", wenn ein Fixture gar nicht existierte (behoben)
`assert_fixture_clean()` verglich Hashes zweier leerer Verzeichnisse und meldete „Original unverändert" — auch für nicht vorhandene Fixtures. Genau so blieb F1 unbemerkt.
- **Fix:** fehlender Fixture-Ordner ist jetzt ein FAIL.

### 🟡 F11 — Testsuite stürzte bei 0 Records ab (behoben)
`recs[-1]` in Gruppe 5 → `IndexError`, die ganze Suite brach ab (deshalb wurden die späteren Gruppen nie geprüft).
- **Fix:** Guard, Suite läuft weiter.

### 🟡 F12 — Testsuite war nicht portabel (behoben)
Hartkodierte Pfade `Path("/home/user/game-sight/see_game.py")` und `/home/user/GAME_SIGHT_CHAT.md` in Gruppe 1b → auf jedem anderen Rechner FAIL. Die Chat-Übergabedatei gehört nicht ins Repo.
- **Fix:** relative Suche + sauberes `[SKIP]` statt FAIL, wenn die Datei fehlt (eigene Skip-Zählung).

### 🟡 F13 — Repo-Hygiene (behoben)
Eingecheckter Bytecode `run_tests.cpython-313.pyc` (Python 3.13, Repo läuft auf 3.11) und **keine** `.gitignore` → `__pycache__` landete beim ersten Commit mit im Diff.
- **Fix:** `.pyc` entfernt, `.gitignore` (`__pycache__/`, `*.pyc`, `game_sight_out/`) ergänzt.

### 🟢 F14 — Härtungen aus dem Code-Review (behoben)
- **ANSI-Farbcodes** im Godot-Log verhinderten die Klassifikation als `script_error` (wurde `engine_error` inkl. Steuerzeichen im Bericht) → Codes werden vor dem Parsen entfernt.
- **ZIP ohne Grenzen** (Zip-Bomb / Disk-Fill): jetzt Limits 200.000 Einträge / 8 GB entpackt mit klarer Meldung.
- **Strg-C** ließ Godot/Xvfb als Waisen zurück (nur der Timeout-Pfad killte die Prozessgruppe) → SIGINT-Handler beendet alle Kindprozessgruppen, Exit-Code 130, Notfallbericht. **Auf dem Runner verifiziert.**

---

## 4. Rest-Risiken — **alle in v1.4.0 geschlossen**

Die ursprünglich bewusst offen gelassenen Punkte wurden im zweiten Schritt systematisch behoben — jeweils mit Regressionstest in `tests/test_core.py` (Kern-Suite am Ende **97 Tests**) bzw. in `tests/run_tests.py` (Gruppe 1b).

| # | Befund (ursprünglich) | Maßnahme in v1.4.0 | Regressionstest |
|---|---|---|---|
| N1 | Godot-Binary wurde ohne Prüfsumme von GitHub geladen und ausgeführt | `fetch_release_sums()` lädt die offizielle `SHA512-SUMS.txt` der jeweiligen Release, `verify_download_checksum()` prüft den Download; bei Abweichung wird die Datei **gelöscht** und der Lauf bricht mit klarer Meldung ab. Status landet im Bericht („(SHA-512 verifiziert)“, sonst `unverified:<grund>`) und in `bin_dir/.verified_sha512.json`. | `TestChecksumVerification` (5 Tests: passt, Groß-/Kleinschreibung, Fehlmatch löscht Datei, fehlender Eintrag = unverified, Parser der SUMS-Datei) |
| N2 | Token für private Repos im `git`-Argument sichtbar (`ps`) | Token geht ausschließlich über `GIT_CONFIG_COUNT`/`GIT_CONFIG_KEY_0`/`GIT_CONFIG_VALUE_0` an genau diesen git-Prozess; `redact` bleibt aktiv, `--no-token` unverändert | `TestGitTokenNotInArgv` (Token nicht in argv, aber in env; `--no-token` setzt keine Header) |
| N3 | Zip-Traversal-Schutz ignorierte Backslash-Pfade | `safe_extract_zip()` weist jeden Eintrag mit `\` ab, **bevor** Pfade aufgelöst werden | `TestZipSafety.test_rejects_backslash_path` |
| N4 | Mehrzeilige `config/features=PackedStringArray(...)` wurden nicht geparst | Zeilen-Zusammenführung mit Klammer-Bilanz vor dem Parsen | `TestProjectGodotParsing.test_multiline_features_array` |
| N5 | Notfallbericht bettete Fehlertext unescaped in Markdown | `md_inline_safe()` entschärft Backticks/Zeilenumbrüche und begrenzt die Länge | `TestMarkdownSafety` (2 Tests) |
| N6 | Symlink-Schleife → riesiger `copytree`-Fehlertext | `find_symlink_loops()` prüft vorab (max. 3 Beispiele) und bricht mit lesbarer Meldung ab; normale Symlinks werden weiter kopiert | `TestSymlinkLoops` (3 Tests) |
| N7 | Unsinnige `--frames`/`--click-frame`/`--web-size`/Timeouts wurden still ignoriert | `sanitize_args()` korrigiert und meldet **jedes** Problem als `Parameter-Hinweis: …` (bei `--json-summary` auf stderr, damit stdout valides JSON bleibt) | `TestArgSanitization` (8 Tests) + Suite-Prüfung in Gruppe 1b |
| N8 | Auto-Suche durchlief immer auch `/home/user` | neuer Schalter `--no-home-search` (dokumentiert in `--help` und README) | `TestArgSanitization`/Gruppe 1b (`--help` + Lauf) |
| N9 | `--dry-run` legte für große Repos die komplette Projektkopie an | `prepare_source(..., copy_source=False)` arbeitet im Dry-Run direkt auf dem Original (`"copy_skipped": true` im JSON); `--repo`/`--zip` werden weiterhin aufgelöst | `TestDryRunPreparation` (2 Tests) |

**Zusätzlich in v1.4.0 (aus dem Code-Review, ohne eigenes N-Ticket):**

- **Rest-Ordner**: `prune_stale_run_dirs()` entfernt leere `run_*`-Ordner (älter als 24 h) hart abgebrochener Läufe beim Start — fremde/laufende Ordner bleiben unberührt (`TestStaleRunDirs`).
- **`--check`** prüft jetzt zusätzlich einen **echten Schreibtest** im Arbeitsverzeichnis, warnt unter 3 GB freiem Platz und listet gecachte Godot-Binaries inkl. Verifikationsstatus.
- **Prüfsummen-Vergleich case-insensitiv** (beim Testschreiben aufgefallen: Großbuchstaben in einer Handkopie der SUMS-Datei hätten einen Fehlalarm ausgelöst).
- **Testsuite meldet Umgebungs-Lücken als `[SKIP]`**: fehlt Xvfb/Browser/Netz, werden die betroffenen Gruppen mit Begründung übersprungen (Exit-Code bleibt 0), statt einen lokalen Fehlschlag vorzutäuschen. Auf dem CI-Runner laufen sie weiterhin vollständig.

### Nachträge in v1.4.1 (aus dem Betriebs-Review)

| Befund | Maßnahme | Test |
|---|---|---|
| Bericht/`report.json`/`galerie.html` wurden direkt geschrieben → bei Abbruch oder parallelem Lauf konnten halbe Dateien sichtbar sein | `atomic_write_text()` (temporäre Datei + `os.replace`) für alle drei Ausgaben und die Notfallberichte | `TestAtomicWrites`, `TestReportGeneration` |
| Projektname mit `\n`/Tabs zerlegte die Markdown-Überschrift | `md_plain()` für die Überschrift | `TestReportGeneration.test_tricky_project_name_is_escaped` |
| Windows/macOS: `os.killpg` fehlt bzw. kein Xvfb → undefiniertes Verhalten | plattformabhängiges Beenden (`taskkill /T`) + `Plattform-Hinweis` beim Start und in `--check` | `TestPlatformSupport`, `TestProcessGroupKill` |
| README verwies auf `repo_templates/` und `examples/`, die es nicht gab | beide Ordner existieren jetzt mit echten Inhalten (+ `repo_templates/README.txt`) | manuell/`git ls-files` |
| Berichts-Erzeugung (Markdown/JSON/Galerie) war **gar nicht** unit-getestet | 8 Tests prüfen Pflichtfelder, Abschnitte, Selbstständigkeit der Galerie und Escaping ohne Engine | `TestReportGeneration` |

### Restrisiko, das bewusst bleibt

Die `SHA512-SUMS.txt` selbst wird über HTTPS aus derselben Release geladen — sie schützt gegen beschädigte/untergeschobene Einzeldateien und Übertragungsfehler, ist aber **kein kryptografischer Anker** gegen eine vollständig kompromittierte GitHub-Release. Ein hartkodierter Hash pro Version würde das verschärfen, müsste aber bei jeder neuen Godot-Version gepflegt werden.

---

## 5. Doku-Abgleich (README ↔ Realität)

| Aussage im README | Befund |
|---|---|
| „`tests/run_tests.py` findet alles relativ zu `__file__`" | ❌ war falsch (Root-Layout, absolute Pfade, Fixtures fehlten) → jetzt umgesetzt |
| `see_game.py` „rund 179 KB" | ❌ real 191 KB → korrigiert (v1.4.1: 216 KB / 4.446 Zeilen) |
| verweist auf `tests/fixtures/LICENSE.txt` | ❌ fehlte → ergänzt |
| `GAME_SIGHT_CHAT.md` / `repo_templates/` / `examples/` | ❌ waren im Repo nicht vorhanden → **v1.4.1**: `repo_templates/` (AGENTS-, Prompt-, gitignore-Vorlagen + `README.txt`) und `examples/` (3 Beispiel-Kontaktblätter + Offline-Galerie) existieren jetzt; `GAME_SIGHT_CHAT.md` bleibt bewusst außerhalb des Repos (Chat-Upload-Datei) und ist im README so gekennzeichnet |
| `test_results.txt` (damals 56/56) | war ein veralteter Log von v1.3.0 mit Pfaden außerhalb des Repos → als `tests/test_results_historie_v1.3.0.txt` archiviert; `tests/test_results.txt` ist jetzt ein **frisches** Protokoll (mit ehrlichen `[SKIP]`-Gründen, Lauf oben) |
| Beispielbilder „live von Game Sight erzeugt" | ✅ **geprüft**: `examples/01_…jpg` ist ein echtes Kontaktblatt mit 6 numerierten Kacheln (Menü → Klick → Level 1 → Shop) |
| Exit-Codes | ❌ undokumentiert → neuer Abschnitt inkl. neuem Code 3 |
| `LICENSE.txt` im Root | ❌ war eine Fixture-Lizenz-Notiz am falschen Ort → als `tests/fixtures/HERKUNFT.txt` beim Fixture-Ordner, Root-Duplikat entfernt |

---

## 6. Was die Anwendung nachweislich **richtig** macht

- **Echte Pixel ohne GPU**: Godot 4.7.2 über Xvfb + Mesa llvmpipe, Web über Chromium/SwiftShader — Kontaktblätter > 8 KB, Bildvergleich bestätigt Veränderung nach Klick (4,36 % Pixeldifferenz im Web-Fixture).
- **Start-Interaktion**: normaler `Button` (Maus), `TouchScreenButton` (echtes `InputEventScreenTouch`), reines Tastatur-Menü (Leertaste) — alle drei führen nachweislich von `main_menu.tscn` nach `level_one.tscn`.
- **Kaputte Spiele**: `SCRIPT ERROR` inkl. `res://…gd:42`, `Parse Error`, fehlende Textur (`res://art/…png`) und 3D-Szene **ohne Kamera** (transparent ergänzte Übersichtskamera) landen korrekt im Bericht.
- **Hängendes Spiel**: Timeout nach ~10 s, 2 frühe Screenshots gerettet, Kontaktblatt gebaut, **keine** Godot/Xvfb-Waisen.
- **C#/.NET ohne `.csproj`**: Ersatz-`.csproj` nur auf der Kopie, `dotnet build` rc=0, Mono-Godot lädt die Assembly, Button-Klick startet die C#-Mission.
- **Original bleibt unangetastet**: SHA-256-Vergleich vor/nach in *allen* Fixture-Gruppen (inkl. Nur-Lese-, Web-, C#- und Repo-Fällen), kein `.godot` im Original.
- **Zip-Slip-Schutz**: `../../…` und absolute Pfade werden abgewiesen (4 Varianten getestet).
- **`--zip`** lokal, als `file://`, als Base64-Text und als `https://`-Download (echtes 2048-Repo) funktionieren.
- **Robustheit**: Umlaute/Leerzeichen/„–" im Pfad, `--out` innerhalb des Projekts, zweiter Lauf in denselben Ordner, unsinnige Parameter (`--frames abc`, `0x0`, `--main-timeout -5`) → definiertes Verhalten, kein Absturz.

---

## 7. Ehrliche Grenzen dieser Prüfung

Nicht getestet (und daher nicht bewertet):

1. **Private Repos mit Token** — kein Nutzer-Token vorhanden; nur öffentliche Klone (Datei-Repo + 2048 auf GitHub) verifiziert.
2. **Echtes Godot-3-Spiel** — nur der Warnpfad mit einem künstlichen `config_version=3`-Projekt.
3. **`forward_plus`/Vulkan** und **4K** — nur Rechenlogik (Auflösungsformel) geprüft, nicht gerendert.
4. **Godot-Web-Export (Gruppe 10)** — seit v1.4.3 in der CI mit echten offiziellen Export-Templates live gebaut und im Browser gespielt; lokal hier nicht möglich (1,3-GB-Download gesperrt).
5. **Offizielle Godot-Demos (Gruppe 12)** — seit v1.4.2 in der CI für drei Demos live gerendert (2D/UI/3D, spärlich geladen); die übrigen Demos des Sammelrepos bleiben ungeprüft.
6. **Windows/macOS** — die engine-freie Kern-Suite läuft auch dort (Windows 509/509 mit 28 POSIX-Skips, macOS 509/509 mit 2 Skips; wöchentlich und auf Abruf). Der echte `taskkill /T`-Timeout-Pfad ist im Windows-Job geprüft (v1.4.6), seit v1.4.25 auch die gemeinsame macOS-Composite-Action. **Nicht** abgedeckt bleiben: Godot-/Web-Rendering ohne Xvfb und der C#-Build auf Windows. Alle Rendering-Aussagen gelten weiterhin nur für Linux.
7. **Sehr große Spiele/Performance** — gemessene Laufzeiten hier: 6 Godot-Gruppen ~50 s auf dem Runner; keine Aussage über 3D-Kracher aus dem README („0,5 s pro Frame").
8. **Concurrent-Nutzung** (zwei Instanzen gleichzeitig) und **Speicherverbrauch über lange Läufe**.
   **Volle Festplatte** ist seit v1.4.6 geprüft (`tests/test_disk_full.py`, 11 Prüfungen auf einem 24-MB-tmpfs:
   heiler Alt-Bericht, keine `.part`-Reste, Abbruch von `copy_project_to`, `rc=2` ohne Traceback, Notfallbericht).

---

## 8. Änderungen in diesem Branch (Commits)

```
3aecb2b v1.4.4: pyproject.toml (Ruff-Konfiguration), --check zeigt Web-Templates + Demo-Cache, klare ZIP-Fehler, 125 Kern-Tests
a06616a v1.4.3: echter Godot-Web-Export in der CI (Template-Fetcher mit Cache, Gruppe 10 selbstheilend, Backslash-Fix), 120 Kern-Tests
57138a9 v1.4.2: Demo-Fetcher (GitHub-API, spärlich) + CI-Gruppe 12 mit offiziellen Godot-Demos + Coverage-Bericht (112 Kern-Tests)
381f62a v1.4.1: Erkennungs-/Guide-/Redaktions-Tests, toleranter Frame-Parser (97 Kern-Tests)
faecd7c v1.4.1: Ablage aufgeräumt (repo_templates/, examples/, Fixture-Herkunft), frisches Testprotokoll
470f6df v1.4.1: atomare Berichte, Markdown-sichere Überschriften, Plattform-Kill + Hinweis, CHANGELOG, JSON-Vertrag
68f5c0d v1.4.0: N1–N9 geschlossen (+ Restordner-Aufräumen, schärferer --check), 67 Kern-Tests, Suite-Skips, Doku
2ebd820 Härtung: ANSI-Codes im Log, ZIP-Größenlimits, SIGINT räumt Kindprozesse auf; Fixture-Lizenz; Tests
8dc2233 Fix: --dry-run/--list-projects ließen Projektkopien in /var/tmp liegen (+Regressionstests); README: CI, Exit-Codes
f53f6f8 Fix: Nur-Lese-Quellprojekte brachen die Arbeitskopie (rc=2) — Kopie wird jetzt beschreibbar gemacht
225f95c QA: --godot-bin mit falschem Pfad sauber melden; CI-Annotationen kompakt
8cea6ec QA: Härtetests Godot (kaputte/grenzwertige Projekte) und Web (JS-Fehler, 404, Canvas)
b50ca35 CI: Suite-Ausgabe als Annotation veröffentlichen (tests/ci_annotate.py)
6d8c6ac CI: Testergebnisse als Annotation/Step-Summary, Lint-Findings (E9/F) bereinigt
179626b QA: Testsuite lauffähig machen (Fixtures rekonstruiert), echte Bugs fixen, CI mit Xvfb/Godot/Chromium
```

**CI-Nachweis v1.4.4** (`3aecb2b`, Lauf `52269508106`, 4/4 Jobs grün):

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **125** `unittest`-Kern-Tests OK, Suite-Gruppen 1+1b **14/14**, Coverage der Kern-Tests **31 %**, `ruff check .` sauber (Konfiguration aus `pyproject.toml`) |
| `godot-e2e` | Suite **35/35** (inkl. **3 offizieller Godot-Demos** aus Gruppe 12), Härtetests **13/13** |
| `web-e2e` | Suite **14/14** — inkl. **Gruppe 10: echter Godot-HTML5-Export** (`index.html` + `.pck` + `.wasm`), im Chromium gespielt, Canvas reagiert (Pixel-Diff, 0 JS-Fehler) und Quell-Fixture unverändert — plus Härtetests **6/6** |
| `csharp-e2e` | Suite **6/6** |

Summe: **213 Prüfungen grün** (v1.4.0: 143 → v1.4.1: 173 → v1.4.2: 194 → v1.4.3: 208 → v1.4.4: 213).

**CI-Nachweis v1.4.5** (Lauf `52284380352`; macOS-Leg per `workflow_dispatch`, Lauf `52285043991`):

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **135** `unittest`-Kern-Tests OK, Suite-Gruppen 1+1b **14/14**, `ruff check .` sauber |
| `godot-e2e` | Suite **35/35**, Härtetests **13/13** |
| `web-e2e` | Suite **14/14** (inkl. echtem HTML5-Export), Härtetests **6/6** |
| `csharp-e2e` | Suite **6/6** |
| `platform-windows` | **135/135 OK, 4 übersprungen** (POSIX-Prozessgruppen/bash — dort `taskkill /T`) |
| `platform-macos` | **135/135 OK** + Suite-Gruppen 1/1b **14/14** (1 Skip: fehlendes Godot-Binary) |

Summe v1.4.5: **493 Prüfungen** (223 Linux-Jobs + 270 Plattform-Matrix) — plus 10 neue Kern-Tests gegenüber v1.4.4.

**Was der erste Windows-Lauf gefunden hat (10 von 135 Tests rot) — alle Punkte behoben bzw. begründet übersprungen:**

| Befund | Ursache | Lösung |
|---|---|---|
| `%TEMP%`-Pfade passten nicht zu aufgelösten Pfaden | Windows liefert 8.3-Kurznamen (`RUNNER~1`) | `TemporaryDirectory`-Pfad wird in den Tests aufgelöst |
| `bash -c` startete eine WSL-Meldung statt Shell | Windows hat einen **WSL-Stub**; `CreateProcess` findet System32 vor dem `PATH` | echter `bash`-Probe-Lauf + absoluter Pfad; POSIX-Klassen auf Windows mit Begründung übersprungen |
| Auto-Suche fand nichts | `/home/user` ist hart kodiert | `workspace_search_root()` nutzt außerhalb von Linux das Home-Verzeichnis |
| ZIP-Backslash-Test | `zipfile` normalisiert `os.sep` beim Schreiben *und* Lesen zu `/` | Test schreibt das Archiv byteweise; plattformrichtige Erwartung (Backslash- vs. Zip-Slip-Meldung) |
Hinweis zur Reproduzierbarkeit: Die macOS-Läufe hingen mehrfach >15 Minuten in der Runner-Warteschlange und wurden
von GitHub **abgebrochen** (`cancelled`) — das ist Infrastruktur, kein Testfehler; der Windows-Leg läuft in ~30 s.
Deshalb läuft der macOS-Leg seit dem Folge-Commit nur noch auf Abruf (`gh workflow run ci.yml`), Windows bei jedem Push.

**CI-Nachweis v1.4.29 (Lauf `53031397256`):** alle sechs Jobs grün (macOS wie entworfen übersprungen).

| Job | Ergebnis |
|---|---|
| `lint-and-core` (Job `164208438833`) | **343 Kern-Tests OK** in 20,0 s · Coverage **62 %** (Schwelle 55 %) · Suite 1+1b **14/14** · Disk-voll **16/16** |
| `platform-windows` (Job `164208439368`) | **343/343 OK, 16 übersprungen** in 25,9 s — die Leck-Tests laufen auch dort (Token-Pfade sind plattformneutral) |

Die Leck-Tests prüfen bewusst **stdout und stderr** und benutzen ein `127.0.0.1:1`-Ziel für den
ZIP-Pfad: der Verbindungsfehler tritt sofort ein, und die Fehlermeldung enthält die URL — genau der
Pfad, über den das Token vorher entkam.

**CI-Nachweis v1.4.28 (Lauf `53028355213`):** alle sechs Jobs grün (macOS wie entworfen übersprungen).

| Job | Ergebnis |
|---|---|
| `lint-and-core` (Job `164198352094`) | **338 Kern-Tests OK** in 15,5 s · Coverage **62 %** (Schwelle 55 %) · Suite 1+1b **14/14** · Disk-voll **16/16** |
| `platform-windows` (Job `164198352408`) | **338/338 OK, 16 übersprungen** in 23,5 s — inklusive der neuen JSON-Vertragstests (die Pipeline läuft dort über `cmd.exe`, nicht per Skip) |

Der Windows-Job ist hier der eigentliche Beweis: `--json-check` war **auf jeder Plattform** verunreinigt,
und der Pipeline-Test prüft die dokumentierte Kette jetzt auch dort (`shell=True` statt `bash`).

**CI-Nachweis v1.4.27 (Lauf `53023889875`):** alle sechs Jobs grün (macOS wie entworfen übersprungen).

| Job | Ergebnis |
|---|---|
| `lint-and-core` (Job `164183657857`) | **333 Kern-Tests OK** in 20,4 s · Coverage **61 %** (Schwelle 55 %) · Suite 1+1b **14/14** · Disk-voll **16/16** |
| `platform-windows` (Job `164183657161`) | **333/333 OK, 16 übersprungen** in 27,0 s |

**CI-Nachweis v1.4.26 (Lauf `53020000481`):** alle sechs Jobs grün (macOS wie entworfen übersprungen).

| Job | Ergebnis |
|---|---|
| `lint-and-core` (Job `164170583660`) | **330 Kern-Tests OK** in 19,6 s · Coverage **61 %** (Schwelle 55 %) · Suite 1+1b **14/14** · Disk-voll **16/16** · `[FAIL]-Zeilen: 0` |
| `platform-windows` (Job `164170583777`) | **330/330 OK, 16 übersprungen** in 16,0 s — die neuen Doku-Tests laufen auch dort (plattformneutral) |
| Wochenlauf `53021330729` (Job `164175085962`, `macos-15-intel`) | **330/330 OK (2 Skips)** in 65,8 s · Suite **14/14** (1 Skip) · Lauf `success` nach 100 s — die Doku-Tests laufen auch auf macOS |

**Wochenlauf v1.4.25 (erster echter Lauf `52828239219`, ausgelöst per `gh workflow run macos-weekly.yml --ref main`):**

| Schritt | Ergebnis |
|---|---|
| Pflichtspur `macos-15-intel` (Job `163531025978`) | **324/324 Kern-Tests OK, 2 übersprungen** in 61,1 s · Suite 1+1b **14/14** (1 Skip) · `[FAIL]-Zeilen: 0` |
| Bonus-Job `macos-13` | **nie zugeteilt** — stand nach dem Start um 19:55:47 UTC weiter auf `queued`, während die Pflichtspur längst grün war |
| Folge | Der **Gesamtstatus des Laufs blieb `queued`** (bis zu 45 min Timeout) → die Ampel „auf macOS zuletzt grün" war nicht sofort ablesbar. Deshalb ist `macos-13` in v1.4.25 aus dem Wochenlauf entfernt (bleibt nur im CI-Workflow auf Abruf). |
| **Nachweis der Korrektur** | Neuer Lauf `52830506593` (nur noch `macos-15-intel`, Job `163538757831`): **325/325 Kern-Tests OK (2 Skips)** in 56,7 s, Suite **14/14**, `[FAIL]-Zeilen: 0` — **Gesamtstatus `success` nach 82 Sekunden** (20:09:23 → 20:10:45 UTC). Vorher blieb derselbe Ablauf bis zu 45 Minuten „in Arbeit". |

**CI-Nachweis v1.4.24 (Lauf `52824156408`):** Die macOS-Kern-Suite ist jetzt eine Composite Action
(`.github/actions/core-suite`), die von beiden Jobs in `ci.yml` **und** vom neuen wöchentlichen
Workflow `macos-weekly.yml` (montags 05:17 UTC) benutzt wird. Damit veraltet die macOS-Ampel nicht
mehr: der jüngste grüne Lauf des Wochen-Workflows ist automatisch der Beleg.

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **324** Kern-Tests OK (Ran 324 in 19,1 s), Coverage **61 %** (Schwelle 55 %), Suite 1+1b **14/14**, Disk-voll **16/16** |
| `platform-windows` | **324/324 OK, 16 übersprungen** (mit `pyyaml`, also inklusive der Verdrahtungstests; `[FAIL]-Zeilen: 0`) |
| `platform-macos-arm` (`macos-15-intel`) | **324/324 OK (2 Skips)** in 64,5 s + Suite **14/14** (1 Skip), `[FAIL]-Zeilen: 0` — ausgeführt über die gemeinsame Action `.github/actions/core-suite` (Lauf `52825547285`, Job `163521892534`). `macos-13` stand im selben Lauf weiter auf `queued` — genau deshalb ist nur der Intel-15-Job Pflichtspur. |

Nebenbei wurde ein echter Melde-Fehler gefunden und behoben: `tests/ci_annotate.py` zählte jede
Zeile mit `[FAIL]` **irgendwo** darin als Fehlschlag — also auch Programmausgaben des getesteten
Codes. Im Windows-Job von Lauf `52823315178` stand deshalb „1 [FAIL]-Zeile" bei vollständig grünen
Tests (319/319 OK), und die Annotation ging als `error` raus. Ein Agent hätte einen Fehlschlag
gemeldet, den es nie gab. Jetzt zählt nur der Zeilenanfang; die Logik ist als `summarize()`
herausgezogen und mit 5 Tests abgesichert.

Die 6 neuen Tests (`TestCiWiring`) prüfen die Verdrahtung selbst: Workflows parsen, beide macOS-Jobs
delegieren an genau eine Action (kein Inline-Schritt mehr), sie bleiben auf `workflow_dispatch`
beschränkt, kein `macos-14`, echter Wochenplan, primäre Spur nicht „darf scheitern", existierende
Pfade, nur deklarierte Eingaben und dieselben Gates wie Linux. `pyyaml` wird dafür in CI
installiert — ohne das Paket würden die Tests still übersprungen und die Prüfung wäre wertlos.

**macOS — erster bestätigter grüner Lauf (30.12.2026):** Job `platform-macos-arm`
(`macos-15-intel`) in Lauf `52749792143`:

| Schritt | Ergebnis |
|---|---|
| Kern-Suite (`tests/test_core.py`) | **313/313 OK, 2 übersprungen** in 79 s |
| Suite-Gruppe 1 + 1b | **14/14 OK**, 1 übersprungen |
| Health-Check (`--check` + `--json-check`) | durchgelaufen |

Damit ist die engine-freie Logik auch auf **macOS** belegt (bisher stand dort nur „zuletzt grün" ohne
belastbare Wiederholung). Zwei Erkenntnisse aus dem Versuch:

1. **`macos-14` ist für dieses Repository nicht verfügbar** — GitHub lehnt den Job in derselben
   Sekunde ab: *„The configuration 'macos-14-arm64-us-default' is not supported"*. Der zweite Job läuft
   deshalb auf `macos-15-intel` (x86, eigene Warteschlange).
2. Der **`macos-13`-Pool bleibt unzuverlässig**: derselbe Lauf, gleiche Minute — `macos-13` stand
   nach über 7 Minuten noch auf `queued`, während `macos-15-intel` längst fertig war. Beide Jobs
   bleiben nur auf Abruf aktiv; **ein** grüner Lauf aus einem der beiden genügt als Nachweis.

Nur der **Rendering**-Teil (Godot/Web/C#) bleibt Linux vorbehalten — dafür braucht es Xvfb + Mesa
llvmpipe, und das ist auf macOS-Runnern nicht verfügbar.

**CI-Nachweis v1.4.22** (Lauf `52740521721`, alle Jobs grün; `platform-macos` weiterhin nur auf Abruf):

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **313** Kern-Tests OK, Coverage **61 %** (Kindprozesse mitgemessen, Schwelle 55 % greift), Suite 1+1b **14/14**, Disk-voll-Test **16/16** |
| `godot-e2e` | Suite **39/39** (5 offizielle Demos), Härtetests **13/13** |
| `godot-compat` | **12/12 Tag-Prüfungen**, **1/1 echter Lauf mit Godot 4.3-stable**, **10/10 Prüfungen des Parallel-Beweises** (3 gleichzeitige Läufe in 15,8 s, gemeinsamer Cache, Godot genau **einmal** geladen) |
| `web-e2e` | Suite **14/14** (echter Godot-HTML5-Export), Härtetests **6/6** |
| `csharp-e2e` | Suite **6/6** |
| `platform-windows` | **313/313 OK, 16 übersprungen** (POSIX-Sonderdatei-, Signal- und chmod/DISPLAY-Tests) |

Summe v1.4.22: **757 Prüfungen** (343 + 52 + 23 + 20 + 6 + 313).

**Paralleler Betrieb (v1.4.22, im CI bewiesen):** drei gleichzeitige Läufe mit demselben
`--work-dir` und verschiedenen `--out`-Ordnern enden alle mit Exit-Code 0, jeder mit eigenem
Screenshot und eigenem Bericht; Godot wird dabei **genau einmal** geladen (die anderen Läufe warten
auf die `CacheLock` und übernehmen den fertigen Cache), und es bleiben keine Sperrdateien,
`run_…`-Ordner oder `.part`-Downloads zurück.

**CI-Nachweis v1.4.21** (Lauf `52737643987`, alle Jobs grün; `platform-macos` weiterhin nur auf Abruf):

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **303** Kern-Tests OK, Coverage **61 %** (Kindprozesse mitgemessen, Schwelle 55 % greift), Suite 1+1b **14/14**, Disk-voll-Test **16/16** |
| `godot-e2e` | Suite **39/39** (5 offizielle Demos), Härtetests **13/13** |
| `godot-compat` | **12/12 Tag-Prüfungen OK** + **1/1 echter Lauf mit Godot 4.3-stable** |
| `web-e2e` | Suite **14/14** (echter Godot-HTML5-Export), Härtetests **6/6** |
| `csharp-e2e` | Suite **6/6** |
| `platform-windows` | **303/303 OK, 16 übersprungen** (POSIX-Sonderdatei-, Signal- und chmod/DISPLAY-Tests) |

Summe v1.4.21: **727 Prüfungen** (333 + 52 + 13 + 20 + 6 + 303).

**Langlauf-Speicher (v1.4.21, gemessen):** 60 Berichte hintereinander → RSS-Wachstum < 8 MB
(gemessen ~0,5 MB über 160 Iterationen, tracemalloc-Netto +51 KB); 100 kaputte Rohdatensätze durch
`sanitize_report_input` → stabil; 25 `run_proc`-Aufrufe → `_ACTIVE_PGIDS` leer; 500× dasselbe
Geheimnis → ein Registry-Eintrag. Abrufbar über die neue `--check`-Komponente `Speicher (RSS)` (Linux/Windows; auf Windows über die Win32-API, was der Windows-Lauf erzwungen hat).

**CI-Nachweis v1.4.20** (Lauf `52637068891`, alle Jobs grün; `platform-macos` weiterhin nur auf Abruf):

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **297** Kern-Tests OK, Coverage **62 %** (Kindprozesse mitgemessen, Schwelle 55 % greift), Suite 1+1b **14/14**, Disk-voll-Test **16/16** |
| `godot-e2e` | Suite **39/39** (5 offizielle Demos), Härtetests **13/13** |
| `godot-compat` | **12/12 Tag-Prüfungen OK** + **1/1 echter Lauf mit Godot 4.3-stable** |
| `web-e2e` | Suite **14/14** (echter Godot-HTML5-Export), Härtetests **6/6** |
| `csharp-e2e` | Suite **6/6** |
| `platform-windows` | **297/297 OK, 9 übersprungen** (POSIX-Sonderdatei-/Signal-Tests) |

Summe v1.4.20: **715 Prüfungen** (327 + 52 + 13 + 20 + 6 + 297).

**Korrektur an der QA-Methodik (v1.4.20):** Die bisher berichtete Coverage (48–51 %) war zu niedrig,
weil Kindprozesse nicht mitgemessen wurden — obwohl gerade die CLI-Tests `see_game.py` als eigenen
Prozess starten. Mit `.coveragerc` (`parallel = true`) + `COVERAGE_PROCESS_START` + `coverage combine`
sind es **62 %**; die CI-Schwelle steigt von 40 % auf **55 %**. Zusätzlich 17 neue Kern-Tests, davon
14 für die Entscheidungswege der CLI (`--dry-run --json-summary`, `--repo` mit lokalem Repo inkl.
Pfad-Escape, `--zip`, `--list-projects`, Browser-Suche).

**CI-Nachweis v1.4.19** (Lauf `52632785824`, alle Jobs grün; `platform-macos` weiterhin nur auf Abruf):

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **279** Kern-Tests OK, Coverage **51 %** (Schwelle 40 % greift), Suite 1+1b **14/14**, Disk-voll-Test **16/16** |
| `godot-e2e` | Suite **39/39** (5 offizielle Demos), Härtetests **13/13** |
| `godot-compat` | **12/12 Tag-Prüfungen OK** + **1/1 echter Lauf mit Godot 4.3-stable** |
| `web-e2e` | Suite **14/14** (echter Godot-HTML5-Export), Härtetests **6/6** |
| `csharp-e2e` | Suite **6/6** |
| `platform-windows` | **279/279 OK, 9 übersprungen** (POSIX-Sonderdatei-/Signal-Tests) |

Summe v1.4.19: **679 Prüfungen** (309 + 52 + 13 + 20 + 6 + 279).

**Siebzehnter echter Befund (v1.4.19):** Der gemeinsame Godot-/dotnet-Cache war bei parallelen Läufen
nicht geschützt — zwei Läufe luden in dieselbe ZIP-Datei und entpackten in denselben Ordner
(`rmtree` inklusive), abgebrochene Downloads hinterließen halbe ZIPs, die wie gültige Cache-Einträge
aussahen. Jetzt: `CacheLock` + atomarer Download (`.part` → `os.replace`) + atomares Entpacken
(`.tmp_…` → Zielordner).

**CI-Nachweis v1.4.18** (Lauf `52630219996`, alle Jobs grün; `platform-macos` weiterhin nur auf Abruf):

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **268** Kern-Tests OK, Coverage **50 %** (Schwelle 40 % greift), Suite 1+1b **14/14**, Disk-voll-Test **16/16** |
| `godot-e2e` | Suite **39/39** (5 offizielle Demos), Härtetests **13/13** |
| `godot-compat` | **12/12 Tag-Prüfungen OK** + **1/1 echter Lauf mit Godot 4.3-stable** |
| `web-e2e` | Suite **14/14** (echter Godot-HTML5-Export), Härtetests **6/6** |
| `csharp-e2e` | Suite **6/6** |
| `platform-windows` | **268/268 OK, 9 übersprungen** (POSIX-Sonderdatei-/Signal-Tests) |

Summe v1.4.18: **657 Prüfungen** (298 + 52 + 13 + 20 + 6 + 268).

**Fünfzehnter und sechzehnter echter Befund (v1.4.18):** `kill_active_children` tötete über eine
wiederverwendete PID eine **fremde** Prozessgruppe (jetzt Startzeit-Vergleich über `/proc/<pid>/stat`),
und zwei gleichzeitige Läufe im selben `--work-dir` teilten sich HOME samt Godot-Editor-Konfiguration
(jetzt eigenes `run_…/isolated_home`, Chromium-Profil mit PID + Nanosekunden).

**CI-Nachweis v1.4.17** (Lauf `52618722060`, alle Jobs grün; `platform-macos` weiterhin nur auf Abruf):

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **260** Kern-Tests OK, Coverage **50 %** (Schwelle 40 % greift), Suite 1+1b **14/14**, Disk-voll-Test **16/16** |
| `godot-e2e` | Suite **39/39** (5 offizielle Demos), Härtetests **13/13** |
| `godot-compat` | **12/12 Tag-Prüfungen OK** + **1/1 echter Lauf mit Godot 4.3-stable** |
| `web-e2e` | Suite **14/14** (echter Godot-HTML5-Export), Härtetests **6/6** |
| `csharp-e2e` | Suite **6/6** |
| `platform-windows` | **260/260 OK, 9 übersprungen** (POSIX-Sonderdatei-/Signal-Tests) |

Summe v1.4.17: **641 Prüfungen** (290 + 52 + 13 + 20 + 6 + 260).

**Vierzehnter echter Befund (v1.4.17):** `write_reports` brach bei unbrauchbaren Rohdaten ab
(`project_meta=None`, `records=None`, Zahl als Bildpfad, `js_errors=[None]`, Objekt in `details` …).
21 von 67 feindseligen Varianten eines Seed-Fuzz stürzten ab — bei vorhandenen Screenshots, aber ohne
Bericht. `sanitize_report_input()` normalisiert jetzt alles und nennt jede Korrektur (`report_notes`).

**CI-Nachweis v1.4.16** (Lauf `52400250853`, alle Jobs grün; `platform-macos` weiterhin nur auf Abruf):

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **256** Kern-Tests OK, Coverage **48 %** (Schwelle 40 % greift), Suite 1+1b **14/14**, Disk-voll-Test **16/16** |
| `godot-e2e` | Suite **39/39** (5 offizielle Demos), Härtetests **13/13** |
| `godot-compat` | **12/12 Tag-Prüfungen OK** (81 Tags gelesen, Tabelle deckt sich) + **1/1 echter Lauf mit Godot 4.3-stable** — Engine meldet `4.3.stable.official.77dcf97d8`, Import rc=0, Exit-Code 0, **7 Screenshots** (2 direkt + 5 Szenen-Stichprobe) |
| `web-e2e` | Suite **14/14** (echter Godot-HTML5-Export), Härtetests **6/6** |
| `csharp-e2e` | Suite **6/6** |
| `platform-windows` | **256/256 OK, 9 übersprungen** (POSIX-Sonderdatei-/Signal-Tests) |

Summe v1.4.16: **633 Prüfungen** — die Summe der Job-Zahlen: 286 + 52 + 13 + 20 + 6 + 256.

> Korrektur: für v1.4.15 waren es korrekt gerechnet **616** Prüfungen (284 + 52 + 20 + 6 + 254); der
> damalige Bericht nannte versehentlich 610. Die Zahl oben ist die nachgerechnete.

**CI-Nachweis v1.4.15** (Lauf `52397558016`, alle Jobs grün; `platform-macos` weiterhin nur auf Abruf):

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **254** Kern-Tests OK, Coverage **48 %** (Schwelle 40 % greift), Suite 1+1b **14/14**, Disk-voll-Test **16/16** (ZIP-Ablehnung auf echtem `tmpfs`) |
| `godot-e2e` | Suite **39/39** (5 offizielle Demos), Härtetests **13/13** |
| `web-e2e` | Suite **14/14** (echter Godot-HTML5-Export), Härtetests **6/6** |
| `csharp-e2e` | Suite **6/6** |
| `platform-windows` | **254/254 OK, 9 übersprungen** (POSIX-Sonderdatei-/Signal-Tests; Windows-VM-Runner, keine Hardware-Validierung) |

Summe v1.4.15: **610 Prüfungen**.

**Neun echte Befunde aus den neuen Fuzz-/Randfall-Tests (behoben):**

| Befund | Wirkung | Behebung |
|---|---|---|
| `run_proc` warf `UnicodeDecodeError` bei nicht-UTF-8-Ausgaben | ein einziges ungültiges Byte (fremde Codepage, kaputtes Werkzeug, Binärmüll) riss den **kompletten Lauf** ab | `encoding="utf-8", errors="replace"` — Log bleibt lesbar, Ersatzzeichen statt Absturz |
| `make_contact_sheets` scheiterte ohne vorhandenen Zielordner | Speichern warf `FileNotFoundError`, wurde als „Pillow fehlgeschlagen" verschluckt und der Bericht behauptete „kein Kontaktblatt" | Ordner wird in der Funktion selbst angelegt |
| `prune_stale_run_dirs` ließ die Projektkopie abgebrochener Läufe für immer liegen | nach SIGKILL/Timeout blieb die isolierte Kopie (bis hunderte MB) dauerhaft im Arbeitsordner — genau der Plattenfresser-Fall aus dem Disk-voll-Test | zweistufig: leer ab 24 h, mit Inhalt ab 72 h; Fremdordner unangetastet, Schwellen konfigurierbar |
| SIGTERM/SIGHUP beendeten den Prozess **sofort** | Timeout/CI-Cancel/`kill` ließ laufende Godot-/Xvfb-Prozesse (eigene Session) und die volle Projektkopie zurück — kein `finally`, kein Bericht | Signal-Handler machen daraus einen geordneten Abbruch (Kinder beendet, Notfallbericht, Arbeitsordner weg), Exit-Code 143/129; `finally` killt verbliebene Gruppen |
| ZIP-Entpacken prüfte nur absolute Grenzen (8 GB), nicht den freien Platz | auf einem Rechner mit 3 GB frei lief ein 4-GB-ZIP in die volle Platte (halbe Bäume, ENOSPC); `extractall` verwarf zudem das `+x`-Bit | Budget aus `(frei − 200 MB) × 70 %` + laufende Prüfung alle 16 MB, eigenes Chunk-Entpacken mit Aufräumen und Klarmeldung |
| Zwei gleichzeitige Läufe im selben `--out`-Ordner überschrieben sich | beide schreiben `shots/f0001.png`, `report.json`, `BERICHT_FUER_AGENTEN.md` — der Bericht zeigte Bilder des anderen Laufs | Sperrdatei `.game_sight.lock` (PID/Host/Start), Exit-Code **4** mit Klartext-Hinweis, Karteileichen toter Prozesse werden übernommen, `--allow-parallel` als bewusster Ausweg |
| Projekt-Kopie brach bei Sonderdateien ab **und** ein Symlink auf `/dev/zero` füllte die Platte | FIFO/Socket/kaputter Symlink/unlesbare Datei → `shutil.Error`, ganzer Lauf tot; `/dev/zero`-Link → ENOSPC nach mehreren GB | Sonder-Einträge werden erkannt, übersprungen und im Bericht genannt; Platz-Check `(frei − 200 MB) × 85 %` **vor** dem Kopieren |
| `redact` reinigte nur das Logfile, nicht die Rückgaben | ein gesprächiges `git` (z. B. `GIT_CURL_VERBOSE=1`) schrieb `AUTHORIZATION: bearer ghp_…` in Fehlermeldung und **Notfallbericht** | zentrale Geheimnis-Registry, Entschärfung in `log()`, `run_proc()` und `atomic_write_text()`; Zugangsdaten aus URLs werden registriert und maskiert |
| Alte Bilder früherer Läufe blieben im wiederverwendeten Ausgabeordner | ein Agent/Mensch zeigte `02_kontaktblatt.jpg` und `shots/*.png` eines **älteren** Laufs als aktuelle Ergebnisse | `remove_stale_outputs()` räumt Altlasten weg (nur bei eigenen Bildern, nur Bilddateien) und der Bericht nennt die Anzahl |

**Hardware-/Plattformtests — bewusst beim Nutzer:** Godot-/Web-Rendering und C#-Build auf einer echten
Windows-/macOS-Maschine prüft der Nutzer am Ende selbst. Die Windows-CI-Leg ist ausdrücklich **keine**
Hardware-Validierung, sondern eine Portabilitätsprüfung der engine-freien Logik auf einem Windows-VM-Runner;
der macOS-Leg läuft nur auf Abruf (Runner-Pool chronisch ausgelastet).

**CI-Nachweis v1.4.6** (Lauf `52292587683`):

| Job | Ergebnis |
|---|---|
| `lint-and-core` | **153** Kern-Tests OK (Coverage **39 %**, vorher 32 %), Suite 1+1b **14/14**, **Disk-voll-Test 11/11** |
| `godot-e2e` | Suite **39/39** (jetzt **5 offizielle Demos**), Härtetests **13/13** |
| `web-e2e` | Suite **14/14** (inkl. echtem Godot-HTML5-Export), Härtetests **6/6** |
| `csharp-e2e` | Suite **6/6** |
| `platform-windows` | **153/153 OK, 0 übersprungen** — inkl. echtem `taskkill /T`-Timeout-Pfad |
| `platform-macos` | auf Abruf; der arm64-Pool war zuletzt überlastet (Job nach ~15 min Warteschlange von GitHub abgebrochen) — letzter grüner macOS-Lauf: `52285043991` (135/135) |

Summe v1.4.6: **422 Prüfungen** in den vier Linux-Jobs + **153** im Windows-Leg = **575**; das macOS-Leg (167) kommt hinzu, sobald ein Runner frei ist.

**Was v1.4.6 an echten Befunden gebracht hat:**

| Befund | Wirkung | Behebung |
|---|---|---|
| `--check` ignorierte `--work-dir` | Die Platz-Warnung bewertete die falsche Platte — genau die Warnung, die vor zu wenig Platz schützen soll | `_check_work_root()` reicht `--work-dir` an alle Prüfungen durch |
| Projektname/Szenentexte landeten **roh** im Markdown-Bericht | `<img onerror=…>` aus einem fremden `project.godot` wäre in einem Markdown-Viewer ausführbar | `md_plain()` entschärft `<`/`>`, neue Helfer `_md()`/`_md_cell()` für alle spielstammenden Texte; `report.json` bleibt roh |
| Rest-Risiko „volle Festplatte" war unbewiesen | keine Aussage möglich | `tests/test_disk_full.py` (tmpfs) — 11 Prüfungen, im CI-Lint-Job |

**Neue/geänderte Dateien:** `.github/workflows/ci.yml`, `.gitignore`, `tests/run_tests.py` (aus Root verschoben + gefixt), `tests/fixtures/**` (8 Fixtures rekonstruiert), `tests/test_core.py`, `tests/test_edge_godot.py`, `tests/test_edge_web.py`, `tests/ci_annotate.py`, `tests/fetch_godot_demo.py` (Demo-Downloader), `tests/test_results*.txt`, `see_game.py`, `README.md`, `CHANGELOG.md`, `repo_templates/**`, `examples/**`.

---

## 9. Selbst nachprüfen (3 Befehle)

```bash
python3 -m unittest discover -s tests -p "test_core.py" -v   # 509 Kern-Tests, keine Engine nötig
python3 see_game.py --check                                  # Umgebungs-Health-Check
gh run list --workflow=ci.yml --limit 3                      # letzte CI-Läufe
gh api /repos/AndrexTheDev/Software-Rasterizer-CPU-only-/check-runs/<job-id>/annotations --jq '.[].message'
```

Auf einem Rechner **mit** Xvfb + Godot (oder im CI):

```bash
python3 tests/run_tests.py --skip-external      # komplette Suite
python3 tests/test_edge_godot.py -v             # Härtetests Godot
python3 tests/test_edge_web.py -v               # Härtetests Web (Playwright + Chromium)
```
