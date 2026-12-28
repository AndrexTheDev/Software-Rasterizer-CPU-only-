# Game Sight dauerhaft im GitHub-Repo deines Spiels einbauen

Diese Anleitung zeigt dir (oder einem Agenten, dem du sie übergibst), wie du Game Sight **einmal** ins Repo legst, damit zukünftige Coding-Sessions auf diesem Repo sehen können, was sie bauen.

> **Die wichtigsten Arena-Regeln vorweg (offiziell belegt, siehe `../RESEARCH.md`):**
> - In Agent-Mode-Sessions mit verbundenem GitHub-Repo arbeitet der Agent auf einer **Sandbox-Kopie** und liefert Ergebnisse über einen **Working-Branch + Pull Request** — es gibt dort **keinen ZIP-Download des Workspace** (`/download-workspace` gilt nur für Sessions ohne verbundenes Repo).
> - Pro Chat-Session gibt es **nur einen Pull Request**. Nach **Merge oder Close** dieses PRs kann die Session **nicht mehr pushen**, und danach in der Session erstellte Dateien können **nicht mehr gepusht, heruntergeladen oder mitgenommen** werden.
> - Deshalb: **Game Sight immer live in der laufenden Session laufen lassen** (das geht ohne Repo-Push und ohne GitHub-Actions-Artefakte!), die Kontaktblätter mit `read_file` ins Modell laden und dir mit `present_file` zeigen.

## 1. Welche Dateien in dein Repo gehören (klein & sauber)

Zielpfad im Spiel-Repo: **`tools/game-sight/`**

Mindestumfang (empfohlen):
```text
tools/game-sight/
├── see_game.py          # Pflicht — einzige Programmdatei, komplett eigenständig (MIT)
└── LICENSE              # MIT-Lizenztext für Game Sight
```
Optional empfohlen, wenn du die Reproduzierbarkeit im Repo behalten willst:
```text
tools/game-sight/
└── tests/               # tests/run_tests.py + tests/fixtures/ + tests/LICENSE.txt (alle Fixtures sind reine Textdateien!)
```
**Nicht nötig im Repo:** der Ordner `examples/` (nur Beispiel-Bilder für dich hier zum Anschauen) und `.godot` (entsteht ohnehin nicht im Originalprojekt — Game Sight importiert nur auf einer Kopie in `/var/tmp`).

Beispiel-Befehl zum Kopieren aus dem entpackten Game-Sight-Paket in dein Spiel-Repo (nur lokal in der Sandbox-Kopie ausführen):
```bash
mkdir -p tools/game-sight
cp /pfad/zum/game-sight/see_game.py tools/game-sight/see_game.py
cp /pfad/zum/game-sight/LICENSE tools/game-sight/LICENSE
# Optional Tests mitkopieren (reine Textdateien, ca. 35 KB zusammen):
mkdir -p tools/game-sight/tests
cp -r /pfad/zum/game-sight/tests/run_tests.py /pfad/zum/game-sight/tests/fixtures tools/game-sight/tests/
```
Dann im eigenen Arbeitsverzeichnis testen und prüfen, dass die Dateien echt committet werden.

## 2. `.gitignore` sauber halten

Hänge an deine bestehende `.gitignore` an (nicht überschreiben), falls nicht schon vorhanden:
```gitignore
# Game Sight lokale Sichtungs-Ausgaben (falls mal ohne --out im Projekt gestartet):
game_sight_out/
tools/game-sight/game_sight_out/
```
Beachte auch die Standard-Godot-Einträge deines Projekts (`.godot/` gehört üblicherweise ignoriert!). Dass `.godot/` ignoriert ist, ist für Game Sight **kein Problem** — genau deshalb macht Game Sight auf der Kopie `godot --headless --import`!

## 3. `AGENTS.md` ergänzen (sinnvoll, aber nicht allein drauf verlassen)

- Hänge den Inhalt von `repo_templates/AGENTS_SNIPPET.md` an eine **vorhandene** `AGENTS.md` im Repo-Root an (oder lege `AGENTS.md` neu an).
- **Wichtig für Arena Agent Mode:** Der Standard `https://agents.md/` nennt kompatible Coding-Tools (z. B. Codex, Cursor, Gemini CLI, GitHub Copilot), **Arena.ai ist dort nicht gelistet**. Es ist daher **nicht** belegt, dass Arena Agent Mode `AGENTS.md` automatisch in den Kontext lädt.
- Deshalb am zuverlässigsten zusätzlich: **`repo_templates/PROMPT_REPO_SESSION.txt`** in die erste Nachricht einer neuen Agent-Mode-Session (mit GitHub-Repo verbunden) copy-pasten. Das kostet dich 5 Sekunden und funktioniert unabhängig davon, welches Orchestrator-Modell die Session gerade bekommen hat.

## 4. Warum Game Sight selbst nichts ins Git pusht

Game Sight hat bewusst **keinen Push-/Commit-/PR-Code** eingebaut. Der Agent bleibt Herr über deinen Code: Game Sight liefert ihm nur Bilder und Fakten über seinen eigenen Code. Das hält deine Branches und PRs sauber (keine ungewollt eingecheckten `.png`-Screenshots oder `.godot`-Ordner im PR-Diff) und vermeidet Token-/Rechte-Risiken.
