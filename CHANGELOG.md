# Changelog — Game Sight (`see_game.py`)

Alle Versionen sind rückwärtskompatibel in der Bedienung: neue Schalter sind optional,
bestehende Aufrufe funktionieren unverändert. Format: [Keep a Changelog](https://keepachangelog.com/de/1.1.0/).

## [1.4.60] — 2026-12-27

### Behoben (Produktcode)
- **„Dein Originalprojekt wurde nicht verändert“ stand auch bei abgebrochenem Vergleich.**
  `original_tree_fingerprint()` bricht bei 200 000 Dateien ab; der Bericht behauptete trotzdem den vollen
  Beleg. Bei einem riesigen Projekt deckte er nur den Anfang ab.
- **Fix:** Bei Abbruch „Der **verglichene Teil** … ist unverändert … **Aber:** der Fingerabdruck ist bei
  200 000 Dateien abgebrochen — nur dieser Teil wurde verglichen, der Rest deines Projekts **nicht**.“
  plus Warnung in Abschnitt 3. Mit vollständigem Fingerabdruck bleibt der starke Satz.

### Nicht geändert
- Fingerabdruck-Verfahren, Kopierlogik, Exit-Codes. Version `1.4.60`.

### Grenzen
- Der Fingerabdruck bleibt **kein Inhalts-Hash** (Pfad, Größe, mtime) — eine Änderung, die dieselbe Größe
  und mtime behält, wird nicht erkannt. Das ist unverändert seit v1.4.36.
- Die 200 000-Dateien-Grenze ist fest im Code; sie ist nicht über eine Option einstellbar.

### Tests
- **5 neue Kern-Tests** (`TestTruncatedFingerprintIsNoProof`).
- **574** Kern-Tests, **1279** Prüfungen bei jedem Push
  (Lint 604 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 574), macOS-Leg **588**.

## [1.4.59] — 2026-12-27

### Behoben (Produktcode)
- **Der „Befehl zum erneuten Ausführen“ erzeugte einen anderen Lauf.** Er enthielt weder `--engine` noch
  `--quick`; wer ihn kopierte, startete einen vollen Godot-Lauf statt des schnellen Web-Laufs — andere
  Bilder, andere Fehler. Der Bericht versprach eine Wiederholung, die es nicht war.
- **Fix:** Der Befehl enthält jetzt `--engine <engine>` und (bei Schnellmodus) `--quick` — also genau den
  Lauf, dessen Bericht darüber steht.

### Nicht geändert
- Aufnahme, Berichtsgliederung, Exit-Code-Vertrag. Version `1.4.59`.

### Grenzen
- Weitere Feineinstellungen (`--frames`, `--click-frames`, `--scene-limit`, `--import-timeout`) stehen
  weiterhin nicht im Befehl: sie haben Standardwerte, die `--quick` überschreibt; ein von Hand gesetzter
  Sonderwert wird nicht wiederholt.
- `--work-dir`/`--keep-work` sind bewusst nicht im Befehl (sie beschreiben keine Aufnahme-Eigenschaft).

### Tests
- **5 neue Kern-Tests** (`TestReplayCommandIsFaithful`) — inklusive Gegenprobe: ohne `--quick` darf
  `--quick` auch nicht im Befehl stehen.
- **569** Kern-Tests, **1269** Prüfungen bei jedem Push
  (Lint 599 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 569), macOS-Leg **583**.

## [1.4.58] — 2026-12-27

### Behoben (Produktcode)
- **„Alle Einzelbilder in Originalgröße“ stand auch ohne ein einziges Bild da.** Abschnitt 6 verwies
  damit auf einen Ordner voller Bilder, die nie existierten; umgekehrt fehlte im guten Fall jede Zahl.
- **Fix:** ohne eigene Bilder „**Keine eigenen Einzelbilder:** `…/shots` ist leer (bzw. existiert nicht) —
  es gibt hier nichts zu öffnen.“; mit Bildern „Alle Einzelbilder in Originalgröße **(N Datei(en))**“.
  Der Text für fremde Bilder aus v1.4.48–50 bleibt unverändert (per Test abgesichert).

### Nicht geändert
- Aufnahme, Blatt-Erzeugung, Exit-Code-Vertrag. Version `1.4.58`.

### Grenzen
- Die Zahl zählt die **eigenen** Bilder dieses Laufs (0-Byte-Dateien ausgenommen, v1.4.55) — nicht die
  tatsächliche Dateizahl im Ordner; fremde Dateien nennt weiterhin der Fremd-Text.

### Tests
- **5 neue Kern-Tests** (`TestShotsBulletTellsTheTruth`).
- **564** Kern-Tests, **1259** Prüfungen bei jedem Push
  (Lint 594 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 564), macOS-Leg **578**.

## [1.4.57] — 2026-12-27

### Behoben (Produktcode)
- **`--json-summary` verschwieg alle Vorbehalte.** Die Zusammenfassung ist der Vertrag für Agenten, die
  programmatisch auswerten; sie nannte `problems_count: 0` und sonst nichts — auch dann, wenn `logs/`
  leer war, Logs aus einem früheren Lauf dalagen oder Bilddateien 0 Byte hatten. Wer nur sie liest, hielt
  den Lauf für unauffällig.
- **Fix:** neue Felder `warnings_count`, `warnings` (dieselben Texte wie im Bericht, auf 20 begrenzt) und
  `broken_shots`. Die Zusammenfassung darf nicht weniger sagen als der Bericht.

### Nicht geändert
- Exit-Codes, Berichtstexte, Aufnahme. Version `1.4.57`.

### Grenzen
- `warnings` ist auf 20 Einträge begrenzt (wie die Anzeige im Bericht); bei mehr Warnungen nennt
  `warnings_count` die echte Zahl — der Rest steht in `report.json` (`warnings` dort vollständig).

### Tests
- **5 neue Kern-Tests** (`TestJsonSummaryCarriesWarnings`) — inkl. Abgleich der Warnungsliste mit
  `report.json`; der Test liest die eingerückte Zusammenfassung vom ersten `{` bis zum letzten `}`.
- **559** Kern-Tests, **1249** Prüfungen bei jedem Push
  (Lint 589 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 559), macOS-Leg **573**.

## [1.4.56] — 2026-12-27

### Behoben (Produktcode)
- **Leere Versprechen im Bericht.** Ohne eigene Bilder stand in Abschnitt 1 „Versuche für diese
  Einzelbilder `read_file`:“ ohne einen einzigen Pfad; Abschnitt 6 versprach „Kontaktblatt-Dateien (zum
  Herunterladen …)“ ohne Datei. Ein Agent, der der Anleitung folgt, sucht Dateien, die nie existierten.
- **Fix:** Ohne eigene Bilder heißt es „**Es wurden KEINE eigenen Einzelbilder erzeugt** … behaupte
  nichts Gesehenes!“; ohne Blätter „**Kontaktblätter:** keine — es wurden keine Bilder aufgenommen“ bzw.
  „das Kontaktblatt konnte nicht erzeugt werden (Grund unter Auffälligkeiten)“. Mit Blatt bzw. mit
  Bildern bleibt alles wie bisher (beide Gegenfälle sind getestet).

### Nicht geändert
- Aufnahme, Blatt-Erzeugung, Exit-Code-Vertrag. Version `1.4.56`.

### Grenzen
- Der „Grund“ für ein fehlendes Blatt ist eine Kurzform; die ausführliche Begründung steht weiterhin
  unter Auffälligkeiten/Fehler — der Bericht behauptet nicht, es sei der einzige Grund.

### Tests
- **6 neue Kern-Tests** (`TestNoEmptyPromises`).
- **554** Kern-Tests, **1227** Prüfungen bei jedem Push
  (Lint 584 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 554), macOS-Leg **568**.

## [1.4.55] — 2026-12-27

### Behoben (Produktcode)
- **0-Byte-PNGs zählten als echte Screenshots.** Ein mitten im Schreiben abgebrochener Lauf (oder eine
  volle Platte) hinterlässt leere Bilddateien; sie wurden gezählt, im Kopf geführt und in der Galerie
  angeboten. Ein Agent, der sie öffnet, sieht nichts — und hält das Spiel für leer.
- **Fix:** Ein Bild zählt nur mit Inhalt: 0-Byte-/unlesbare Dateien fliegen aus Zählung, Kontaktblatt
  und Galerie und werden benannt („behandle sie nicht als ‚das Spiel ist leer‘, sondern als
  fehlgeschlagene Aufnahme“). Neues Feld `broken_shots` in `report.json`.
- **Nebenfund:** Markdown-Fettung (`**…**`) erschien in `galerie.html` wörtlich als Sternchen; wird dort
  jetzt entfernt.

### Nicht geändert
- Aufnahme, Kontaktblatt-Erzeugung, Exit-Code-Vertrag. Version `1.4.55`.

### Grenzen
- Geprüft wird nur die **Dateigröße** (0 Byte) bzw. Lesbarkeit des Stat-Aufrufs. Ein angeschnittenes
  PNG mit ein paar Bytes gilt weiterhin als Screenshot; die Bildvalidierung selbst (Pillow) bleibt
  optional und ist nicht Teil dieser Prüfung.
- Ein Bild, das nur Schwarz zeigt (echter Rendering-Fehler), zählt weiterhin — das ist ein Befund über
  das Spiel, kein Dateifehler.

### Tests
- **6 neue Kern-Tests** (`TestBrokenShotsAreNotScreenshots`).
- **548** Kern-Tests, **1221** Prüfungen bei jedem Push
  (Lint 578 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 548), macOS-Leg **562**.

## [1.4.54] — 2026-12-27

### Behoben (Produktcode)
- **Ein abgeschnittenes Log galt als vollständig.** v1.4.52 lehnte nur leere Dateien ab; ein hart
  beendeter Prozess hinterlässt aber oft eine Datei, die mitten im letzten Eintrag endet. „Keine Fehler
  gefunden“ deckte damit auch das ab, was nie geschrieben wurde.
- **Fix:** Fehlt bei einer nicht-leeren Logdatei der abschließende Zeilenumbruch, wird das benannt —
  Warnung, Abschnitt 6 („N davon ohne Zeilenende“), Feld `log_files_unterminated`, und der Freispruch in
  Abschnitt 4 bekommt den Zusatz „**Aber:** … gilt nur für den gelesenen Teil“. 0-Byte-Dateien werden
  nicht doppelt gemeldet (die sind bereits „nicht ausgewertet“).

### Nicht geändert
- Log-Schreiben, Engine-Auswertung, Exit-Code-Vertrag. Version `1.4.54`.

### Grenzen
- Ein fehlendes Zeilenende ist ein **Indiz**, kein Beweis: ein sauber beendeter Prozess kann genauso
  enden. Ein **vollständiges** Log mit Zeilenende kann umgekehrt abgeschnitten sein, wenn der Schnitt
  genau auf einer Zeilengrenze liegt — das ist an der Datei nicht erkennbar.

### Tests
- **7 neue Kern-Tests** (`TestTruncatedLogsAreFlagged`).
- **542** Kern-Tests, **1215** Prüfungen bei jedem Push
  (Lint 572 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 542), macOS-Leg **556**.

## [1.4.53] — 2026-12-27

### Behoben (Produktcode)
- **Logdateien aus einem früheren Lauf galten als Logs dieses Laufs.** `logs/` wird nicht geleert; ein
  zweiter Lauf im selben `--out`-Ordner nannte die alten Dateien „Logs (N Datei(en))“. Wer darin liest,
  schreibt die Fehler eines fremden Laufs diesem Spiel zu.
- **Fix:** Jede von `run_proc` geschriebene Logdatei wird registriert; alles andere in `logs/` gilt als
  fremd. Neue Warnung (mit Namen und dem Hinweis „liest einen fremden Lauf“), Abschnitt 6 trennt
  „N von diesem Lauf, M aus einem FRÜHEREN Lauf (…)“, neues Feld `log_files_foreign` in `report.json`.
  Ohne gestarteten Lauf wird nichts als fremd bezeichnet; die Registry wird erst beim echten Lauf
  zurückgesetzt, nicht bei `--check`/`--dry-run`/`--version`.

### Nicht geändert
- Log-Schreiben, Engine-Auswertung, Exit-Code-Vertrag. Version `1.4.53`.

### Tests
- **7 neue Kern-Tests** (`TestForeignLogsAreNamed`); der Bericht-Mixin und zwei frühere Testklassen
  setzen den Prozess-Zustand jetzt selbst zurück (sonst galt die eigene Logdatei als fremd).
- **535** Kern-Tests, **1201** Prüfungen bei jedem Push
  (Lint 565 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 535), macOS-Leg **549**.

## [1.4.52] — 2026-12-27

### Behoben (Produktcode)
- **Eine 0-Byte-Logdatei galt als ausgewerteter Log.** v1.4.51 band „keine Fehler gefunden“ an die
  Existenz einer Logdatei; ein beim Start abgebrochener Lauf hinterlässt aber genau eine Datei ohne
  Zeile und hätte den Freispruch wieder erlaubt.
- **Fix:** Auswertbar ist nur, was Inhalt hat (`size > 0`). Ohne auswertbare Datei heißt es in
  Abschnitt 4 „Es wurde KEIN Log ausgewertet: `logs/` enthält nur N 0-Byte-Datei(en), also keine Zeile
  Text“, Abschnitt 6 nennt die 0-Byte-Dateien und ihre Zahl, die Kopfzeile „KEINE auswertbare
  Logdatei“. Neue Warnung (0-Byte = typisch für abgebrochenen Start) und die Felder `log_bytes` sowie
  `log_files_empty` in `report.json`. Abschnitt 6 nennt jetzt zusätzlich die Byte-Zahl.

### Nicht geändert
- Log-Schreiben, Engine-Auswertung, Exit-Code-Vertrag. Version `1.4.52`.

### Tests
- **7 neue Kern-Tests** (`TestEmptyLogsAreNotAnalyzed`).
- **528** Kern-Tests, **1187** Prüfungen bei jedem Push
  (Lint 558 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 528), macOS-Leg **542**.

## [1.4.51] — 2026-12-27

### Behoben (Produktcode)
- **Der Bericht behauptete Logs, die es nicht gab.** Ein Web-Lauf ohne Browser schreibt keine
  Logdatei; `logs/` bleibt leer. Der Bericht nannte sie trotzdem „**Vollständige** Logs“ und hätte ohne
  gemeldete Probleme „Keine `SCRIPT ERROR` … gefunden!“ behauptet — ein Freispruch ohne Beweisaufnahme.
- **Fix:** Ohne Logdatei steht in Abschnitt 4 „**Es wurde KEIN Log ausgewertet** … Daraus folgt
  **nicht**, dass das Spiel fehlerfrei ist.“, in Abschnitt 6 „**KEINE Logdatei** … es gibt nichts
  nachzulesen“, in der Kopfzeile „aus der Engine-Rückmeldung — es gibt KEINE Logdatei“. Neue Warnung
  und das Feld `log_files` in `report.json`. Mit Logdatei bleibt alles wie bisher.

### Nicht geändert
- Log-Schreiben, Engine-Auswertung, Exit-Code-Vertrag. Version `1.4.51`.

### Tests
- **6 neue Kern-Tests** (`TestMissingLogsAreNotClaimed`); der Bericht-Mixin schreibt jetzt eine
  Logdatei (ein echter Lauf hat immer eine), damit der Leerzustand „keine Vorbehalte“ ehrlich bleibt.
- **521** Kern-Tests, **1173** Prüfungen bei jedem Push
  (Lint 551 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 521), macOS-Leg **535**.

## [1.4.50] — 2026-12-27

### Behoben (Produktcode)
- **Ein gescheitertes Aufräumen sah wie ein sauberer Ordner aus.** `remove_stale_outputs()`
  verschluckte `OSError`: `stale_removed` blieb `{'shots': 0, 'sheets': 0}`, das alte Bild lag weiter in
  `shots/` — und keine Warnung nannte es. Reproduziert mit eigenem Bild + altem Bild ohne Löschrecht.
- **Fix:** Fehlschläge werden gesammelt (`failed`) und als `stale_remove_failed` in `report.json` sowie
  als Warnung gemeldet; Rest-Bilder werden jetzt **immer** gesucht (nicht nur bei Läufen ohne eigene
  Bilder) und mit der echten Lage beschrieben.

### Nicht geändert
- Struktur von `stale_removed`, Schwellen, Aufräumpfade; alte Dateien werden weiterhin nicht mit Gewalt
  entfernt. Version `1.4.50`.

### Tests
- **6 neue Kern-Tests** (`TestFailedCleanupIsVisible`); drei bestehende Tests vergleichen das
  Rückgabe-Diktat und nennen jetzt `"failed": []`.
- **515** Kern-Tests, **1161** Prüfungen bei jedem Push
  (Lint 545 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 515), macOS-Leg **529**.

## [1.4.49] — 2026-12-27

### Behoben (Produktcode)
- **Ein altes Kontaktblatt blieb stumm im Ausgabeordner liegen.** v1.4.48 benannte die alten
  Einzelbilder in `shots/`, nicht aber die Kontaktblätter. Reproduziert mit `01_kontaktblatt.jpg` und
  `07_kontaktblatt.png` eines früheren Laufs: `contact_sheets = []`, beide Dateien weiterhin da, kein
  Wort dazu — im Ordner sehen sie wie Ergebnisse dieses Laufs aus.
- **Fix:** Warnung („… aus einem **früheren** Lauf … sie zeigen NICHT diesen Lauf“), Bullet in
  Abschnitt 6, JSON-Feld `stale_sheets_from_earlier_runs` (Anzahl + Dateien), Banner in der Galerie.
  Eigene Blätter zählen nie als alt (Vergleich über aufgelöste Pfade).

### Nicht geändert
- `remove_stale_outputs` (ein Lauf **mit** Blättern räumt weiterhin auf), alle Schwellen, der bewusste
  Verzicht, alte Dateien zu löschen. Version `1.4.49`.

### Tests
- **6 neue Kern-Tests** (`TestStaleSheetsAreNamed`), inkl. echter Lauf mit liegengebliebenem Blatt.
- **509** Kern-Tests, **1149** Prüfungen bei jedem Push
  (Lint 539 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 509), macOS-Leg **523**.

## [1.4.48] — 2026-12-27

### Behoben (Produktcode)
- **Alte Bilder galten als Ergebnis des neuen Laufs.** Ein Lauf ohne Bilder lässt die Bilder des
  vorherigen Laufs absichtlich liegen; der Bericht sagte „0 Screenshots“ und verwies trotzdem auf
  `shots/` als „alle Einzelbilder“. Reproduziert mit drei alten PNGs: `screenshots_count = 0`,
  3 Dateien in `shots/`, keine Warnung.
- **Fix:** Warnung im Bericht („… aus einem **früheren** Lauf … gehören NICHT zu diesem Lauf“),
  Abschnitt 6 sagt „`shots/` ist NICHT der Stand dieses Laufs“, `report.json` bekommt
  `stale_shots_from_earlier_runs` (Anzahl + Dateien), die Galerie einen sichtbaren Hinweis.
- **Fix (rc 4):** Endet der Aufruf an einer Sperre, sagt Game Sight jetzt, dass der im Ausgabeordner
  liegende Bericht von einem früheren Lauf stammt und **nicht** überschrieben wurde.

### Nicht geändert
- `remove_stale_outputs` (ein echter Lauf **mit** Bildern räumt weiterhin auf), der rc-4-Pfad selbst,
  Exit-Code-Vertrag. Version `1.4.48`.

### Tests
- **7 neue Kern-Tests** (`TestStaleShotsAreNotMistaken`), inkl. echtem Lauf ohne Bilder und dem
  rc-4-Fall mit unverändertem altem Bericht.
- **503** Kern-Tests, **1137** Prüfungen bei jedem Push
  (Lint 533 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 503), macOS-Leg **517**.

## [1.4.47] — 2026-12-27

### Behoben (Produktcode)
- **Ein Schreibfehler beim Bericht riss den ganzen Lauf mit.** `write_reports()` schrieb Bericht,
  `report.json` und Galerie in einem Rutsch; scheiterte einer (Platte voll, `report.json` ist ein
  Verzeichnis, Rechte falsch), flog die `OSError` in den `except`-Zweig von `main()` — Exit-Code 2,
  Bild-Zählung weg, keine Erklärung, obwohl die Bilder längst auf der Platte lagen.
- **Fix:** jeder der drei Teile wird über `safe_write_report()` geschrieben (mit Ausweichort), Fehler
  werden gesammelt und im neuen **Abschnitt 7 „Hinweise zum Bericht selbst“** benannt — inklusive des
  Ortes, an dem der Teil wirklich liegt.
- **Fix (Exit-Code):** Ist der Bericht **nirgends** schreibbar, gibt es Code 2 mit klarem Satz. Liegt er
  nur woanders, bleibt der normale Code (0/3), weil die Bilder da sind und der Ort im Log und im
  Bericht steht. `--json-summary` nennt `report_write_errors` und den echten `report_md`-Pfad.

### Nicht geändert
- Exit-Code-Vertrag (0/1/2/3/4), Notfallort-Wahl aus v1.4.40, `--json-summary`-Struktur (nur zwei
  Felder mehr). Version `1.4.47`.

### Tests
- **7 neue Kern-Tests** (`TestReportWriteFailureKeepsImages`), inkl. echtem Lauf mit blockiertem
  `report.json`.
- **496** Kern-Tests, **1123** Prüfungen bei jedem Push
  (Lint 526 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 496), macOS-Leg **510**.

## [1.4.46] — 2026-12-27

### Behoben (Produktcode)
- **Ein scheiternder Bericht riss den Lauf in einen Traceback.** Schlug `atomic_write_text()` für
  `BERICHT_FUER_AGENTEN.md`/`report.json` fehl (klassisch `ENOSPC` — die Platte lief während des Laufs
  voll), warf der `except`-Zweig von `main()` dieselbe `OSError` erneut: Exit-Code 1, kein Bericht, und
  das genau im Moment des Bedarfs. Dasselbe galt für Strg-C/SIGTERM (Abbruchbericht).
- **Fix:** `safe_write_report()` schreibt an den gewünschten Ort, sonst in den Notfallort aus v1.4.40,
  sonst `None` — mit dem Satz „es gibt KEINEN Bericht“. `main()` liefert weiter **rc 2**; Bericht und
  `report.json` liegen im selben Ausweichordner.
- **Fix (Ehrlichkeit):** Der Abbruchtext behauptete „es ist noch kein Screenshot entstanden“. Jetzt
  zählt `count_output_images()` die Bilder in `shots/` und der Bericht nennt die echte Zahl.

### Nicht geändert
- Exit-Code-Vertrag (0/1/2/3/4), Notfallort-Wahl, `--json-summary`. Version `1.4.46`.

### Tests
- **7 neue Kern-Tests** (`TestAbortReportCannotFail`), inkl. Gegenprobe, dass ein normaler Lauf Bericht
  und `report.json` schreibt.
- **489** Kern-Tests, **1109** Prüfungen bei jedem Push
  (Lint 519 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 489), macOS-Leg **503**.

## [1.4.45] — 2026-12-27

### Behoben (Produktcode)
- **`--dry-run` und `--list-projects` haben gelöscht.** Das Aufräumen lief vor den Auskunfts-Zweigen;
  ein 100 h alter `run_rest_alt` war nach einem Dry-Run weg (samt Projektkopie). Beide Modi sagen seit
  v1.4.39, dass sie nichts anlegen — gelöscht haben sie trotzdem, ohne ein Wort darüber.
- **Fix:** `prune_stale_run_dirs(..., delete=False)` beantwortet nur „was würde weg?“ (keine Löschung,
  kein Log). Die Auskunfts-Zweige nutzen das; gelöscht wird erst im echten Lauf.
- **Fix (Sichtbarkeit):** Bleibt etwas liegen, sagt der Dry-Run es —
  `Auskunftsmodus: es wird nichts gelöscht — 2 Rest-Ordner … bleiben liegen (…); ein echter Lauf räumt
  sie auf.` Stille wäre die nächste Halbwahrheit.

### Nicht geändert
- Schwellen (24 h leer / 72 h voll), Behalten-Marker, Regel für lebende und fremde Läufe; `--check`
  kehrte schon vorher zurück und fasst weiterhin nichts an. Version `1.4.45`.

### Tests
- **7 neue Kern-Tests** (`TestInfoModesDoNotPrune`), inkl. Gegenprobe, dass ein echter Lauf weiterhin
  aufräumt.
- **482** Kern-Tests, **1095** Prüfungen bei jedem Push
  (Lint 512 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 482), macOS-Leg **496**.

## [1.4.44] — 2026-12-27

### Behoben (Produktcode)
- **Ein unlesbarer `.in_use.json` wurde wie „kein Lauf“ behandelt.** `prune_stale_run_dirs()` kannte
  den Zustand `unreadable` nicht und fiel auf das Alter zurück: ein 100 h alter Ordner mit kaputtem
  Marker wurde samt Projektkopie gelöscht, obwohl dort womöglich noch gearbeitet wird (0-Byte-Platzhalter
  auf einem Netzlaufwerk, fremde Schreibweise, von Hand editierte Datei).
- **Fix:** `unreadable` bleibt liegen und wird begründet (`… ist unlesbar — bleibt liegen, bitte selbst
  prüfen: <Pfad>`). Ein **lesbarer** toter Marker räumt weiterhin auf.
- **Der Lösch-Hinweis nannte ein Muster, das laufende Läufe trifft.** `rm -rf <work>/run_*` löschte in
  derselben Arbeitswurzel auch den Ordner eines **laufenden** oder **fremden** Laufs. **Fix:** der
  Hinweis nennt die konkreten Pfade, zitiert sie (`shlex.quote`; Windows: Anführungszeichen) und zählt,
  was nicht genannt wird (`+N weitere aus der Liste`) — plus ein Satz, der vom Muster abrät.
- **Eine kaputte Behalt-Marke wurde als `--keep-work` ausgegeben.** Sie bleibt zwar korrekt liegen
  (v1.4.43), aber die Meldung behauptete einen Grund, den Game Sight nie gelesen hat. **Fix:** eigene
  Zeile `Bei N Lauf-Ordnern ist die Behalt-Marke unlesbar (…) — sie bleiben liegen, bitte selbst prüfen`.

### Nicht geändert
- Schwellen (24 h leer / 72 h voll), `--keep-work`, das Aufräumen von Rest-Ordnern ohne lesbaren Marker.
  Ein unlesbarer Marker bleibt bewusst liegen, bis ihn jemand ansieht. Version `1.4.44`.

### Tests
- **8 neue Kern-Tests** (`TestUnreadableMarkersAreHonest`), inkl. Gegenprobe, dass ein lesbarer toter
  Marker weiterhin aufgeräumt wird.
- **475** Kern-Tests, **1081** Prüfungen bei jedem Push
  (Lint 505 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 475), macOS-Leg **489**.

## [1.4.43] — 2026-12-27

### Behoben (Produktcode)
- **Der Aufräumer löschte `--keep-work`-Ordner.** `--keep-work` entfernte den `.in_use.json`-Marker
  (v1.4.42), sodass `prune_stale_run_dirs()` den Ordner nach 72 h als Rest ansah und löschte —
  obwohl der Nutzer ihn ausdrücklich behalten wollte.
- **Fix:** `--keep-work` schreibt `.keep_work.json`; `run_dir_kept()` liefert `kept`/`none`/
  `unreadable` (im Zweifel behalten). Der Aufräumer lässt solche Ordner liegen — unabhängig von Alter
  und Rechner — und nennt sie beim Start samt Aufräum-Hinweis (`rm -rf <work>/run_*`).

### Nicht geändert
- Schwellen (24 h/72 h), `--keep-work` selbst, das Löschen von Rest-Ordnern ohne Marker.
  Behaltene Ordner werden nie automatisch entfernt — das ist die Zusage des Schalters. Version `1.4.43`.

### Tests
- **8 neue Kern-Tests** (`TestKeepWorkIsRespected`).
- **467** Kern-Tests, **1065** Prüfungen bei jedem Push
  (Lint 497 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 467), macOS-Leg **481**.

## [1.4.42] — 2026-12-27

### Behoben (Produktcode)
- **Der Aufräumer kannte nur das Alter.** `prune_stale_run_dirs()` entschied über die mtime des
  Ordners selbst; ein Lauf schreibt aber tief innen weiter (`isolated_copy/…`). Zusammen mit der Uhr
  eines anderen Rechners (Netzlaufwerk) konnte so die Projektkopie eines **laufenden** Laufs gelöscht
  werden.
- **Fix:** jeder echte Lauf schreibt `.in_use.json` (PID, Host, `pid_start`, Startzeit) und entfernt
  ihn am Ende; `run_dir_in_use()` liefert `live`/`foreign`/`stale`/`none`/`unreadable`. `live` bleibt
  liegen (mit Begründung im Log), `foreign` wird nie angefasst (Regel aus v1.4.41).
- **Alter zählt jetzt ab der jüngsten mtime im Baum** (gedeckelt auf 5000 Einträge): frischer Inhalt
  tief innen schützt den Ordner.
- `--keep-work` behält den Ordner **ohne** Marker zurück, damit er beim nächsten Lauf nicht als
  „läuft noch“ gilt.

### Nicht geändert
- Schwellen (24 h leer / 72 h voll), Auswahl der Ordner (`run_*`), `--keep-work`. Ordner einer
  älteren Version ohne Marker werden weiterhin nach Alter aufgeräumt. Version `1.4.42`.

### Tests
- **9 neue Kern-Tests** (`TestPruneRespectsRunningRuns`); der bestehende Helper
  `TestStaleRunDirCleanup._mk` setzt jetzt auch die mtime der Inhalte (realistischer Rest-Ordner).
- **459** Kern-Tests, **1049** Prüfungen bei jedem Push
  (Lint 489 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 459), macOS-Leg **473**.

## [1.4.41] — 2026-12-27

### Behoben (Produktcode)
- **Die Sperre kannte den Host, verglich ihn aber nie.** Auf einem Netzlaufwerk wurde die Sperre
  eines anderen Rechners übernommen, sobald deren PID lokal nicht existierte — zwei Rechner schreiben
  dann in dieselben `shots/` und `report.json`. Umgekehrt blockierte eine fremde Sperre mit zufällig
  lebender lokaler PID mit irreführender Meldung.
- **Fix:** zentrale Beurteilung `lock_usage()` (`free`/`busy`/`foreign`/`stale`/`unreadable`); eine
  fremde Sperre wird **nie** automatisch übernommen und die Meldung nennt Grund und Auswege
  (`rm …`, `--allow-parallel`, anderes `--out`). `--check` nutzt dieselbe Beurteilung.
- **Windows-PID-Prüfung war eine Teilstring-Suche** (`1234` galt als lebend, wenn `12345` in der
  Taskliste stand). Jetzt feldweise Auswertung von `tasklist /FO CSV /NH` mit exaktem Vergleich.
- **Wiederverwendete PID erbte die Sperre.** Die Sperre speichert jetzt `pid_start`
  (Startzeit-Ticks) und `_same_process()` erkennt „PID lebt, ist aber ein anderer Prozess“.

### Nicht geändert
- Sperr-Semantik und Exit-Code 4, `--allow-parallel`, das Warte-Verhalten des Cache-Locks.
  Eine fremde Sperre kann nur noch **bewusst** entfernt werden — auf einem Netzlaufwerk ist das die
  einzige ehrliche Option. Version `1.4.41`.

### Tests
- **12 neue Kern-Tests** (`TestRunLockHonesty`), zwei alte Fixtures auf den echten Host umgestellt.
- **450** Kern-Tests, **1031** Prüfungen bei jedem Push
  (Lint 480 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 450), macOS-Leg **464**.

## [1.4.40] — 2026-12-27

### Behoben (Produktcode)
- **Der Notfallort war ein nacktes `mkdtemp()`.** Schlug es fehl (kein Platz im Temp, read-only
  gemountet), starb `main()` mit einem Traceback statt mit einem Bericht.
- **Fix:** `emergency_out_dir(prefer_near=…)` sucht in drei Stufen (System-Temp → neben `--out` →
  cwd), prüft jeden Ort mit einer Probedatei und gibt `None` zurück, wenn keiner beschreibbar ist —
  dann meldet Game Sight das im Klartext (rc 2, kein Traceback).
- **Das JSON nannte einen Ausweichort wie einen normalen.** Neu `out_dir_is_fallback`,
  `out_dir_temporary` und `report_md`; der Notfall-`report.json` markiert sich mit
  `best_effort_report: true`, das Markdown warnt bei flüchtigen Orten. Beim unbrauchbaren
  `--work-dir` steht `out_dir_is_fallback: false`, weil der Bericht dort im gewünschten `--out` liegt.

### Nicht geändert
- Ein Notfallbericht wird weiterhin **nicht** aufgeräumt (er ist das Ergebnis, kein Rest) — er wird
  nur als flüchtig gekennzeichnet, wenn er im Temp-Verzeichnis liegt. Version `1.4.40`.

### Tests
- **9 neue Kern-Tests** (`TestEmergencyReportLocation`).
- **438** Kern-Tests, **1007** Prüfungen bei jedem Push
  (Lint 468 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 438), macOS-Leg **452**.

## [1.4.39] — 2026-12-27

### Behoben (Produktcode)
- **`--dry-run` und `--list-projects` hinterließen Gerüst.** Nach einem Dry-Run auf ein lokales
  Projekt blieben ein leerer Arbeitsordner und ein leerer Ausgabeordner samt `logs/` zurück, obwohl
  kein Bericht entsteht; `--list-projects` legte ebenfalls einen Arbeitsordner an. Zusätzlich legte
  `main()` einen Lauf-Ordner an, den der Dry-Run selbst noch einmal anlegte (bei Sekundenwechsel
  blieb einer liegen).
- **Fix:** `prepare_out_dir(..., create=False)` prüft ohne anzulegen; die Ordnerwahl läuft im
  Auskunfts-Modus (`work_root_choice(create=False)`); `main()` legt den Lauf-Ordner erst für den
  echten Lauf an. `--repo`/`--zip` legen weiterhin an, was sie zum Prüfen brauchen, und räumen es weg.

### Nicht geändert
- Prüfschärfe (Pfad ist keine Datei, Schreibbarkeit per Probedatei), Schwellen, Exit-Codes,
  JSON-Vertrag. Der echte Lauf legt Arbeits- und Ausgabeordner unverändert an. Version `1.4.39`.

### Tests
- **6 neue Kern-Tests** (`TestAuskunftLeavesNothing`) und **3 geschärfte** (`--out`/`--work-dir`
  werden akzeptiert, aber nicht angelegt; `--keep-work` am echten Lauf geprüft).
- **429** Kern-Tests, **989** Prüfungen bei jedem Push
  (Lint 459 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 429), macOS-Leg **443**.

## [1.4.38] — 2026-12-27

### Behoben (Produktcode)
- **`--check` legte Ordner an, obwohl es eine Auskunft sein soll.** Die Zeile `Festplatte (work-dir)`
  und `work_base_for_inspection()` riefen `safe_work_root()` (mit `mkdir(parents=True)`);
  `godot_cache_dir(..., create=False)` erzeugte bei Platzmangel sogar einen `mkdtemp()`-Ordner.
  Nachgewiesen mit `GAME_SIGHT_WORK_DIR=/tmp/…/neu`: nach `--check` existierte `/tmp/…/neu`.
- **Fix:** Auskunfts-Modus `create=False` (kein `mkdir`, kein `mkdtemp`), Schreibtest über eine
  Probedatei im nächsten **vorhandenen** Ordner (`nearest_existing_dir()`), geplante Ordner werden
  als „wird beim Lauf angelegt (--check legt nichts an)“ gekennzeichnet.
- **Falsches „FEHLT“ bei noch nicht existierenden Ordnern:** `Festplatte (work-dir)` meldete
  `[Errno 2] No such file or directory` und `Godot-Download-Ziel` `nicht prüfbar` — jetzt wird der
  Platz des nächsten vorhandenen Ordners gemessen.
- **Ein Not-Arbeitsordner blieb liegen.** Neu `cleanup_temp_work_root()`: `game_sight_fb_…` wird am
  Laufende entfernt (nur `--keep-work` behält ihn), und der Hinweis im Bericht sagt das.
- **`--out` innerhalb des Projekts wird benannt:** „Der Ausgabeordner `…` liegt **innerhalb** des
  Projekts und zählt absichtlich nicht mit — die Bilder und Berichte darin sind neue Dateien.“

### Nicht geändert
- Schwellen (2 GB / 3 GB / 1,2 GB), Exit-Codes und JSON-Vertrag. `--check` prüft die Schreibbarkeit
  weiterhin echt — mit einer Probedatei, die sofort gelöscht wird. Version `1.4.38`.

### Tests
- **12 neue Kern-Tests** (`TestCheckIsReadOnly`, `TestTempWorkRootCleanup`,
  `TestOutputInsideProjectNote`).
- **423** Kern-Tests, **977** Prüfungen bei jedem Push
  (Lint 453 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 423), macOS-Leg **437**.

## [1.4.37] — 2026-12-27

### Behoben (Produktcode)
- **Die Wahl des Arbeitsordners schwieg.** `safe_work_root()` bevorzugte Kandidaten mit >= 2 GB frei;
  erreichte keiner die Schwelle, gab sie den zu kleinen Ordner kommentarlos zurück, und ohne
  nutzbaren Kandidaten einen `mkdtemp()`-Ordner, der in keinem Bericht auftauchte. Reproduziert mit
  `shutil.disk_usage` = 0,4 GB: `/var/tmp/game_sight_work` wurde gewählt, ohne Warnung, ohne
  `--check`-Zeile; ein späteres „No space left on device“ hatte keine sichtbare Ursache.
- **Fix:** `work_root_choice()` liefert Pfad **und** Begründung (`explicit`/`default`,
  `explicit_small`, `low_space`, `temp_fallback`); `work_root_note()` formuliert daraus den
  Klartext-Satz (Pfad, freier Platz, was dort landet, Abhilfe `--work-dir`, bei `temp_fallback`
  auch „wird NICHT aufgeräumt“). Lauf: `WARNUNG:` + Eintrag in `warnings`/`details.work_dir_info`;
  Dry-Run: Eintrag unter `problems`; `--check`: neue Zeile `Arbeitsordner`.
- **Nebenbei:** der Web-Modus schreibt jetzt `work_base` in den Bericht (vorher `null`, wenn kein
  Browser/keine `index.html` gefunden wurde).

### Nicht geändert
- Ein ausdrücklich gewählter `--work-dir` wird weiterhin **nicht** ersetzt — nur benannt, wenn er
  knapp ist. Schwellen, Exit-Codes und JSON-Vertrag bleiben; `source_info`/`details` wachsen nur um
  `work_dir_info`. Version `1.4.37`.

### Tests
- **8 neue Kern-Tests (`TestWorkRootHonesty`)**: zu kleiner Default-Kandidat wird gemeldet · genug
  Platz bleibt still · kleiner `--work-dir` bleibt erhalten und wird benannt · `temp_fallback`
  nennt den Ordner · unbrauchbarer `--work-dir` wirft weiter (`WorkDirUnusable`) · `--check`-Zeile
  mit Pfad und GB · Dry-Run-Warnung in `problems` · Web-Bericht mit Warnung und `work_base`.
- **411** Kern-Tests, **953** Prüfungen bei jedem Push
  (Lint 441 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 411), macOS-Leg **425**.

## [1.4.36] — 2026-12-27

### Behoben (Produktcode)
- **Der Bericht behauptete „Original unverändert“, ohne je zu prüfen.** `prepare_source()` setzte
  `original_untouched` für `--project`, für die Auto-Erkennung und für Zip/Repo **fest auf `True`**.
  Markdown-Bericht und `galerie.html` schrieben daraus „Dein Originalprojekt wurde **nicht**
  verändert“ — auch dann, wenn der Lauf hineingeschrieben hatte (`--work-dir` im Projektordner,
  `--out` im Spiel) oder ein fremder Prozess während des Laufs.
- **Fix:** `original_tree_fingerprint()` (SHA-256 über sortierte `(Pfad, Größe, mtime_ns)`, ohne `.git`
  und ohne den eigenen `--out`-Ordner, Obergrenze 200 000 Dateien) wird **vor** dem Kopieren und
  **nach** dem Lauf gemessen; `verify_original_untouched()` setzt `original_untouched` aus dem
  Vergleich und warnt bei Abweichung („Achtung: … hat sich **während** des Laufs geändert
  (1 -> 2 Dateien)“), inklusive Hinweis, wenn der Arbeitsordner im Projekt liegt.
- **Ehrliche Zustände statt einer Zusage:** „geprüft: Fingerabdruck … identisch — N Datei(en), X MB“ ·
  „Achtung: geändert“ · „kein Fingerabdruck-Vergleich möglich“. Für `--repo`/`--zip` entfällt die
  Aussage ganz; der `--dry-run` misst jetzt ebenfalls statt zu behaupten.

### Grenze (offen)
- Der Fingerabdruck ist **metadatenbasiert** (Pfad, Größe, mtime) und überspringt `.git`; eine
  Änderung mit identischer Größe *und* identischem Zeitstempel bliebe unsichtbar. Ein Byte-Vergleich
  des ganzen Baums wäre bei großen Projekten um ein Vielfaches teurer — bewusst nicht gemacht.

### Tests
- **10 neue Kern-Tests (`TestOriginalUntouchedProof`)**: unverändert ohne Warnung · hinzugefügte
  Datei während des Laufs → `Achtung` und `original_untouched=False` · `--out` zählt nicht ·
  leerer Ordner zählt nicht · Arbeitsordner im Projekt als Ursache · ohne Fingerabdruck „kein
  Vergleich möglich“ · Repo-Quelle ohne Aussage · Dry-Run mit gemessenen vor/nach-Fingerabdrücken.
- **403** Kern-Tests, **937** Prüfungen bei jedem Push
  (Lint 433 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 403), macOS-Leg **417**.

### Nicht geändert
- Bedienung, Exit-Codes und JSON-Vertrag unverändert; `source_info` bekommt nur die Felder
  `original_fingerprint_before`/`_after`, `original_change_hint`. Version `1.4.36`.

## [1.4.35] — 2026-12-27

### Behoben (Produktcode)
- **`--check` behauptete eine Prüfsummen-Prüfung, die nie stattfand.** Die Zeile `Godot im Cache`
  prüfte nur die **Existenz** von `.verified_sha512.json`. Stand darin
  `"checksum": "unverified:keine Prüfsumme in SHA512-SUMS.txt"` (der Normalfall, wenn die
  Prüfsummenliste nicht erreichbar war), meldete der Health-Check dennoch `(SHA-512 verifiziert)`.
- **Fix:** `cached_binary_integrity()` liest den Nachweis und liefert vier ehrliche Zustände
  (`SHA-512 verifiziert`, `SHA-512 NICHT verifiziert (<Grund>)`, `ohne Prüfsummen-Nachweis`,
  `Prüfsummen-Nachweis unlesbar (<Fehler>)`); `--check` gibt genau das aus.
- **Der Ausweich-Cache schwieg.** Ohne Kandidaten mit >= 1,2 GB freiem Platz legte
  `ensure_godot_binary()` still einen `mkdtemp()`-Ordner an — der Download landete dann womöglich im
  kleinen RAM-`tmpfs`, ohne Warnung und ohne `--check`-Zeile.
- **Fix:** gemeinsame Wahl `godot_cache_dir()` mit Kennzeichnung „Ausweichordner“, laute Warnung im
  Lauf (Pfad, Grund, Abhilfe `--work-dir`) und neue `--check`-Zeile `Godot-Download-Ziel` mit Pfad und
  freiem Platz bzw. `FEHLT` samt Ausweichordner. Die Zeile legt nichts an.

### Tests
- **9 neue Kern-Tests (`TestCacheIntegrityHonesty`)**: unverifizierter Nachweis wird als nicht
  verifiziert angezeigt, verifizierter als verifiziert, fehlender/kaputter Nachweis benannt ·
  `cached_binary_integrity()` für alle Zustände · `godot_cache_dir()` mit/ohne Platz ·
  `--check`-Zeile nennt Pfad und GB bzw. warnt mit `--work-dir`-Hinweis.
- **393** Kern-Tests, **917** Prüfungen bei jedem Push
  (Lint 423 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 393), macOS-Leg **407**.

### Nicht geändert
- Bedienung unverändert; ein tatsächlich verifizierter Cache wird weiter genutzt, ein unverifizierter
  ebenfalls (er ist nutzbar) — nur die Aussage darüber stimmt jetzt. Version `1.4.35`.

## [1.4.34] — 2026-12-27

### Behoben (Produktcode)
- **`--check` meldete jede Import-Panne als „nicht installiert“.** Die Zeilen `Pillow` und
  `Playwright` fingen **jede** Ausnahme mit demselben Text ab. Ein installiertes, aber defektes
  Pillow (`ImportError: libjpeg.so.62: cannot open shared object file`) wurde damit als „nicht
  installiert“ ausgegeben — der Rat, es zu installieren, führt nie zum Ziel, weil die echte Ursache
  nie genannt wird.
- **Fix:** `diagnose_module()` unterscheidet jetzt drei Fälle — fehlt (Modul selbst nicht da) ·
  unvollständig (fehlende Abhängigkeit, mit Namen) · installiert aber defekt (Typ + Meldung, plus
  Hinweis, die Ursache zu beheben statt neu zu installieren). Gilt für Pillow und Playwright.
- **Die Begründung für ein fehlendes Kontaktblatt fehlte im Bericht.** `BERICHT_FUER_AGENTEN.md`
  verweist auf „siehe Begründung unter Fehler/Hinweise“, die Begründung
  (`Pillow nicht verfügbar oder fehlgeschlagen …`) ging aber nur über `log()` an die Konsole — im
  JSON-Modus nach stderr. `report.json`, `galerie.html` und der Markdown-Bericht enthielten nichts.
- **Fix:** `make_contact_sheets()` nimmt ein optionales `problems`-Ziel, `write_reports()` übernimmt
  diese Gründe in `warnings` (JSON, Galerie, Markdown, Konsole). Der Verweis im Bericht stimmt damit.

### Tests
- **7 neue Kern-Tests (`TestToolDiagnosisHonesty`)**: kaputtes Pillow → „defekt“ mit `libjpeg.so.62`
  (und gerade **nicht** „nicht installiert“) · fehlendes Pillow → „nicht installiert“ ·
  unvollständiges → nennt die fehlende Abhängigkeit · kaputtes Playwright → „defekt“ ·
  `diagnose_module` direkt für alle Fälle · ohne Pillow steht die Begründung in `report.json` **und**
  im Markdown · mit Pillow entsteht ein Blatt ohne erfundene Warnung.
- **384** Kern-Tests, **899** Prüfungen bei jedem Push
  (Lint 414 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 384), macOS-Leg **398**.

### Nicht geändert
- Bedienung unverändert; das Verhalten ohne Pillow (Godot-Fallback, sonst Einzelbilder) bleibt, nur
  die Begründung ist jetzt auch maschinenlesbar. Version `1.4.34`.

## [1.4.33] — 2026-12-27

### Behoben (Produktcode)
- **Ein Ordner als `--godot-bin` galt als brauchbare Binary.** Geprüft wurde nur
  `Path(explicit).exists()`. Ein **Ordner** oder eine Datei ohne x-Bit kam damit bis in den
  Startversuch durch; der Lauf brach mit einem nackten `[Errno 13] Permission denied: '/tmp/…'` ab,
  ohne den Schalter zu nennen. `--dry-run` hatte vorher **kein Problem** gemeldet.
- **Ein nicht vorhandenes `GODOT_BIN` wurde komplett ignoriert.** Geprüft wurde nur `--godot-bin`;
  ein `GODOT_BIN=/tippfehler` fiel ohne Meldung durch und Game Sight nahm die Binary aus
  PATH/Cache/**Download** — inklusive ~90 MB Netzverkehr für eine nie gewünschte Version.
- **Der Dry-Run behauptete das Gegenteil:** `bool(os.environ.get("GODOT_BIN"))` zählte als
  „Godot ist vorhanden“, auch wenn der Pfad ins Leere zeigte; der Download-Hinweis entfiel.
- **Fix:** `explicit_godot_problem()` (vorhanden / kein Ordner / x-Bit) und
  `explicit_godot_binary()` → (Pfad, Quelle, Problem) für `--godot-bin` **und** `GODOT_BIN`.
  Der Lauf bricht vor dem Start mit **Exit-Code 2** und klarer Meldung ab, `--dry-run` meldet das
  Problem samt `Exit-Code 2` und nennt den Ausweg (ohne den Schalter lädt Game Sight die passende
  Version selbst), `--check` bekommt die Zeile `Godot (ausdrücklich)` — nur wenn eine Quelle
  gesetzt ist, also nie erfunden.

### Tests
- **9 neue Kern-Tests (`TestExplicitGodotBinary`)**: Dry-Run meldet fehlendes `GODOT_BIN`, Ordner und
  fehlendes x-Bit · brauchbare Binary ist kein Problem · Lauf bricht mit klarer Meldung statt
  `Permission denied` ab · `GODOT_BIN` bricht sichtbar ab · `--check` meldet kaputt/brauchbar und
  erfindet ohne Quelle keine Zeile.
- **Zahlen ehrlich nachgezogen:** die Windows-Matrix überspringt **25** POSIX-Tests (gemessen im
  Windows-Lauf `53044993266`: `Ran 377 tests … OK (skipped=25)`). In README/QA stand seit v1.4.32
  noch die alte Zahl 16 — die erste Schätzung dieses Releases (23) war ebenfalls falsch und wurde
  gegen den echten Lauf korrigiert.
- **377** Kern-Tests, **885** Prüfungen bei jedem Push
  (Lint 407 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 377), macOS-Leg **391**.

### Nicht geändert
- Bedienung unverändert; `--godot-bin` (gültig) und der automatische Download-Pfad bleiben gleich.
  Version `1.4.33`.

## [1.4.32] — 2026-12-27

### Behoben (Produktcode)
- **Ein unbrauchbares `--chrome` wurde still durch einen anderen Browser ersetzt.**
  `find_chromium_binary(explicit)` behandelte den angegebenen Pfad nur als ersten **Kandidaten**:
  war er unbrauchbar (Tippfehler, Ordner, kein x-Bit), lief die Suche weiter und Game Sight nahm einen
  anderen Browser — typischerweise den aus `CHROME_PATH`. Der angegebene Pfad tauchte in keiner
  Meldung auf; im Playwright-Pfad gab es zusätzlich einen stillen Zweitversuch mit einer anderen
  Binary. Reproduziert: `--chrome /tmp/gibtsnicht` + `CHROME_PATH=/tmp/fakechrome` → Hinweis
  `Browser für Web-Modus: /tmp/fakechrome`, kein Wort über `gibtsnicht`.
- **`--check` ignorierte `--chrome` vollständig:** die Zeile `Chromium/Chrome` fragte immer die
  Umgebung ab, ein unbrauchbares `--chrome` kam in der Ausgabe nicht vor.
- **Ein `--token-env` mit Tippfehler fiel still auf `$GH_TOKEN` zurück.** Die Auflösung
  `os.environ.get(args.token_env or "GITHUB_TOKEN") or os.environ.get("GH_TOKEN")` nahm bei leerer
  Variable den Fallback — beim privaten Repo also womöglich das **falsche Konto** — oder klonte anonym.
  Übrig blieb nur `Repository not found`, ohne Hinweis auf den Namensfehler.
- **Fix (`--chrome`):** neuer `explicit_chrome_problem()` (nicht vorhanden / Ordner / kein x-Bit).
  Im Lauf Abbruch **vor** dem Rendering mit **Exit-Code 2**; im `--dry-run` steht das Problem samt
  `Exit-Code 2` in `problems`, ein vorhandener Ersatzbrowser wird nur noch **benannt**
  (`Ohne --chrome würde Game Sight … nutzen`); der stille Playwright-Zweitversuch entfällt, wenn
  `--chrome` gesetzt war.
- **Fix (`--check`):** `Chromium/Chrome` prüft das angegebene `--chrome` (FEHLT + Exit-Code 2); neue
  Zeile `GitHub-Token (--token-env)`, die nur bei ausdrücklich genanntem `--token-env` erscheint und
  **nie** den Token-Inhalt ausgibt.
- **Fix (`--token-env`):** `resolve_github_token()` liefert (Token, Quelle) und warnt sichtbar, wenn die
  genannte Variable leer ist — mit dem Namen der Variable, dem Hinweis auf `$GH_TOKEN` (falsches
  Konto möglich) bzw. auf anonymen Zugriff. Die Klon-Zeile nennt die Quelle (`Token: $GH_TOKEN
  (Fallback)`), nie den Wert. Ohne `--token-env` bleibt alles wie bisher.

### Tests
- **12 neue Kern-Tests (`TestExplicitFlagsNotIgnored`)**: Dry-Run meldet fehlendes `--chrome` inkl.
  Exit-Code 2 · Ersatzbrowser wird benannt statt still benutzt · gültige Binary ist kein Problem ·
  `--check` erkennt fehlende Datei und fehlendes x-Bit, akzeptiert `/bin/sh` · echter Lauf bricht mit
  rc 2 **vor** dem ersten Screenshot ab · `--token-env`-Tippfehler warnt mit und ohne `$GH_TOKEN` ·
  ohne `--token-env` keine Warnung · `--check`-Zeile für Token fehlt/gesetzt, Inhalt nie ausgegeben.
- **Vom ersten CI-Lauf selbst gefunden:** die Skip-Hilfe der neuen Testklasse baute
  `unittest.SkipTest` nur zusammen, ohne es zu werfen (`raise` fehlte). Auf Linux (POSIX) fiel das
  nicht auf, auf dem Windows-Runner liefen die beiden `/bin/sh`-Tests deshalb wirklich an und wurden
  rot (Lauf `53040077212`, 2 Fehler, 20 statt 18 Skips). Behoben und zusätzlich direkt gegen
  `os.name == "nt"` geprüft.
- **368** Kern-Tests, **867** Prüfungen bei jedem Push
  (Lint 398 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 368), macOS-Leg **382**.

### Nicht geändert
- Bedienung unverändert; `--token-env` hat weiterhin den Default `GITHUB_TOKEN` (jetzt nur noch
  unterscheidbar von einer ausdrücklichen Angabe). Version `1.4.32`.

## [1.4.31] — 2026-12-27

### Behoben (Produktcode)
- **Ein unbrauchbarer `--work-dir` wurde still durch einen erfundenen Temp-Ordner ersetzt.**
  Derselbe Fehlertyp wie in v1.4.30, eine Ebene höher: `safe_work_root()` legte bei einem
  unbrauchbaren `--work-dir` (z. B. einer **Datei**) still `/tmp/game_sight_fb_*` an und führte den
  **kompletten Lauf** dort aus — Godot-Download (~90 MB), Projektkopie und C#-Build landeten also auf
  einem anderen Laufwerk als gewünscht, ohne eine einzige Warnung. Besonders schädlich für den
  dokumentierten Zweck von `--work-dir`: dem Ausweichen vom kleinen RAM-`tmpfs` auf ein großes
  Laufwerk — das Gegenteil passierte.
- **`--check` bestätigte den falschen Ordner als OK:** die Zeilen `Festplatte (work-dir)` und
  `work-dir beschreibbar` liefen durch denselben Fallback und meldeten **zwei verschiedene**
  erfundene `/tmp/game_sight_fb_*`-Pfade als OK; jeder Aufruf hinterließ zwei leere Temp-Ordner.
- **Fix (Lauf):** `safe_work_root()` wirft für einen **ausdrücklich** gewünschten Ordner
  (`--work-dir` oder `GAME_SIGHT_WORK_DIR`) jetzt `WorkDirUnusable`, statt still auszuweichen. `main()`
  bricht mit **Exit-Code 2** ab („Es wird KEIN Lauf gestartet — kein Screenshot, kein Download“) und
  schreibt den Notfallbericht in den nutzbaren Ausgabeordner. Nur die plattformbewussten
  Default-Kandidaten dürfen weiterhin automatisch durchfallen.
- **Fix (`--check`):** beide Zeilen prüfen den angeforderten Ordner selbst und melden
  `ist eine Datei, kein Ordner -> ein Lauf würde mit Exit-Code 2 abbrechen` bzw. den konkreten
  Schreibfehler. Reine Anzeige-Zeilen (`Godot-Demos`, `Godot im Cache`) nutzen den Default-Kandidaten,
  statt zu werfen; erfundene Temp-Ordner entstehen nicht mehr.
- **Fix (Bericht):** `write_emergency_report()` gilt jetzt für beide Pflicht-Ordner (Titel, Flag,
  Beispielpfad, zuständige `--check`-Zeile als Parameter) und schreibt bei einem Arbeitsordner-Fehler
  `requested_work_dir` in `report.json`.

### Tests
- **7 neue Kern-Tests (`TestWorkDirHonesty`)**: `--check` erkennt Datei und nicht beschreibbares
  Elternverzeichnis (inkl. „Exit-Code 2“) · kein `game_sight_fb_*`-Pfad mehr in der Ausgabe · Lauf
  bricht mit rc=2 ab und nennt `requested_work_dir` im JSON · Bericht nennt den angeforderten Pfad
  und die zuständige `--check`-Zeile · `GAME_SIGHT_WORK_DIR` als Datei bricht ebenfalls ab · ein
  gültiger Arbeitsordner funktioniert unverändert.
- **356** Kern-Tests, **843** Prüfungen bei jedem Push
  (Lint 386 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 356), macOS-Leg **370**.

### Nicht geändert
- Bedienung unverändert; jeder bisher gültige Aufruf funktioniert gleich. Version `1.4.31`.

## [1.4.30] — 2026-12-27

### Behoben (Produktcode)
- **Ein unbrauchbarer `--out` wurde still umgebogen.** War `--out` eine **Datei** oder ein nicht
  beschreibbarer Ort, legte Game Sight stattdessen `./game_sight_out` im **aktuellen Verzeichnis** an
  und führte den **kompletten Lauf** dort aus (inklusive Godot-Download). Das Ergebnis stand dann im
  Zweifel mitten im Git-Repo des Nutzers, während `--out` ins Leere zeigte — und niemand erfuhr,
  dass umgeleitet wurde.
- **`--check` hat genau das nicht gemeldet:** die Komponente `Ausgabeordner-Sperre` prüfte nur die
  Sperrdatei und meldete einen Pfad, der eine Datei ist, als „frei" (OK). Die Vorab-Prüfung kündigte
  den Abbruch also an, statt ihn zu verhindern.
- **Fix (Lauf):** `prepare_out_dir()` legt den Ordner an und beweist mit einer Schreibprobe, dass er
  nutzbar ist. Bei Fehlschlag: klare Meldung („Es wird KEIN Lauf gestartet — kein Screenshot, kein
  Download"), **Exit-Code 2**, Notfallbericht in einem temporären Ordner **außerhalb** des
  Wunschpfads, und unter `--json-summary` ein JSON mit `fatal_error`, `requested_out_dir` und `out_dir`.
- **Fix (`--check`):** Nutzbarkeit wird zuerst geprüft — Datei statt Ordner oder nicht beschreibbares
  Elternverzeichnis ergibt **FEHLT** mit Grund und Hinweis auf Exit-Code 2 (der Health-Check bleibt
  bei rc=0, er ist eine Auskunft).
- **Wurzel des Problems, vom CI aufgedeckt:** Der Fix machte sofort drei bestehende Tests rot, weil
  der **Default**-Ausgabeordner auf Linux hart auf `/home/user/game_sight_out` verdrahtet war. Auf
  einem GitHub-Runner (`HOME=/home/runner`, `/home/user` existiert nicht und ist nicht anlegbar) griff
  vorher exakt der stille Ausweichpfad — deshalb fiel es nie auf. `default_out_dir()` folgt jetzt der
  Regel des Arbeitsordners: `/home/user/game_sight_out`, **wenn `/home/user` existiert**, sonst
  `~/game_sight_out` (Arena unverändert, `--help` und README angepasst).
- **6 neue Kern-Tests** prüfen beide Seiten: die Vorab-Prüfung erkennt
  Datei und Rechteproblem, der Lauf bricht mit rc=2 ab, **ohne** das cwd zu verschmutzen, der
  Notfallbericht liegt außerhalb des Wunschpfads, ein gültiger Ordner funktioniert weiterhin, und
  der Default-Ordner fällt ohne `/home/user` korrekt auf `$HOME` zurück.
  (`TestOutputDirHonesty` + `TestPlatformDefaults`.)

### Nicht geändert
- Bedienung unverändert. **349** Kern-Tests, **829** Prüfungen bei jedem Push
  (Lint 379 + Godot 52 + Kompatibilität 23 + Web 20 + C# 6 + Windows 349).

## [1.4.29] — 2026-12-27

### Behoben (Sicherheit, Produktcode)
- **Zugangsdaten aus einer Quell-URL landeten unmaskiert in den Ausgaben.** `--repo
  https://user:TOKEN@github.com/…` legte die **rohe** URL in `src_info["repo_url"]`. Von dort ging
  sie in `--json-summary` (**stdout**), in `report.json`, in `BERICHT_FUER_AGENTEN.md` und in den
  `--repo`-Hinweis zur Reproduktion. `log()` entschärfte seit v1.4.11 alle Logzeilen, aber die
  strukturierten Ausgaben (und die direkten Menschen-Ausgaben) liefen daran vorbei — ein Agent, der
  die Kurzfassung in seinen Kontext kopiert, hätte das Token mitgeschickt.
- **Zweiter Pfad im ZIP-Modus:** bei `--zip https://user:TOKEN@host/x.zip` stand die rohe URL in der
  Ausnahmemeldung („Download fehlgeschlagen für …"), die über die ungeschützte direkte Ausgabe ging.
  Gefunden hat das der neue Test, nicht der Blick auf den Code.
- **Fix:** `strip_url_credentials()` entfernt `user:pass@` **vollständig** (die alte Maskierung
  `user:***@` verrät den Nutzernamen und ist als Reproduktions-Hinweis unbrauchbar), `_json_text()`
  entschärft jede JSON-Konsolenausgabe, `_human()` entschärft direkte Ausgaben, und
  `sanitize_report_input()` reinigt die Quellfelder als zweite Verteidigungslinie. `src_info` hält
  nur noch die entschärfte Adresse.
- **5 neue Kern-Tests (`TestCredentialLeaks`)** prüfen Token-URL beim Repo- und beim ZIP-Modus
  (stdout **und** stderr), die Helfer selbst und den Bericht-Sanitizer.

### Nicht geändert
- Bedienung unverändert. **343** Kern-Tests, **817** Prüfungen bei jedem Push.

## [1.4.28] — 2026-12-27

### Behoben (Produktcode)
- **`--json-check` und `--json-summary` lieferten kein parsebares JSON.** Beide Modi schrieben die
  Menschen-Ausgabe (Health-Check-Tabelle, Dry-Run-Zeilen, Logs, Agenten-Anleitung) auf **stdout**
  und das JSON hinterher. Die in README und QA-Bericht dokumentierte Agenten-Kette
  `see_game.py --check --json-check | python3 -m json.tool` brach deshalb mit
  *„Expecting value: line 1 column 2"* ab, und `json.loads(stdout)` warf eine Exception — für ein
  Werkzeug, dessen Zweck maschinenlesbare Ausgaben für Agenten sind, ein Kernfehler. Zusätzlich war
  `_GS_ARGS` nur im `--check`-Zweig gesetzt, sodass eine Umschaltung für Läufe gar nicht greifen
  konnte.
- **Fix:** neuer zentraler Ausgabepfad `_human()` — bei `--json-summary`/`--json-check` geht alles
  Menschliche nach **stderr**, stdout gehört dem JSON. `_GS_ARGS` wird sofort in `main()` gesetzt.
  Umgestellt: Health-Check-Tabelle samt Hinweisen, Dry-Run-Zeilen, `--list-projects`-Ausgabe,
  Agenten-Anleitung und `log()`. Ohne JSON-Schalter bleibt alles wie gewohnt auf stdout.
- **5 neue Kern-Tests (`TestJsonContracts`)**: `json.loads(stdout)` funktioniert bei
  `--check --json-check` und `--dry-run --json-summary` **ohne Vorverarbeitung**, die Tabelle steht
  auf stderr, die dokumentierte Shell-Pipeline läuft durch, und die Menschen-Ausgabe ohne
  JSON-Schalter bleibt auf stdout.
- **4 bestehende Tests entschärft:** sie holten das JSON mit `stdout[stdout.index("{"):]` aus dem
  vermischten Strom — genau dieser Hack hat den Fehler jahrelang verdeckt. Sie parsen jetzt strikt.

### Nicht geändert
- Bedienung unverändert (keine neuen Pflichtparameter). **338** Kern-Tests, **807** Prüfungen bei
  jedem Push.

## [1.4.27] — 2026-12-27

### Behoben (Doku + Tests, kein Produktcode)
- **Drei Zeiger in die Vergangenheit.** Nach dem Zahlen-Fix in v1.4.26 zeigten die *Verweise*
  weiterhin falsch: der QA-Kopf nannte als „geprüfte Anwendung" **v1.4.4** und einen bereits
  gemergten Branch-Namen, der CI-Abschnitt verwies auf „Letzter grüner Lauf: run `52175422297`"
  (ein Lauf von vor zwanzig Versionen), und die Spielarten-Notiz der Ehrlichen Grenzen stand auf
  „(Version 1.4.1)". Wer oben einsteigt, liest zuerst etwas Falsches — und prüft den Rest danach.
- **Korrigiert:** QA-Kopf mit **Stand v1.4.27** ohne Branch-Angabe; der CI-Abschnitt nennt jetzt
  eine **Abfrage** (`gh run list --branch main --limit 3`) statt einer eingefrorenen Run-Nummer
  (die konkreten Läufe dieses Releases stehen weiterhin in Abschnitt 8); Spielarten-Notiz auf
  **Stand v1.4.27**.
- **3 neue Kern-Tests (`TestDocFreshness`)** halten das fest: QA-Kopf nennt die aktuelle Version und
  keinen Branch-Namen, es gibt keine „Letzter grüner Lauf"-Zeile mehr (sondern die Abfrage), und die
  Spielarten-Notiz trägt den aktuellen Stand.

### Nicht geändert
- Produktverhalten unverändert. **333** Kern-Tests, **797** Prüfungen bei jedem Push.

## [1.4.26] — 2026-12-27

### Behoben (Doku + Tests, kein Produktcode)
- **Die eigenen „Ehrlichen Grenzen" waren veraltet und widersprüchlich.** Der Abschnitt nannte für
  macOS und Windows **135/135** Tests — das war der Stand von v1.4.5; die CI fuhr zur selben Zeit
  **325**. Zum Vergleich: derselbe Abschnitt führte das Beenden von Prozessgruppen per
  `taskkill /T` auf Windows als **nicht abgedeckt**, während die CI-Tabelle im selben Dokument den
  echten `taskkill /T`-Timeout-Pfad als geprüft auswies. Ein Dokument, das sich selbst widerspricht,
  entwertet jede andere Zahl darin — auch die korrekten.
- **Korrigiert:** Grenzen-Abschnitt (README und QA-Bericht) nennt jetzt **330/330** für macOS und
  Windows inklusive 16 POSIX-Skips und den `taskkill /T`-Pfad als abgedeckt; die Schnelltest-Zeile
  nennt **330** statt 125 Tests; Kurzfazit, CI-Tabelle und Nachprüf-Befehl sind auf dem Stand von
  **v1.4.26**.
- **5 neue Kern-Tests (`TestDocClaims`)** verhindern den Rückfall: sie zählen die Kern-Suite selbst
  (`unittest`-Loader, keine gepflegte Zahl) und prüfen genau die Stellen, die den **aktuellen** Stand
  beschreiben — Grenzen-Abschnitt, Nachprüf-Befehl, Kurzfazit, CI-Tabelle, Versionsabschnitt. Ein
  Test prüft zusätzlich den Widerspruch selbst: der „Nicht abgedeckt"-Teil darf `taskkill` nicht
  nennen. Historische Abschnitte bleiben unangetastet, dort sind die alten Zahlen richtig.

### Nicht geändert
- Produktverhalten unverändert. **330** Kern-Tests, **791** Prüfungen bei jedem Push.

## [1.4.25] — 2026-12-27

### Behoben (CI, kein Produktcode)
- **Der Wochenlauf konnte seine eigene Ampel blockieren.** Im ersten echten Lauf des neuen
  `macos-weekly.yml` (Lauf `52828239219`, gestartet 19:55:47 UTC) war die Pflichtspur
  `macos-15-intel` nach **~3 Minuten grün** (324/324 Kern-Tests, 2 Skips, 61,1 s; Suite 1+1b
  14/14, 1 Skip) — der **Gesamtstatus des Laufs blieb aber `queued`**, weil der Bonus-Job auf
  `macos-13` nie zugeteilt wurde. Genau das war ja der Grund für den eigenen Wochen-Workflow: die
  Ampel „auf macOS zuletzt grün" soll **sofort** ablesbar sein. Ein Job, der in der Warteschlange
  hängt, hält den Lauf bis zum Timeout (45 min) auf `in progress` und endet dann womöglich als
  `cancelled` — die Ampel wäre jeden Montag eine halbe Stunde lang unlesbar.
- **`macos-13` ist deshalb aus dem Wochenlauf entfernt.** Er bleibt im CI-Workflow auf Abruf
  (`platform-macos`), wo ein Mensch den Lauf beobachtet; im automatischen Wochenlauf läuft **nur**
  die verlässliche Spur. Ein Test hält das fest: genau ein Job, nur `macos-15-intel`, kein
  „darf scheitern"-Job, Timeout ≤ 60 min.
- **1 neuer Kern-Test** dafür (`TestCiWiring.test_weekly_workflow_has_no_queue_bound_bonus_job`).

### Nicht geändert
- Produktverhalten unverändert. **325** Kern-Tests, **781** Prüfungen bei jedem Push.

## [1.4.24] — 2026-12-27

### Geändert (CI, kein Produktcode)
- **Die macOS-Kern-Suite ist jetzt eine Composite Action** (`.github/actions/core-suite`): ein
  einziger Ort für Setup, `compileall`, `ruff`, Health-Check, Kern-Suite, Suite-Gruppen 1 + 1b und
  die Ergebnis-Annotation. Die beiden macOS-Jobs in `ci.yml` sind dadurch nur noch
  `checkout` + `uses: ./.github/actions/core-suite` (vorher: zwei 25-Zeilen-Kopien des gleichen
  Ablaufs, die garantiert irgendwann auseinanderlaufen).
- **Neuer wöchentlicher Workflow `macos-weekly.yml`** (montags 05:17 UTC, zusätzlich per Hand
  startbar). Bisher lief der macOS-Nachweis **nur auf Abruf** — die Ampel „auf macOS zuletzt grün"
  konnte damit unbemerkt wochenalt werden. Jetzt wird sie jede Woche automatisch nachgewiesen:
  primär `macos-15-intel` (hat am 30.12.2026 zuverlässig zugeteilt), `macos-13` als Bonus mit
  `continue-on-error` (dieser Pool hat schon dreimal nicht zugeteilt — das darf die Ampel nicht rot
  machen, der primäre Job genügt als Beleg).
- **Pushes bleiben unbelastet:** die macOS-Jobs in `ci.yml` hängen weiterhin an
  `if: github.event_name == 'workflow_dispatch'`. Ein Push kann also nie an der macOS-Warteschlange
  scheitern.
- **Behoben: die CI-Annotation meldete Grün als Rot.** `tests/ci_annotate.py` suchte `[FAIL]`
  **irgendwo** in einer Zeile — damit zählte auch die Ausgabe des getesteten Programms als
  Fehlschlag: `tests/check_parallel_runs.py` meldet „Projekt fehlt" selbst mit `[FAIL]`-Präfix, und
  diese Ausgabe landet mitten in einer unittest-Zeile. Im Windows-Job von Lauf `52823315178` stand
  deshalb „1 [FAIL]-Zeile", und die Annotation wurde als **`error`** veröffentlicht, obwohl alle
  Tests grün waren — ein Agent hätte einen Fehlschlag gemeldet, den es nie gab. Jetzt zählt nur der
  Zeilenanfang (`[FAIL]`, `[OK]`), so wie `tests/run_tests.py` seine Prüfungen ausgibt. Die
  Zähl-Logik ist als `summarize()` herausgezogen und mit 5 Tests abgesichert.
- **`pyyaml` auch im Windows-Job:** ohne das Paket wurden die Verdrahtungstests dort still
  übersprungen (22 statt 16 Skips) — der Windows-Job hätte weniger geprüft als Linux, ohne dass es
  auffällt.
- **6 neue Kern-Tests (`TestCiWiring`)** prüfen die Verdrahtung selbst, damit die Kapselung nicht
  wieder zerfällt: jeder Workflow parst · beide macOS-Jobs delegieren an *genau* die Action und
  enthalten keinen Inline-Schritt · sie bleiben auf `workflow_dispatch` beschränkt und nennen kein
  `macos-14` · der Wochenplan ist ein echter Wochenplan (Wochentag-Spalte) und die primäre Spur ist
  **nicht** „darf scheitern" · jeder in der Action genannte Repo-Pfad existiert · jeder Aufrufer
  übergibt nur deklarierte Eingaben · die Action fährt dieselben Gates wie Linux und annotiert auch
  bei roten Tests. `pyyaml` wird dafür in CI installiert (sonst würden die Tests still übersprungen).

### Nicht geändert
- Produktverhalten unverändert. **324** Kern-Tests (313 + 6 + 5), **779** Prüfungen bei jedem Push.

## [1.4.23] — 2026-12-30

### Geändert (CI, kein Produktcode)
- **Zweiter macOS-Job auf dem anderen Runner-Pool** (`macos-14`/arm64, zusätzlich zu `macos-13`/x86).
  Beide bleiben **nur auf Abruf** aktiv. Grund: ein echter Dispatch-Versuch am 30.12.2026 zeigte das
  Problem schwarz auf weiß — Lauf `52744170830` startete um 11:51:46 UTC, um 12:09:47 waren **alle
  anderen Jobs grün**, der macOS-Job aber weiterhin `queued`. Nach über 18 Minuten Wartezeit wurde er
  abgebrochen. Zwei unabhängige Warteschlangen verdoppeln die Chance, überhaupt eine belastbare
  Antwort zu bekommen; ein grüner Lauf aus *einem* Pool genügt als Nachweis.
- **`macos-14` gibt es für dieses Repository nicht**: GitHub lehnt den Job in derselben Sekunde ab mit
  *„The configuration 'macos-14-arm64-us-default' is not supported"*. Der zweite Job läuft deshalb auf
  **`macos-15-intel`** (x86, eigene Warteschlange).
- **Erster bestätigter grüner macOS-Lauf** (30.12.2026, Lauf `52749792143`, Job `platform-macos-arm`):
  **313/313 Kern-Tests OK (2 übersprungen)** in 79 s, Suite-Gruppe 1+1b **14/14**, Health-Check grün.
  Die engine-freie Logik ist damit auch auf macOS belegt — bisher stand dort nur „zuletzt grün" ohne
  belastbare Wiederholung. `macos-13` stand im selben Lauf nach über 7 Minuten weiter auf `queued`;
  beide Jobs bleiben nur auf Abruf aktiv, ein grüner Lauf genügt als Nachweis.

### Nicht geändert
- Produktverhalten, Tests und Prüfungen sind unverändert (**313** Kern-Tests, **757** Prüfungen).

## [1.4.22] — 2026-12-28

### Hinzugefügt
- **Parallele Läufe werden jetzt im echten Betrieb bewiesen, nicht nur im Unit-Test.**
  `tests/check_parallel_runs.py` startet **drei echte Prozesse gleichzeitig** mit demselben
  `--work-dir` (also demselben Godot-Cache) und **verschiedenen** `--out`-Ordnern, wartet und prüft
  jeden Lauf einzeln:
  - Exit-Code 0 und **mindestens ein echter Screenshot** (aus dem laufenden Spiel, mit Godot 4.3),
  - `report.json` gehört zu **seinem** Ausgabeordner und die Screenshot-Pfade liegen darin
    (keine Vermischung zweier Läufe),
  - keine Sperrdatei, kein `run_…`-Arbeitsordner, kein `.part`-Download bleibt liegen,
  - im geteilten Cache liegt **genau ein** entpackter Godot-Baum,
  - Godot wurde über alle Läufe hinweg **höchstens einmal** von GitHub geladen — die anderen haben
    auf die `CacheLock` gewartet und den fertigen Cache übernommen. Genau das war vor v1.4.19 kaputt.
- Der Beweis läuft als eigener Schritt im CI-Job `godot-compat` (mit echtem Xvfb + Mesa) und
  veröffentlicht sein Ergebnis als Annotation (`ERGEBNIS: n/n Prüfungen OK (parallele Läufe …)`).
- **10 neue Kern-Tests** (303 → **313**) für die Prüflogik des Beweises selbst (offline):
  guter Lauf, fehlender/kaputter Bericht, 0 Screenshots, fremder `out_dir`, Screenshot aus einem
  anderen Lauf, zurückgebliebene Sperre, Download-Zähler, Reste-Erkennung (Cache ist **kein** Rest)
  und früher Abbruch bei fehlendem Projekt.

## [1.4.21] — 2026-12-28

### Hinzugefügt
- **Der Langlauf-Speicher ist jetzt gemessen, nicht behauptet.** Neue Funktion `current_rss_mb()`
  (Linux über `/proc/self/status`, sonst `resource.getrusage`) und eine neue Health-Check-Komponente
  **`Speicher (RSS)`**: `OK 34 MB aktuell verbraucht` bzw. ab 2 GB `FEHLT … sehr hoch; ein Lauf
  braucht normalerweise < 500 MB`. Auch in `--json-check` enthalten.
- **6 neue Kern-Tests** (297 → **303**) mit echten Messwerten statt Gefühl:
  - 60 Berichte hintereinander schreiben (mit je einem Screenshot + Fehler-/Warn-Daten): RSS-Wachstum
    **< 8 MB** (gemessen: ~0,5 MB über 160 Iterationen; tracemalloc-Netto **+51 KB**);
  - 100 kaputte Rohdatensätze durch `sanitize_report_input` → stabil, Laufzeit wird korrekt auf 0 s
    gesetzt, kein Wachstum;
  - 500× dasselbe Geheimnis registrieren → genau **ein** Eintrag (die Registry ist ein Set, wächst
    also nur mit *verschiedenen* Tokens);
  - 25 `run_proc`-Aufrufe → `_ACTIVE_PGIDS` ist danach leer;
  - `current_rss_mb()` liefert einen plausiblen Wert, `--check --json-check` enthält die Komponente.
- **RSS-Messung auch unter Windows**: `/proc` und `resource` gibt es dort nicht — die Arbeitsmenge
  kommt jetzt über die Win32-API (`K32GetProcessMemoryInfo`, Fallback `psapi`). Der Windows-Lauf hat
  die Lücke aufgedeckt (`nicht messbar auf dieser Plattform`); der Test prüft seitdem mit der
  Plattform als Oracle („kann sie messen, muss die Zahl dastehen").

### Ehrliche Grenze
Gemessen sind hunderte Iterationen der heißen Pfade in **einem** Prozess, nicht ein Betrieb über
Stunden. Die Zahl ist jetzt jederzeit mit `--check` abrufbar — die Aussage „läuft lange stabil" ist
damit wenigstens nachprüfbar.

## [1.4.20] — 2026-12-28

### Behoben (in der Qualitätssicherung, nicht im Produkt)
- **Die Coverage-Zahl war falsch niedrig — die Kindprozesse wurden nicht mitgemessen.** Ein großer
  Teil der Kern-Tests startet `see_game.py` als eigenen Prozess (CLI-Vertrag, `--dry-run`,
  `--list-projects`, Fehlerpfade). `coverage run` zählt aber nur den Elternprozess; die tatsächlich
  getesteten Kommandozeilen-Wege waren in der Zahl unsichtbar (51 %). Mit `.coveragerc`
  (`parallel = true`) und `COVERAGE_PROCESS_START` werden auch die Kinder gemessen:
  **51 % → 62 %**, und die CI-Schwelle steigt von 40 % auf **55 %**.

### Hinzugefügt
- **14 neue Kern-Tests für die Entscheidungswege der CLI** (279 → **297**) — genau die Stellen, an
  denen Game Sight einem Agenten sagt, **warum** ein Lauf nicht geht:
  - `--dry-run --json-summary`: maschinenlesbares JSON, und die Invariante „Exit-Code 0 **nur** ohne
    Probleme" (stimmt bei Godot ohne `project.godot`, Web ohne Einstiegspunkt, fehlendem Browser);
  - vollständig grüner Godot-Dry-Run (mit `DISPLAY` und vorhandenem `--godot-bin`) meldet 0 Probleme;
  - `--repo` mit **lokalem** Repository (`file://`): Klon, Unterprojekt-Auswahl, **Pfad-Escape**
    (`--project ../…`) wird blockiert, fehlender Unterordner nennt die vorhandenen Alternativen;
  - `--zip` als Quelle, `--list-projects` mit verschachtelten Projekten und der ehrlichen
    „(keine)"-Ausgabe;
  - `find_chromium_binary`: ausführbare Datei wird akzeptiert, nicht-ausführbare nicht.
- **`web_browser_status()`** (neu, testbar): entscheidet „kein Browser" bzw. „Browser: …" ohne echten
  Browser. Nötig, weil die CI-Runner echte Chromium-Builds mitbringen — ein Test, der auf „kein
  Browser installiert" baut, ist dort falsch. Die CLI-Tests nehmen die Umgebung jetzt als **Oracle**
  statt zu raten; die Entscheidung selbst wird direkt (umgebungsunabhängig) geprüft.
- **3 Tests für die Messung selbst** (`TestCoverageWiring`): `.coveragerc` muss Subprozesse messen,
  die CI muss `COVERAGE_PROCESS_START` exportieren und `coverage combine` aufrufen, und die Schwelle
  darf nicht unter 50 % fallen — sonst wäre die Zahl wieder blind.

## [1.4.19] — 2026-12-28

### Behoben
- **Zwei gleichzeitige Läufe konnten sich den Godot-Cache zerstören.** Beide luden in **dieselbe**
  ZIP-Datei (`godot_cache/Godot_v…zip`) und entpackten in **denselben** Ordner — inklusive
  `shutil.rmtree(bin_dir)` vor dem Entpacken. Fiel der zweite Lauf genau in dieses Fenster, sah er
  eine halb entpackte oder gerade gelöschte Binary (und lud 100 MB erneut). Jetzt serialisiert eine
  **Cache-Sperre** nur das Befüllen; nach dem Warten wird erneut geprüft, ob ein paralleler Lauf
  inzwischen fertig ist.
- **Halbe Downloads sahen wie gültige Cache-Einträge aus.** `download_file` schrieb direkt in die
  Zieldatei: brach ein Download ab (Strg-C, Timeout, volle Platte), blieb eine abgeschnittene ZIP-Datei
  liegen. Jetzt wird in `<name>.part<pid>` geladen und erst nach Erfolg atomar umbenannt
  (`os.replace`); bei Fehlern wird die Teil-Datei entfernt und ein vorhandener Cache bleibt unberührt.
- **Entpacken war nicht atomar.** Neues `unpack_zip_atomic()` entpackt in einen Temp-Ordner
  (`.tmp_…`) und ersetzt dann den Zielordner in einem Schritt — ein paralleler Lauf sieht entweder
  den alten oder den vollständigen neuen Stand, nie etwas dazwischen. Zip-Slip-Schutz unverändert.
- **Gleiches Problem beim rootless .NET-SDK:** zwei Läufe installierten gleichzeitig nach
  `dotnet_sdk/` (hunderte Dateien) — jetzt ebenfalls hinter der Cache-Sperre, mit erneuter Prüfung
  nach dem Warten.

### Hinzugefügt
- **`CacheLock`** — Sperrdatei für gemeinsam genutzte Caches (PID/Host/Zeit im Inhalt,
  Karteileichen toter Prozesse werden übernommen, ein unlesbarer Rest erst nach 10 s). Blockiert
  **nie** ewig: nach 900 s wird mit Warnung ohne Sperre weitergearbeitet — ein Cache ist ein
  Beschleuniger, kein Grund für einen hängenden Lauf. Ohne Schreibrecht: ebenfalls ohne Sperre.
- **11 neue Kern-Tests** (268 → **279**): Sperre anlegen/freigeben, zweiter Besitzer wartet und gibt
  auf, tote PID wird übernommen, lebende respektiert, kaputte Sperre erst nach 10 s, Freigabe auch
  bei Ausnahme; atomarer Download (keine `.part`-Reste, alter Stand bleibt bei Fehler), atomares
  Entpacken (Zip-Slip, vollständiger Ersatz, keine `.tmp_`-Reste) und **zwei echte Threads**, die
  zusammen einen Cache füllen.

## [1.4.18] — 2026-12-28

### Behoben
- **`kill_active_children` konnte eine fremde Prozessgruppe abschießen.** Gemerkt wurde nur die PID
  des Kindes. PIDs werden aber wiederverwendet: Endet das Kind, bevor der Abbruch-Handler läuft (oder
  vergeht zwischen zwei Läufen genug Zeit), gehört dieselbe PID einem beliebigen anderen Prozess — und
  `killpg(pid, SIGKILL)` trifft dann dessen **ganze Gruppe** (Editor, Browser, fremder Build). Jetzt
  wird zu jeder PID die Startzeit aus `/proc/<pid>/stat` (Feld 22) gespeichert und vor dem Töten
  verglichen; passt sie nicht mehr, wird der Eintrag verworfen und **nichts** getötet.
- **Zwei gleichzeitige Läufe im selben `--work-dir` teilten sich ein HOME.** `isolated_home` lag fest
  unter dem Arbeitsordner, also schrieben beide Läufe in dieselbe Godot-Editor-Konfiguration
  (`editor_settings-4.x.tres`), dieselben XDG-Caches und dasselbe `TMPDIR` — mit sporadischen,
  schwer reproduzierbaren Fehlern. Jetzt bekommt **jeder Lauf sein eigenes** HOME
  (`run_…/isolated_home`); der geteilte Godot-Download-Cache bleibt bewusst geteilt (er wird per
  SHA-512 geprüft). Das Chromium-CLI-Profil hat zusätzlich PID + Nanosekunden im Namen, statt nur die
  Sekunde — zwei Läufe in derselben Sekunde konnten sich vorher ein Profil teilen.

### Hinzugefügt
- **8 neue Kern-Tests** (260 → **268**): Startzeit-Identität, „recycelte PID wird nicht gekillt"
  (echter Kindprozess, absichtlich falsche Startzeit), „eigene Gruppe wird gekillt", keine
  PID-Leichen nach `run_proc`, eigenes HOME pro Lauf, rückwärtskompatibler Default, `DISPLAY` wird
  nie durchgereicht.

## [1.4.17] — 2026-12-28

### Behoben
- **Ein unbrauchbares Feld in den Laufdaten kostete den gesamten Bericht.** `write_reports` las die
  Rohdaten ungeprüft: `project_meta=None` (oder ein Text statt Diktat), `records=None`, eine Zahl als
  Bildpfad, `js_errors=[None]`, `import_info=None`, `warnings_report=None`, ein nicht-serialisierbares
  Objekt in `details` — jede dieser Varianten beendete den Bericht mit `AttributeError`, `TypeError`
  oder `KeyError`. Genau dann existierten **Screenshots auf der Platte, aber kein Markdown, kein
  `report.json`, keine Galerie** — ein Agent findet die Bilder so nicht mehr. Ein Seed-Fuzz mit
  67 feindseligen Varianten stürzte in 21 davon ab; jetzt überleben alle 67.

### Hinzugefügt
- **`sanitize_report_input()`** normalisiert `res`, `src_info` und `elapsed_s` **vor** dem Schreiben:
  Diktate, Listen von Diktaten, Textfelder, Bildpfade, Laufzeit (auch `NaN`/`inf` → 0 s) und die
  Werkzeug-Umgebung (eine kaputte Umgebung wird verworfen, damit kein leerer `PATH` entsteht).
- **Jede Korrektur wird genannt**, nicht verschwiegen: der Bericht enthält den Hinweis
  „Der Bericht enthielt unbrauchbare Rohdaten (N Korrektur(en) …)" und `report.json` den Schlüssel
  `report_notes`.
- **`report.json` schreibt notfalls mit `default=_r_str`** — ein fremdes Objekt in `details` macht den
  maschinenlesbaren Bericht nicht mehr unmöglich.
- **4 neue Kern-Tests** (`TestReportFuzz`: 17 feindselige Varianten als Subtests, Ehrlichkeits-Check,
  `elapsed`/`env_for_tools`-Bereinigung), 256 → **260**.

## [1.4.16] — 2026-12-28

### Hinzugefügt
- **Neuer CI-Job `godot-compat`** — prüft bei jedem Push zwei Dinge, die bisher niemand geprüft hat:
  1. die **Offline-Fallback-Tabelle** `VERIFIED_FALLBACK_TAGS` gegen die echten Release-Tags
     (`git ls-remote --tags`, derzeit 81 Tags) — ein Tippfehler oder eine zurückgezogene Version fällt
     damit vor dem Release auf, nicht in dem Moment, in dem GitHub gerade nicht erreichbar ist;
  2. einen **echten Lauf mit der ältesten unterstützten Godot-Version (4.3-stable)** auf einer offiziellen
     Demo — bisher lief in der CI immer nur die Default-Version 4.7.2. Damit ist „unterstützt 4.3"
     belegt statt behauptet (Screenshot-Zahl und Exit-Code werden geprüft, Screenshots landen als Artefakt).
- **`tests/check_godot_tags.py`** — eigenständiges Prüfskript (12 Prüfungen: Tag-Liste, 6 Versionen,
  5 Download-URL-Schemata). Offline/bei GitHub-Störung gibt es `[SKIP]` mit Exit-Code 0, der CI-Job
  wird dadurch nicht rot, ohne dass jemand die Prüfung abschalten muss.
- **2 neue Kern-Tests** (`TestGodotTagTable`, 254 → **256**): die Fallback-Tabelle muss zur Minor-Version
  passen (`4.4` → `4.4.x-stable`), die Default-Version muss selbst in der Tabelle stehen, und das
  CI-Skript muss ohne Netz importierbar sein.

### Geändert
- Kommentar an `VERIFIED_FALLBACK_TAGS` nennt jetzt Datum **und** den CI-Job, der die Tabelle aktuell hält.

## [1.4.15] — 2026-12-28

### Behoben
- **Verweis auf einen nicht existierenden Schalter**: Die Meldung „Projekt größer als der freie Platz" (v1.4.11)
  empfahl einen Schalter namens „no-copy", den es nie gab. Sie verweist jetzt auf echte Möglichkeiten
  („Platz schaffen oder mit `--work-dir` auf ein größeres Laufwerk ausweichen").

### Hinzugefügt
- **`--check` meldet die Ausgabeordner-Sperre** (aus v1.4.10): `Ausgabeordner-Sperre OK /var/tmp/x frei` bzw.
  `FEHLT … ist von PID 1234 belegt (seit …) -> dieser Lauf würde mit Exit-Code 4 abbrechen`. Auch in
  `--json-check` als Komponente enthalten; eine tote PID gilt als frei. Der Health-Check bleibt bei `rc=0`
  (nur Hinweis, kein Abbruch).
- **Invarianten-Test gegen tote Schalter-Erwähnungen**: `TestFlagMentions` prüft, dass **jeder** in
  `see_game.py`, `README.md`, `CHANGELOG.md` und `TESTBERICHT_QA.md` genannte Schalter-Namen (mit zwei Bindestrichen) entweder eine echte
  Option ist oder explizit als Fremd-Flag (Godot/Chromium/git/curl/dotnet/npm/gh/Test-Runner) gelistet.
  Genau dieser Test hat den Verweis auf „no-copy" gefunden; ein zweiter Test prüft, dass die wichtigen Schalter
  in `--help` stehen.
- **6 neue Kern-Tests** (248 → 254).

## [1.4.14] — 2026-12-28

### Hinzugefügt
- **Der lokale Webserver ist jetzt getestet** (vorher: 0 Tests für die gesamte Handler-Klasse). Neue Tests
  starten einen echten `ThreadingHTTPServer` auf `127.0.0.1:0` und prüfen:
  MIME-Typen der Godot-Web-Assets (`.wasm` → `application/wasm` — mit falschem Typ bricht der Streaming-Start
  von Godot 4!), `.pck`, `.js`, `.json`, `.glb`; `Cache-Control: no-store`; **COOP/COEP nur bei Bedarf**;
  404 wird mit Pfad erfasst und ist JSON-serialisierbar; Query-Strings (`?cachebuster=`) funktionieren;
  **Pfad-Traversal** (`/../`, URL-kodiert, verschachtelt) liest nichts außerhalb des ausgelieferten Ordners.
- **Spam-Schutz für Fehlerlisten**: ein Spiel, das hunderte fehlende Dateien anfragt, füllt nicht mehr
  Speicher und Bericht (`HTTP_ERRORS_MAX = 200`, Pfade auf 300 Zeichen gekürzt).
- `web_should_enable_coi()` als testbare Funktion (COOP/COEP automatisch, wenn `.wasm`/`.pck` daneben liegen)
  — ersetzt die Inline-Logik; toter Normalisierungs-Loop im Web-Bericht entfernt.
- **9 neue Kern-Tests** (239 → 248).

## [1.4.13] — 2026-12-28

### Behoben
- **Alte Bilder aus früheren Läufen blieben im Ausgabeordner liegen.** Der Standard-Ausgabeordner wird
  bewusst wiederverwendet (`/home/user/game_sight_out`). Ein Lauf mit 12 Bildern erzeugt zwei Kontaktblätter —
  lief danach ein Lauf mit 2 Bildern, blieb `02_kontaktblatt.jpg` **des alten Laufs** liegen, samt der 10
  alten Einzelbilder in `shots/`. Wer den Ordner zeigte (Agent oder Mensch), präsentierte damit **veraltete**
  Bilder als aktuell. Jetzt entfernt der Lauf seine Altlasten aus demselben Ordner und nennt es im Bericht:
  „**Aufgeräumt:** 10 veraltete Einzelbilder und 1 Kontaktblatt aus früheren Läufen …".
- Aufgeräumt wird **nur**, wenn der aktuelle Lauf selbst Bilder/Blätter erzeugt hat (ein Lauf mit 0 Screenshots
  zerstört also nicht den vorherigen Stand), und ausschließlich eigene Bilddateien — `report.json`, `logs/`,
  `galerie.html` und die Sperrdatei bleiben unangetastet.

### Hinzugefügt
- `remove_stale_outputs()` (Shots + Kontaktblätter, mit Schutzzonen) und `stale_removed` in `report.json`
  bzw. der Zusammenfassung.
- **6 neue Kern-Tests** (233 → 239): Altlasten werden entfernt, aktuelle Dateien und Fremddateien bleiben,
  ohne eigene Bilder passiert nichts, zweiter Lauf hinterlässt nur seine eigenen Shots, Bericht nennt das
  Aufräumen, und (mit Pillow) verschwindet das alte zweite Kontaktblatt.

## [1.4.12] — 2026-12-28

### Behoben
- **GitHub-Token konnte im Bericht landen (Leak).** `redact` in `run_proc` reinigte nur das **Logfile** —
  `out`/`err` kamen unverändert zurück und wurden in Fehlermeldungen (`git clone fehlgeschlagen … {err}`)
  und damit in `BERICHT_FUER_AGENTEN.md` + `report.json` geschrieben. Nachgewiesen mit einem gesprächigen
  `git`: `AUTHORIZATION: bearer ghp_…` stand im Notfallbericht. Neu: zentrale Geheimnis-Registry
  (`register_secret`/`scrub_secrets`), angewendet in `log()`, `run_proc()` (auch auf die Kommandozeile im
  Log) und `atomic_write_text()` — damit sind alle Berichte/JSON/Galerie abgedeckt.
- **Zugangsdaten in der Repo-URL** (`https://user:token@github.com/…`) werden registriert und maskiert
  geloggt (`bob:***@github.com`), mit Hinweis auf `GITHUB_TOKEN` (taucht nicht in `ps` auf).

### Hinzugefügt
- **9 neue Kern-Tests** (224 → 233): `run_proc`-Rückgaben entschärft, Kommandozeile im Log entschärft,
  Registry-Regeln (leer/zu kurz/idempotent), `atomic_write_text`, `log()`, URL-Maskierung, Bericht/JSON/Galerie
  ohne Token, Notfallbericht-Pfad und ein **End-to-End-Test mit Fake-`git`**, das den Authorization-Header ausgibt.

## [1.4.11] — 2026-12-28

### Behoben
- **Ein einziger Symlink im Projekt konnte die ganze Platte füllen.** Enthielt das Spiel einen Symlink auf
  `/dev/zero` (oder eine andere Sonderdatei), kopierte `copytree` unendlich viele Nullen in den Arbeitsordner —
  live gemessen: **ENOSPC nach mehreren GB**, Lauf tot. Solche Symlinks werden jetzt erkannt und übersprungen.
- **Sonderdateien brachen den ganzen Lauf ab**: FIFO/Pipe, Unix-Socket, kaputte Symlinks und nicht lesbare
  Dateien ließen `shutil.copytree` mit `shutil.Error` scheitern („`… is a named pipe`") — der Nutzer bekam
  einen Abbruch statt Screenshots. Jetzt werden diese Einträge **übersprungen** und im Bericht genannt
  („Kopie-Hinweis: übersprungen — pipe: FIFO/Pipe wird nicht kopiert").
- **Platz-Check vor dem Kopieren**: ist das Projekt größer als der verfügbare Platz
  (`(frei − 200 MB) × 85 %`), bricht Game Sight **vor** dem Kopieren mit Klartext ab statt mittendrin die
  Platte zu füllen. Ignorierte Ordner (`.git`, `node_modules`, `.godot`) zählen dabei nicht mit — ein großes
  `.git` verhindert also keine ansonsten kleine Kopie.

### Hinzugefügt
- `copy_project_to` gibt die übersprungenen Einträge zurück; sie erscheinen als `copy_skipped_entries` in
  `report.json` und im Bericht (Abschnitt 5) — inklusive ehrlicher Einordnung, dass das kein Spielfehler ist.
- **11 neue Kern-Tests** (213 → 224): FIFO, Socket, kaputter Symlink, Symlink auf `/dev/zero` (die Kopie
  bleibt < 1 MB statt die Platte zu füllen), unlesbare Datei, Platz-Check inkl. `.git`-Sonderfall,
  Weiterreichen in den Bericht.

## [1.4.10] — 2026-12-28

### Behoben
- **Zwei gleichzeitige Läufe in denselben Ausgabeordner vermischten ihre Ergebnisse.** Beide schreiben
  `shots/f0001.png`, `BERICHT_FUER_AGENTEN.md` und `report.json` — der Bericht des einen Laufs zeigte dann
  Bilder des anderen. Jetzt sperrt ein Lauf seinen Ausgabeordner (`.game_sight.lock` mit PID/Host/Startzeit):
  ein zweiter Lauf endet **sofort** mit **Exit-Code 4** und einer Meldung, die PID, Host und den Weg aus der
  Sperre nennt — statt stillschweigend fremde Bilder in den Bericht zu mischen.
- **Karteileichen blockieren nicht:** Ist der Sperr-Inhaber nachweislich tot (`os.kill(pid, 0)` bzw.
  `tasklist`), wird die Sperre übernommen und protokolliert. Unlesbare/leere Sperren gelten erst nach
  10 s als Karteileiche (ein anderer Lauf könnte sie gerade schreiben).

### Hinzugefügt
- Schalter **`--allow-parallel`** für bewusst parallele Läufe in denselben Ordner (Sperre wird ignoriert,
  Hinweis im Hilfetext, dass sich Berichte dann vermischen können).
- **9 neue Kern-Tests** (204 → 213): Sperre blockiert den zweiten Lauf (Meldung nennt PID/Pfad), tote PID
  wird übernommen, alte kaputte Sperre übernommen, frische kaputte Sperre blockiert, Freigabe/Doppel-Freigabe,
  `--allow-parallel`, `_pid_alive`-Randfälle, CLI endet mit **rc 4** ohne fremde Dateien anzufassen,
  CLI gibt die Sperre am Laufende wieder frei.

## [1.4.9] — 2026-12-28

### Behoben
- **ZIP-Entpacken ignorierte den freien Platz.** Geprüft wurden nur absolute Grenzen (200 000 Einträge,
  8 GB entpackt). Auf einer Maschine mit z. B. 3 GB freiem Platz lief ein 4-GB-ZIP also mitten in die
  volle Platte (halbe Bäume, ENOSPC). Jetzt gilt zusätzlich `(freier Platz − 200 MB Reserve) × 70 %`,
  und die Ablehnung kommt **vor** dem ersten geschriebenen Byte: „ZIP ist entpackt 4.0 GB, aber es sind
  nur 2.0 GB verfügbar …".
- **Während des Entpackens wird der Platz erneut geprüft** (alle 16 MB). Läuft die Platte durch einen
  *parallelen* Schreiber voll, bricht Game Sight kontrolliert ab und **entfernt den halb entpackten
  Ordner** — vorher blieb ein unbrauchbarer Rest liegen.
- **Beschädigte Einträge** (CRC/Struktur) und Schreibfehler liefern jetzt eine deutsche Klarmeldung
  (`ZIP ist beschädigt …`) statt eines rohen Tracebacks, und der halbe Baum wird entfernt.
  Auch bei einer Ablehnung bleibt kein leerer Zielordner zurück.

### Geändert
- `safe_extract_zip` entpackt selbst (1-MB-Chunks) statt `extractall()`: so zählt die **echte** Byte-Zahl
  (ein ZIP-Header darf über die Größe lügen) und das Ausführbar-Bit aus dem ZIP bleibt erhalten
  (`extractall` hat es verworfen).
- Neue Option `max_total_bytes` (Standard: automatisch) für Tests und enge Umgebungen.

### Hinzugefügt
- **7 neue Kern-Tests** (197 → 204): Budget-Berechnung aus dem freien Platz, Ablehnung *vor* dem Entpacken,
  Abbruch bei schrumpfendem Platz mitten im Entpacken, normales Entpacken, kaputter Eintrag (CRC) mit
  Aufräumen, Größen-Texte (`10 Byte`/`1.5 KB`), Ausführbar-Bit.
- **Disk-voll-Test** prüft auf einem echten 24-MB-`tmpfs` zusätzlich: ZIP-Ablehnung ohne Platzverbrauch,
  kein halb entpackter Ordner, keine `.part`-Reste (11 → 16 Prüfungen).

## [1.4.8] — 2026-12-28

### Behoben
- **SIGTERM/SIGHUP töteten den Lauf hart — ohne Aufräumen.** Ein Timeout von außen (`timeout 300 …`,
  CI-Abbruch, `kill`) beendete Python **sofort**: kein `finally`, kein Notfallbericht, kein
  `cleanup_run_dir`, keine Kindprozess-Beendigung. Zurück blieben **laufende Godot-/Xvfb-Prozesse**
  (eigene Session, überleben den Elternprozess) und die **komplette Projektkopie** im Arbeitsordner.
  Jetzt werden SIGTERM, SIGHUP (und SIGBREAK auf Windows) zu einem geordneten Abbruch: Kindprozessgruppen
  beendet, Notfallbericht geschrieben, Arbeitsordner aufgeräumt — Exit-Code **143** (SIGTERM) bzw. **129**
  (SIGHUP) statt eines stummen Todes; Strg-C bleibt **130**.
- **Sicherheitsnetz im `finally`**: sind beim Verlassen noch Kindprozessgruppen aktiv, werden sie beendet
  und protokolliert (bisher nur im Strg-C-Zweig).

### Hinzugefügt
- **5 neue Kern-Tests** (192 → 197): Exit-Code-Abbildung (130/129/143), Handler-Installation (auch als
  No-op außerhalb des Hauptthreads), direkter Handler-Aufruf, **echter End-to-End-Beweis** (SIGTERM an einen
  Elternprozess → Enkelkind in eigener Session ist tot, rc 143) und die Signal-Benennung im Bericht.
- Der Bericht nennt den Grund jetzt ehrlich: „abgebrochen (SIGTERM von außen (Timeout/Cancel))" statt pauschal „Strg-C".

## [1.4.7] — 2026-12-28

### Behoben
- **`UnicodeDecodeError` bei nicht-UTF-8-Ausgaben**: `run_proc` liest Kindprozess-Ausgaben jetzt mit
  `encoding="utf-8", errors="replace"`. Vorher riss ein einziges ungültiges Byte (kaputtes natives
  Werkzeug, fremde Codepage, Binärmüll im Log) den kompletten Lauf ab — gefunden von einem Fuzz-Test.
- **`make_contact_sheets` scheiterte ohne vorhandenen Zielordner**: das Speichern des Blattes warf
  `FileNotFoundError`, der Fehler wurde als „Pillow fehlgeschlagen" verschluckt und der Bericht behauptete
  anschließend, es gäbe kein Kontaktblatt. Der Ordner wird jetzt selbst angelegt.

### Behoben
- **Abgebrochene Läufe hinterließen die komplette Projektkopie**: `prune_stale_run_dirs` entfernte bisher nur
  **leere** `run_*`-Ordner. Nach SIGKILL/Timeout blieb die isolierte Kopie (bis hunderte MB) dauerhaft liegen —
  bei wiederholten Läufen ein echter Plattenfresser. Jetzt zweistufig: leer ab **24 h**, mit Inhalt ab **72 h**,
  Fremdordner (`godot_cache`, `isolated_home`, …) werden nie angefasst (`min_age_hours_full` konfigurierbar).
  Aufgeräumt wird nur beim Start eines neuen Laufs, nie mitten in einem.

### Hinzugefügt
- **34 neue Kern-Tests** (153 → 187) in sechs Bereichen: Prozess-Robustheit (kaputtes UTF-8/UTF-16 im Log,
  Umlaute), CLI-Entschärfung (`--frames`, `--resolution`, `--web-size`, Timeouts), Chromium-Erkennung
  (explizit/Env/nicht ausführbar), `download_file` (echte `file://`-URLs inkl. urllib-Fallback ohne curl),
  Rekonstruktion von Ergebnissen aus abgebrochenen Läufen (`collect_records_from_run`), Bildanalyse und
  Kontaktblätter (Pillow, in CI aktiv).
- **Fuzz-Rauchtest** (`TestFuzzSmoke`, fester Seed 20261228): Logparser, Frame-Parser, `sanitize_args`,
  Text-Entschärfung und ZIP-Extraktor bekommen 500+ zufällige/kaputte Eingaben — kein Absturz, Invarianten
  bleiben. Genau dieser Test hat den Encoding-Fehler gefunden.
- **5 weitere Tests für die Aufräum-Stufen** (187 → 192): leer/30 h weg, voll/48 h bleibt, voll/80 h weg,
  frische und fremde Ordner unangetastet, Schwellen konfigurierbar.
- **Coverage-Schwelle in der CI**: `coverage report --fail-under=40` — Rückschritte unter 40 % (aktuell **44 %**)
  machen den Lint-Job rot.

## [1.4.6] — 2026-12-28

### Hinzugefügt
- **Disk-voll-Test** (`tests/test_disk_full.py`): legt ein 24-MB-tmpfs an und prüft das Verhalten bei
  wirklich voller Platte — `atomic_write_text` scheitert mit `OSError`, **die vorhandene Datei bleibt heil**
  (kein 0-Byte-Bericht) und es bleiben keine `.part`-Reste; `copy_project_to` bricht ab, das Quellprojekt
  bleibt unangetastet; ein echter CLI-Lauf endet mit `rc=2`, deutscher Meldung, **ohne Traceback** und
  schreibt den Notfallbericht. Läuft im CI-Lint-Job (root/tmpfs), lokal ohne root als `[SKIP]` mit Hinweis.
- **15 neue Kern-Tests** (135 → 153): komplette Berichts-Ausgabe (`write_reports`) ohne Engine — Markdown-Abschnitte,
  JSON-Vertrag, Galerie (selbst-enthalten, keine externen Ressourcen), Fehler-Gruppierung/Deduplizierung,
  Renderer-Warnungen, Szenen-Stichprobe, fehlende Bilddateien, Web-Canvas-Hinweise, Escaping, Atomarität,
  sowie `--check --work-dir` und `--json-check`.
- Prozess-/Redaktions-Tests laufen jetzt **plattformneutral** (Python statt bash) — damit prüft der
  Windows-CI-Lauf den echten `taskkill /T`-Zweig von `_kill_process_group`.

- **Gruppe 12 ohne fest verdrahtete Demo-Liste**: jede Demo mit `project.godot` im `--godot-demos-dir`
  wird geprüft. Die CI lädt jetzt fünf offizielle Demos (zusätzlich `gui/rich_text_bbcode`, `2d/custom_drawing`) —
  Godot-Job **39/39** statt 35/35.

### Behoben
- **`--check` ignorierte `--work-dir`** (prüfte immer den Default-Ordner und damit die falsche Platte) —
  betraf genau die Warnung, die vor zu wenig Platz warnen soll.
- **Markdown-Injection über den Projektnamen**: `md_plain()` entschärft jetzt `<`/`>`; zusätzlich werden alle
  aus dem Spiel stammenden Texte (Szenennamen, UI-Texte, Fehlermeldungen, Warnungen, Kamera-Hinweise) beim
  Einbau in `BERICHT_FUER_AGENTEN.md` über `_md()`/`_md_cell()` bereinigt (spitze Klammern, Backticks,
  Pipes, Zeilenumbrüche). `report.json` bleibt bewusst roh.

## [1.4.5] — 2026-12-28

### Hinzugefügt
- **CI-Plattform-Matrix (`windows-latest` bei jedem Push, `macos-latest` auf Abruf)**: dieselbe engine-freie
  Kern-Suite läuft jetzt auch außerhalb von Linux. macOS (Lauf `52285043991`): **135/135 + Suite 14/14 grün**.
  Windows (Lauf `52284380352`): **135/135 grün, 4 übersprungen**
  (POSIX-Prozessgruppen via `killpg` und bash-Logs — dort beendet Game Sight per `taskkill /T`, dieser Zweig ist
  weiterhin ungetestet). Der macOS-Leg läuft nur auf `workflow_dispatch`: der Runner-Pool ist knapp, Pushes hingen
  dort >15 min in der Warteschlange und wurden von GitHub abgebrochen (Gesamtstatus wäre dauerhaft rot).
- **Plattformbewusste Defaults**: `--out` ist auf Linux `/home/user/game_sight_out`, auf macOS
  `~/game_sight_out`, auf Windows `%LOCALAPPDATA%/game_sight_out`; der Arbeitsordner nutzt auf Windows
  `%LOCALAPPDATA%/game_sight/work`, auf macOS `~/Library/Caches/game_sight/work`. Überschreibbar per
  `GAME_SIGHT_OUT` / `GAME_SIGHT_WORK_DIR`.
- **Auto-Suche plattformfest**: statt hart kodiertem `/home/user` sucht Game Sight außerhalb von Linux im
  Home-Verzeichnis (`workspace_search_root()`).
- **10 neue Kern-Tests** (125 → 135): Default-Ordner pro Plattform, Env-Overrides, Schreibbarkeit des
  Arbeitsordners.

### Behoben
- **Race in `atomic_write_text`**: Der Temp-Name war nur PID-basiert (`.name.part<pid>`). Zwei Threads im selben
  Prozess (z. B. Bericht + Galerie) benutzten dieselbe `.part`-Datei — ein `os.replace` konnte eine noch leere
  Datei an ihren Platz schieben. Leser sahen kurz **0 Byte**. Jetzt `tempfile.mkstemp` mit eindeutigem Namen.
  Gefunden vom eigenen Parallelitäts-Test (`TestReportConcurrency`), der in v1.4.4 sporadisch rot war.
- **Windows-Testläufe**: Test-Temp-Pfade werden aufgelöst (`%TEMP%` liefert 8.3-Kurznamen wie `RUNNER~1`),
  `bash` wird real geprobt (Windows hat einen WSL-Stub, der ohne Distro scheitert), der Pfad-Hinweis wird
  plattformneutral geprüft. Der ZIP-Backslash-Test schreibt das Archiv byteweise, weil `zipfile` beim Lesen
  *und* Schreiben `os.sep` zu `/` normalisiert (auf Windows greift dort der Zip-Slip-Schutz statt der
  Backslash-Meldung — beides wird abgelehnt, der Test prüft die plattformrichtige Meldung).
- **`tests/ci_annotate.py`**: Annotationslimit 3 800 → 20 000 Zeichen (Windows-Tracebacks waren abgeschnitten);
  ein Log ohne `ERGEBNIS:`-Zeile (reine unittest-Suite) erzeugt keine `error`-Annotation mehr.

## [1.4.4] — 2026-12-27

### Hinzugefügt
- **`pyproject.toml`** mit Projekt-Metadaten und Ruff-Konfiguration (`E9`/`F`, Zeilenlänge 130) — CI und lokal
  nutzen damit dieselbe Prüfung (`ruff check .`).
- **`--check` erweitert**: neue Zeilen `Web-Export-Templates` und `Godot-Demos (Cache)` inklusive des Befehls,
  mit dem man sie nachholt.
- **5 neue Kern-Tests** (120 → 125): parallele Schreiber auf dieselbe Datei, 1,6-MB-Log-Performance,
  leere/kaputte ZIPs, neue `--check`-Zeilen.

### Behoben
- **ZIP-Fehlermeldungen**: kaputte ZIPs (`BadZipFile`) und leere Archive liefern jetzt klare deutsche
  `ValueError`-Meldungen statt englischer Tracebacks bzw. stiller Leer-Ordner.
- `.gitignore`: `.coverage`, `htmlcov/` ergänzt.

## [1.4.3] — 2026-12-27

### Hinzugefügt
- **`tests/fetch_export_templates.py`**: holt die offiziellen Godot-Export-Templates (`*.tpz`, ~1,3 GB) einmalig in
  einen Cache und entpackt daraus nur die Web-Templates — damit läuft **Suite-Gruppe 10** (echter HTML5-Export +
  Klick im Browser) in der CI. Nur der Web-Teil landet auf der Platte, nichts davon im Repo.
- **Selbstheilende Gruppe 10**: holt fehlende Godot-Binaries selbst (`ensure_godot_binary`) und meldet fehlende
  Templates als `[SKIP]` mit dem exakten Nachhol-Befehl.

### Behoben
- **Windows-ZIPs im Template-Paket**: Der Extraktor öffnete Einträge mit normalisierten Pfaden und scheiterte an
  `templates\web_release.zip` (Backslash) — jetzt werden Original- und Zielname getrennt geführt (Test deckt es ab).

### Tests
- **8 neue Kern-Tests** (112 → 120) für den Template-Fetcher (flaches Entpacken, Backslash-Pfade, defekter Cache,
  Paket ohne Web-Templates, Dry-Run).

## [1.4.2] — 2026-12-27

### Hinzugefügt
- **`tests/fetch_godot_demo.py`**: lädt ein einzelnes offizielles Godot-Demo spärlich über die GitHub-API
  (Blob-API statt `raw.githubusercontent`-Redirect, optionales Token, Größenlimit, `--dry-run`).
  Damit läuft **Suite-Gruppe 12** in der CI gegen echte Fremdprojekte: `dodge_the_creeps` (2D),
  `control_gallery` (UI) und `squash_the_creeps` (3D) — jeweils inkl. Beweis, dass das Original unverändert bleibt.
- **Coverage-Bericht** im Lint-Job (Anzeige in der Check-Run-Annotation, bewusst ohne harte Schwelle).
- **15 neue Kern-Tests** (97 → 112): Demo-Fetcher, Bild-Differenz, HTML-Escaping, Szenen-Label, isolierte Umgebung.

### Geändert
- Suite-Gruppe 12 hat jetzt eine Umgebungs-Vorprüfung: fehlt Xvfb/Godot oder das Demo, wird sie `[SKIP]`
  mit Begründung gemeldet statt als Fehler.

## [1.4.1] — 2026-12-27

### Behoben
- **Halb geschriebene Berichte**: `BERICHT_FUER_AGENTEN.md`, `report.json` und `galerie.html` werden jetzt atomar
  geschrieben (temporäre Datei + `os.replace`). Zwei parallele Läufe in denselben `--out`-Ordner oder ein voller
  Datenträger können keine abgeschnittene Datei mehr hinterlassen.
- **Überschrift mit Zeilenumbruch**: Ein Projektname mit `\n`/Tabs zerlegte die Markdown-Überschrift des Berichts
  (`md_plain()` fasst Weißraum zusammen).
- **Nicht-Linux-Plattformen** scheiterten undefiniert (`os.killpg` fehlt unter Windows). Prozessgruppen werden nun
  plattformabhängig beendet (`killpg` bzw. `taskkill /T`), und es gibt einen klaren `Plattform-Hinweis`
  (Windows/macOS: nicht getestet, Empfehlung WSL2/Linux-Container). `--check` zeigt eine Zeile `Plattform`.
- **Doku-Realität**: `README.md` verwies auf `repo_templates/` und `examples/` — beide Ordner existieren jetzt
  wirklich (Vorlagen bzw. Beispielbilder/Offline-Galerie liegen dort, nicht mehr lose im Repo-Root).

### Aufgeräumt / verschoben
- `AGENTS_SNIPPET.md`, `PROMPT_FUER_CHAT.txt`, `PROMPT_REPO_SESSION.txt`, `gitignore_snippet.txt` → `repo_templates/`
  (dort, wo README und Einbau-Anleitung sie immer schon versprochen haben).
- `01_…jpg`, `02_…jpg`, `03_…jpg`, `beispiel_galerie_fuer_menschen.html` → `examples/`.
- `LICENSE.txt` im Root war eine Fixture-Lizenz-Notiz am falschen Ort → `tests/fixtures/HERKUNFT.txt`.
- Alter `test_results.txt` (v1.3.0, Pfade außerhalb des Repos) → `tests/test_results_historie_v1.3.0.txt`;
  `tests/test_results.txt` ist jetzt ein frisches, ehrliches Protokoll (inkl. `[SKIP]`-Gründen).
- `.gitignore`: `.ruff_cache/` ergänzt.

### Hinzugefügt
- `CHANGELOG.md` (diese Datei), `repo_templates/README.txt` (Reihenfolge/Anleitung der Vorlagen).
- **30 neue Kern-Tests** (67 → 97): Bericht/JSON/Galerie ohne Engine, atomare Schreibvorgänge,
  HTML-/Markdown-Escaping bei bösartigen Projektnamen, Plattform-Hinweise, Timeout-Kill der Prozessgruppe,
  Projekt-/Web-Erkennung (Tiefenlimit, Skip-Ordner, `dist/`), Token-Redaktion im Logfile und `--guide`.

### Geändert
- `--frames`/`--click-frames` akzeptieren jetzt auch Leerzeichen als Trenner (`"8 40 60"`), nicht nur Komma/Semikolon.

## [1.4.0] — 2026-12-27

### Behoben (alle Rest-Risiken aus `TESTBERICHT_QA.md`, Abschnitt 4)
- **N1 Supply-Chain**: Godot-Download wird gegen die offizielle `SHA512-SUMS.txt` der Release geprüft;
  bei Abweichung wird die Datei gelöscht und der Lauf bricht ab. Status im Bericht („SHA-512 verifiziert“).
- **N2 Token-Leak**: Das GitHub-Token für private `--repo`-Klone wandert nicht mehr in die Kommandozeile,
  sondern nur in die Umgebung des `git`-Prozesses (`GIT_CONFIG_COUNT`/`KEY_0`/`VALUE_0`); `--no-token` bleibt.
- **N3 ZIP**: Einträge mit Backslash-Pfaden (`..\..\x`) werden abgewiesen, bevor Pfade aufgelöst werden.
- **N4 `project.godot`**: Mehrzeilige `config/features=PackedStringArray(...)` werden korrekt zusammengeführt.
- **N5 Markdown**: Fehlertexte im Notfallbericht werden entschärft (Backticks/Zeilenumbrüche, Längenlimit).
- **N6 Symlink-Schleifen**: Vorab-Check mit klarer Meldung statt hängendem Kopiervorgang.
- **N7 Parameter**: Ungültige Werte (`--frames abc`, `--web-size quatsch`, negative Timeouts, `0x0` …) werden
  korrigiert **und** als `Parameter-Hinweis` gemeldet (bei `--json-summary` auf stderr).
- **N8 Auto-Suche**: neuer Schalter `--no-home-search`.
- **N9 Dry-Run-Kosten**: `--dry-run` und `--list-projects` arbeiten ohne Projektkopie (`"copy_skipped": true`).
- **Temp-Leichen**: `--dry-run` räumte im Fehlerpfad nicht auf (jetzt `finally`), leere `run_*`-Reste älterer
  harter Abbrüche werden beim Start entfernt (älter als 24 h).

### Hinzugefügt
- `--check` prüft zusätzlich Schreibrechte im Arbeitsverzeichnis, warnt unter 3 GB frei und listet den Godot-Cache.
- Testsuite: **23 neue Kern-Tests** (40 → 67), Umgebungs-Lücken werden als `[SKIP]` statt als Fehler gemeldet.

## [1.3.0] — 2026-12-26

### Hinzugefügt
- `--dry-run` (Startbarkeit prüfen ohne Screenshots) und `--json-check` (Health-Check als JSON).
- Exit-Code `3`, wenn ein Lauf regulär endet, aber **0 Screenshots** entstehen.

## [1.2.0] — 2026-12-26

### Hinzugefügt
- `--check`, `--guide`, `--quick`, `--list-projects`, `--json-summary`, `--version`.
- Standard-Ausgabeordner `/home/user/game_sight_out` (persistent statt `/tmp`).

## [1.1.0] — 2026-12-25

### Hinzugefügt
- **C#/.NET-Projekte end-to-end**: Ersatz-`.csproj` auf der Kopie, `dotnet build`, Mono-Godot-Start,
  automatischer Mono-Download und rootless .NET-SDK bei Bedarf.
- 3D-Szenen ohne eigene `Camera3D` bekommen eine transparent ergänzte Übersichtskamera (im Bericht vermerkt).

## [1.0.0] — 2026-12-24

### Erste Fassung
- Godot-4- und HTML5-Sichtung mit echten Screenshots (Xvfb + Mesa llvmpipe bzw. Chromium/SwiftShader).
- Isolierte Projektkopie in `/var/tmp`, Original bleibt per SHA-256-Vergleich unangetastet.
- Klick-Automatik (Maus, Touch, Leertaste/Enter), Szenen-Stichprobe, Kontaktblätter, deutscher Bericht,
  `report.json` und offline-fähige `galerie.html`.
