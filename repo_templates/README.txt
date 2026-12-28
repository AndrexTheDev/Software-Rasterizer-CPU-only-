repo_templates/ — fertige Vorlagen für "Weg 2" (Game Sight fest im Spiel-Repo)
================================================================================

Diese Dateien sind zum KOPIEREN in dein Spiel-Repo gedacht (nicht zum Ausführen
hier im Game-Sight-Paket). Reihenfolge = empfohlene Reihenfolge.

1) see_game.py            (Pflicht, liegt eine Ebene über diesem Ordner)
   Ziel: tools/game-sight/see_game.py
   Einzige Programmdatei, nur Python-Standardbibliothek nötig.

2) AGENTS_SNIPPET.md
   Ziel: Inhalt an eine vorhandene AGENTS.md im Repo-Root anhängen
   (oder AGENTS.md neu anlegen). Wirkt nur bei Tools, die AGENTS.md lesen.

3) PROMPT_REPO_SESSION.txt
   Ziel: beim Start einer neuen Agent-Mode-Session als erste Nachricht einfügen.
   Das ist der zuverlässigste Weg, weil er unabhängig vom jeweiligen Modell ist.

4) PROMPT_FUER_CHAT.txt
   Ziel: Nur für "Weg 1" (Game Sight per Chat-Upload, ohne Repo-Einbau).
   Passt zum Upload von GAME_SIGHT_CHAT.md.

5) gitignore_snippet.txt
   Ziel: an die .gitignore deines Spiels anhängen, damit lokale Screenshots
   nicht im Repo landen.

Getestete Kurzfassung des Ablaufs:

    mkdir -p tools/game-sight
    cp see_game.py LICENSE tools/game-sight/
    cat repo_templates/gitignore_snippet.txt >> .gitignore
    # optional: AGENTS.md ergänzen und Prompt beim nächsten Session-Start nutzen

Alle Vorlagen sind MIT-lizenziert (siehe LICENSE). Änderungen an deinem Spiel
nimmt Game Sight nie vor: es arbeitet auf einer Kopie in /var/tmp.
