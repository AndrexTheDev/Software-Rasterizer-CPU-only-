<!-- Anfang: An Game Sight ins Repo eingebaut (Block kann in AGENTS.md ergänzt werden) -->

## Visuelles Selbstsehen mit Game Sight (empfohlen für jede Spiel-Session)

Du musst nicht blind an einem halbfertigen Spiel herumbauen — **sieh es dir mit echten Screenshots an**, bevor du behauptest, wie es aussieht.

1. Game Sight liegt im Repo unter **`tools/game-sight/see_game.py`** (eigenständiges Python-Skript, Lizenz MIT; importiert/verändert niemals dein Originalprojekt, sondern arbeitet auf einer Kopie in `/var/tmp`).
2. Starte es im Sandbox-Arbeitsverzeichnis (das Repo liegt dort bereits vor — nicht neu klonen nötig):
   ```bash
   python3 tools/game-sight/see_game.py --project . --out /home/user/game_sight_out
   ```
   - Liegt `project.godot` bzw. `index.html` in einem Unterordner: `--project pfad/zum/spiel` verwenden. Ohne `--project` versucht Game Sight eine automatische Suche.
   - Unterstützt Godot 4 (inkl. `--import` auf der Kopie, echtes Rendering über Xvfb + OpenGL3/Mesa llvmpipe ohne GPU, automatischer Klick auf Start-Buttons, Szenen-Stichprobe) und HTML5/Web (lokaler Server auf `127.0.0.1`, Playwright/Chromium mit SwiftShader-WebGL oder CLI-Fallback).
3. Lies `/home/user/game_sight_out/BERICHT_FUER_AGENTEN.md`.
4. **Wichtig:** `present_file` zeigt Bilder nur dem Menschen im Viewer und lädt **keine Pixel in deinen Modell-Kontext**. Lade die Kontaktblatt-Bilder (`01_kontaktblatt.jpg` usw.) mit dem Tool **`read_file`** in deinen Kontext.
5. Beschreibe danach nur das, was du auf den Bildern tatsächlich siehst (oder ehrlich, falls dein Modell keine Bilder von `read_file` bekommt — dann nenne dem Menschen die Pfade und die im Bericht gelisteten UI-Texte/Fehler). Zeige dem Menschen mit `present_file` die Datei `/home/user/game_sight_out/galerie.html`.
6. Lasse in Agent Mode (`read_file` und `present_file` in derselben Session) keinen Blick auf das Spiel erst **nach** PR-Merge zu: Nach Merge/Close eines Pull Requests dürfen laut Arena-Regeln Dateien aus dieser Session nicht mehr heruntergeladen oder mitgenommen werden.
7. Ergänze in `.gitignore` (falls noch nicht drin): `game_sight_out/`.

<!-- Ende: Game Sight -->
