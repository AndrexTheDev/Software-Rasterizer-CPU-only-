# Game Sight — Damit dein KI-Agent dein Spiel endlich **sieht**

**Game Sight** (`see_game.py`) ist eine fertige, eigenständige Anwendung für **Arena.ai Agent Mode** (genau die Sandbox-Umgebung mit `bash`, Datei-Werkzeugen, `read_file` und `present_file` — und auch lokal nutzbar).
Du gibst sie deinem Agenten einmal — **per Chat-Upload** oder **fest im GitHub-Repo deines Spiels** — und der Agent bekommt **echte Screenshots aus deinem laufenden Spiel**, obwohl die Sandbox **keine Grafikkarte (GPU)** hat.

### Was es sieht (echte Bilder, kein Mockup, kein Ratespiel)
- **Godot-4-Spiele (2D & 3D — GDScript und C#/.NET!):** Importiert die Ressourcen auf einer **isolierten Kopie**, baut C#-Projekte bei Bedarf auf der Kopie mit `dotnet build` (mit automatischer Mono-Godot-Variante und Rootless-.NET-SDK, falls keins installiert ist — alles nur auf der Kopie, dein Repo bleibt sauber!), startet das Spiel in einem virtuellen Bildschirm (Xvfb + OpenGL3 auf Mesa llvmpipe) und nimmt Screenshots auf.
- **Viele Menü-Arten kommen wirklich ins Spiel (3-Stufen-Interaktion, jede Stufe prüft Bild/Szenen-Änderung):**
  1. **Sichtbarer `Button` (`BaseButton`)** (z. B. „SPIEL STARTEN“): echter `InputEventMouseButton` (Down/Up) an der Button-Mitte.
  2. **`TouchScreenButton` (Mobile-Spiele, KEIN `BaseButton`!)**: echte Touch-Ereignisse `InputEventScreenTouch` — live getestet, da Maus-Events hier 0 von 2 mal wirkten und Touch 4 von 4 mal!
  3. **Reine Tastatur-Menüs ohne Buttons**: Klick auf den Inhalt + **Leertaste (`Space`)** bzw. **Eingabetaste (`Enter`)**. Auch bei pausiertem `SceneTree` läuft die Probe weiter (`PROCESS_MODE_ALWAYS`) und meldet dir im Bericht, falls `get_tree().paused` aktiv war.
  Zusätzlich lädt Game Sight eine **Stichprobe weiterer Szenen** direkt in die Engine.
- **HTML5-/Browser-Spiele UND fertige Godot-HTML5-Web-Exporte** (`index.html`, auch wenn dort kein `project.godot` mehr liegt!): Startet lokal einen Webserver auf `127.0.0.1` und nimmt Screenshots mit **Chromium** (Playwright mit SwiftShader-WebGL, oder Fallback direkt über Chromiums Kommandozeile). Wartet bei Godot-Exporten das Lade-Overlay (`#status`) ab, klickt mit **echten Playwright-Mausklicks (`page.mouse.click`)** statt nur JS-`.click()` (damit auch `mousedown`/`pointerdown` ankommen) und schickt Tasten — nach dem Prinzip: *Reagiert das Bild nicht? Dann neuer gezielter Versuch im nicht-leeren Bildbereich!* Sammelt dabei `console.error`, JavaScript-Abstürze (`pageerror`) und **HTTP-404-Pfade fehlender Dateien**.

---

## Beispiele (hier von Game Sight live erzeugt — liegen im Ordner `examples/`)

| Datei in `examples/` | Was zu sehen ist |
|---|---|
| `01_beispiel_2d_startmenue_und_klick.jpg` | Startmenü eines halbfertigen 2D-Raumspiels (Kacheln 1–3). **Kachel 4** nach simuliertem Klick auf „SPIEL STARTEN“: das Spiel ist wirklich in `level_one.tscn` gelandet und die Asteroiden bewegen sich. Dazu `shop.tscn` aus der Stichprobe. |
| `02_beispiel_3d_platformer_mit_szenenstichprobe.jpg` | Offizielles Godot-3D-Spiel **Platformer 3D** (Forward+-Projekt, hier gerendert über `gl_compatibility` auf CPU). Kacheln 1–4: 3D-Gameplay im Canyon. Kachel 5 (`stage`): Level-Geometrie direkt geladen — mit einer von Game Sight transparent ergänzten Übersichtskamera, weil die einzelne Szenendatei keine eigene `Camera3D` enthält. Kacheln 6–7: einzelne Prefabs (`coin`, `enemy`). |
| `03_beispiel_web_html5_spiel_2048.jpg` | Das echte Browser-Spiel **2048** aus einem ZIP geladen (`--zip`), komplettes Spielbrett im Bild (`full_page=True`), nach simulierten Tastendrücken stehen andere Zahlenkacheln im Feld. |
| `beispiel_galerie_fuer_menschen.html` | Die fertige, komplett offline funktionierende Galerie (`galerie.html`), die der Agent dir mit `present_file` im Viewer zeigen kann — alle Bilder sind als Daten-URI eingebettet, es braucht weder Netz noch laufenden Server. |

---

## Warum Spielerleben in Agenten-Sandboxen sonst schiefgeht (und Game Sight das löst)

1. **`.godot/` fehlt auf GitHub.** In Godot-Repos wird `.godot/` fast immer per `.gitignore` ignoriert. Frisch geklont sind zwar `.png`/`.import`-Dateien da, aber **nicht** die fertig konvertierten Dateien in `.godot/imported` -> Texturen/Modelle fehlen oder sind unsichtbar.
   → Game Sight arbeitet auf einer **Kopie** unter `/var/tmp` (auf **Festplatte**, nicht im RAM-Dateisystem `/tmp`!) und führt dort `godot --headless --path <kopie> --import` aus. **Dein Original bekommt kein `.godot` und keine geänderte `project.godot`.**
2. **`--headless` rendert keine echten Bilder.** Der Headless-Modus benutzt in Godot 4 einen Dummy-Viewport ohne echte Framebuffer-Texturen (hier live festgestellt).
   → Für Screenshots nutzt Game Sight **Xvfb** (`xvfb-run`) mit `LIBGL_ALWAYS_SOFTWARE=1`, `--rendering-driver opengl3 --rendering-method gl_compatibility --audio-driver Dummy --windowed`. `--headless` nutzt es nur für den schnellen Import.
3. **`low_processor_mode=true` lässt Screenshots ewig warten** (`control_gallery` lieferte so live 0 Bilder, weil `RenderingServer.frame_post_draw` im Leerlauf nicht feuert!).
   → Der temporäre Probe-Autoload schaltet in seinem `_ready()` **`OS.set_low_processor_usage_mode(false)`** und ist nie auf eine unbegrenzte Screenshot-Wartezeit angewiesen.
4. **Spiel hängt im Startmenü fest.** `InputEventAction("ui_accept")` löst den Start-Button in `dodge_the_creeps` nicht aus.
   → Game Sight schickt **echte Mausklick-Ereignisse** (`InputEventMouseButton` press/release an der Button-Mitte via `push_input` auf den Viewport) an einen sichtbaren `BaseButton` (bevorzugt mit Text wie *Start, Play, Spielen, Continue, Retry*).
5. **Level-Szenen haben selbst keine Kamera3D.** Direkt geladen zeigen sie nur grauen Hintergrund.
   → In der **Szenen-Stichprobe** (nie im normalen Spielstart!) setzt Game Sight eine **temporäre Übersichts-Camera3D + Licht** auf die berechnete Bounding-Box der 3D-Meshes, **wenn** die Szene keine aktive `Camera3D` hat — und schreibt in den Bericht, dass diese Kamera ergänzt wurde.
6. **Halbfertige Spiele crashen, haben Parse-Errors oder hängen in Endlosschleifen.**
   → Jeder Lauf hat eine **harte Zeitbremse**, die beim Timeout die **komplette Prozessgruppe** beendet (keine verwaisten Godot/Xvfb-Prozesse, die weiter RAM fressen!). Bereits gespeicherte Screenshots werden **trotz Abbruch** aus den Dateien rekonstruiert und zu einem Kontaktblatt zusammengebaut. `SCRIPT ERROR`, `Parse Error` (inkl. Datei:Zeile, zugeordnet zur richtigen Szene!), `ERROR:` und fehlende Ressourcen stehen sauber getrennt von harmlosen Exit-Meldungen (`resources still in use at exit`) im Bericht.
7. **Der Agent „sieht“ die Bilder oft gar nicht, behauptet es aber.**
   → `present_file` öffnet eine Datei **nur im Fenster für den Menschen**! Damit **der Agent (das Modell)** die Pixel sieht, muss er die Bilddatei mit seinem Bild-Lese-Werkzeug (**`read_file`**) aufrufen. Genau diese Anweisung steht ganz oben in `BERICHT_FUER_AGENTEN.md` — inklusive **ehrlichem Fallback**: Wenn das Modell von `read_file` kein Bild in den Kontext bekommt, darf es nicht so tun, als hätte es gesehen, sondern sagt es offen und nennt dir die Pfade (`galerie.html`, Kontaktblätter).

---

## Weg 1: Im Chat hochladen (geht sofort — auch mitten in einer laufenden Session!)

Arena-Agent-Mode akzeptiert laut offizieller Hilfe **keine `.zip`- oder `.py`-Dateien** direkt im Chat-Upload (erlaubt sind u. a. `.md`, `.txt`, `.html`, `.png`, `.jpg`, `.json` — Grenze 25 MB pro Datei, 10 MB pro PDF, 50 MB pro Turn; manche Modelle haben engere Limits).
Deshalb ist die fertige Übergabedatei eine **Markdown-Datei (`.md`)**:

> **`GAME_SIGHT_CHAT.md`** (liegt eine Ebene über diesem Paket bzw. in `/home/user/GAME_SIGHT_CHAT.md`, nur ca. 150 KB — weit unter 25 MB)

Sie enthält die Bedienanleitung **und** einen eingebauten Python-Entpacker (Base64-komprimiertes Archiv des gesamten Pakets inkl. `see_game.py`, Tests, Lizenzen und Repo-Vorlagen).

### Schritt für Schritt (dauert 30 Sekunden von dir)

1. Öffne auf Arena **Agent Mode** (am besten `https://arena.ai/agent`, oder Dropdown **Battle Mode → Agent Mode**).
2. Verbinde bei Bedarf dein Spiel-Repo auf der Seite (GitHub-Connector im Menü bei der Nachrichtenbox aktivieren und im Agent Mode den **GitHub**-Toggle auf AN stellen und dein Repo auswählen) — oder arbeite in der Session, in der dein Spiel schon gebaut wird.
3. Klicke auf **„+“** (oder füge die Datei per Copy & Paste ein) und lade **`GAME_SIGHT_CHAT.md`** hoch.
   - Lade für den Chat-Upload **nicht** `game-sight.zip` hoch — `.zip` steht nicht in Arenas offizieller Upload-Formatliste. Die `.zip` ist nur für dich lokal gedacht!
4. Füge in die Nachricht **diesen Prompt** ein (steht genauso auch in `repo_templates/PROMPT_FUER_CHAT.txt`):

```text
Hier lade ich dir Game Sight hoch (Datei GAME_SIGHT_CHAT.md). Es soll dir helfen, mein halbfertiges Spiel WIRKLICH zu sehen.

Bitte mach jetzt Folgendes in genau dieser Reihenfolge:
1. Lies oben in der hochgeladenen GAME_SIGHT_CHAT.md die kurze Agenten-Anleitung und entpacke Game Sight nach /var/tmp/game-sight-tool/ mit dem dort stehenden kurzen Python-/bash-Befehl (falls die .md nicht als Datei auf Platte liegt, schreibe NUR den Python-Block zwischen den Markern per Datei-Schreibwerkzeug nach /var/tmp/gs_unpack.py und starte ihn mit bash).
2. Starte Game Sight gegen mein Spiel, das bereits in deinem Arbeitsbereich liegt (im aktuellen Projekt/Repo per --project . oder --project <unterordner>, oder ohne --project für die Auto-Erkennung; das Spiel in meinem GitHub-Repo liegt schon in deiner Sandbox — du musst --repo NICHT erneut klonen!). Ausgabeordner: --out /home/user/game_sight_out. Ist kein Spiel im Workspace, frage mich nach dem Repo-Namen oder nach einem direkten Download-Link — eine .zip-URL lädt Game Sight mit --zip <https-URL> selbst herunter. Bei Godot-C#-Projekten (.cs / ohne .csproj) wählt Game Sight automatisch die Mono-Godot-Variante, baut auf einer Kopie und fotografiert auch C#-Fehlerliste + Spielbilder.
3. Lies die Datei BERICHT_FUER_AGENTEN.md und lade ALLE dort genannten Kontaktblatt-Bilder (*.jpg bzw. *.png) mit deinem Werkzeug read_file in deinen Kontext! Nur dann siehst DU die Pixel; present_file zeigt Dateien nur mir (dem Menschen) an.
4. Sage mir ehrlich und konkret, was du auf den Bildern tatsächlich SIEHST (Szene, Figuren, Menü, was nach dem Klick / Touch / Leertaste passiert, schwarze/leere Bilder, Script-/C#-Fehler) — mit Kachel-Nummern. Wenn read_file dir keine Bildpixel liefert, sag das offen statt etwas zu erfinden. Bei Canvas-Spielen (z. B. Godot HTML5-Exporten) stehen die Texte nur IM Bild, nicht im DOM — verlasse dich dort auf den Pixelvergleich der Kacheln.
5. Zeige mir danach /home/user/game_sight_out/galerie.html (und gern auch die Kontaktblätter) mit present_file.
6. Wichtig bei verbundenem GitHub-Repo: Erledige das ALLES JETZT in dieser Session, BEVOR ein Pull Request gemerged oder geschlossen wird (nach Merge/Close dürfen laut Arena keine neuen Dateien mehr mitgenommen oder heruntergeladen werden).
```

> **Wenn ein Modell im Chat kein Bild entgegennimmt:** Lass dir `01_kontaktblatt.jpg` (bzw. die Kontaktblätter) zeigen/herunterladen und lade es von Hand in einem neuen Chat hoch, in dem ein bildfähiges Modell antwortet — `.jpg`/`.png` gehören zu den offiziell unterstützten Upload-Formaten!

---

## Weg 2: Im GitHub-Repo deines Spiels hinterlegen (wirkt für künftige Sessions)

Das ist ideal, wenn **alle zukünftigen Agent-Sessions auf diesem Repo** Game Sight automatisch oder auf Knopfdruck benutzen sollen.

### Was du ins Repo legst

Im Ordner `repo_templates/` liegen fertige Vorlagen. Die **eine Pflichtdatei** ist nur:

- **`see_game.py`** — komplett eigenständig (rund 216 KB reiner Python-Quelltext, braucht Pflichtseitig nur die Python-Standardbibliothek; `Pillow` ist schön zum Zusammenbauen der Jpg-Kontaktblätter, aber Game Sight hat einen getesteten Fallback ohne Pillow!).

**Empfohlener Ordner im Repo:** `tools/game-sight/` (so liegt keine Fremddatei mitten in deinem `src/` oder neben `project.godot`).

```text
Dein Spiel-Repo/
├── project.godot                 (oder index.html / deine Spiel-Dateien)
├── .gitignore                    (+ Eintrag: game_sight_out/)
├── AGENTS.md                     (optional: Anhang aus repo_templates/AGENTS_SNIPPET.md)
└── tools/
    └── game-sight/
        ├── see_game.py           (Pflicht!)
        ├── LICENSE               (MIT-Hinweis — guter Stil beim Kopieren)
        └── tests/                (optional: tests/run_tests.py + tests/fixtures/, damit jeder die Suite laufen lassen kann)
```

- `tests/run_tests.py` findet alles relativ zu `__file__` — funktioniert also genauso aus `tools/game-sight/tests/run_tests.py`!
- Lass den Ordner `examples/` (ist nur Beispiel-Bildmaterial zum Angucken hier, ~500 KB) ruhig aus deinem Git-Repo raus — braucht kein Spiel für sich.

### Wie der Repo-Weg im Agent Mode genutzt wird

1. Kopiere `see_game.py` (und `LICENSE`, optional `tests/`) nach `tools/game-sight/` in dein Spiel-Repo und committe/pushe es (oder lass den ersten Agenten das für dich machen!).
2. Optional: Ergänze in der `.gitignore` deines Spiels `game_sight_out/` (schadet nicht, auch wenn Game Sight standardmäßig mit `--out /home/user/game_sight_out` sowieso **außerhalb** des Repo-Arbeitsbaums schreibt!).
3. Du kannst den Text aus `repo_templates/AGENTS_SNIPPET.md` an eine vorhandene **`AGENTS.md`** im Repo-Root anhängen (bzw. `AGENTS.md` anlegen, die existierende Datei nicht überschreiben!).
   - **Ehrlicher Hinweis zur Wirkung von `AGENTS.md`:** Nach `https://agents.md/` ist das ein offener Standard für Tools wie Codex, Cursor, Gemini CLI, GitHub Copilot usw. — **Arena.ai ist in der offiziellen Liste dort nicht genannt.** Verlass dich bei Arena deshalb nicht darauf, dass `AGENTS.md` automatisch ins Modell geladen wird!
4. **Sicherer Weg in jeder neuen Agent-Mode-Session auf diesem Repo** (GitHub-Connector verbunden und GitHub-Toggle AN, dein Repo ausgewählt):
   Füge den kurzen Prompt aus `repo_templates/PROMPT_REPO_SESSION.txt` in die erste Nachricht ein:

```text
Bitte benutze das im Repo liegende Werkzeug "Game Sight" (in tools/game-sight/see_game.py), um mein Spiel wirklich zu sehen.

Führe in der Sandbox aus:
python3 tools/game-sight/see_game.py --project . --out /home/user/game_sight_out
(Falls dein Godot-Projekt bzw. deine index.html in einem Unterordner liegt, setze --project <pfad> — oder lass --project weg für Auto-Erkennung.)

Danach:
1. Lies /home/user/game_sight_out/BERICHT_FUER_AGENTEN.md.
2. Lade die dort genannten Kontaktblatt-Dateien (*.jpg bzw. *.png) mit deinem Tool "read_file" in deinen eigenen Kontext! Nur read_file zeigt DIR die Bildpixel; present_file zeigt sie nur mir (Menschen).
3. Beschreibe mir ehrlich mit Kachel-Nummern, was du siehst und welche Fehler auftauchen. Falls read_file dir keine Bilder in den Kontext lädt, behaupte nicht, du hättest gesehen — sag es offen.
4. Öffne mir mit present_file die Datei /home/user/game_sight_out/galerie.html.
5. Erledige das in dieser Session, BEVOR du einen Pull Request erstellst bzw. bevor irgendein PR gemerged oder geschlossen wird.
```

> **Warum keine GitHub-Actions-Artefakte als Haupthilfe?**
> Laut Arenas offizieller Coding-Doku bekommst du in Repo-Sessions Ergebnisse über Working-Branch und Pull Request (max. 1 PR pro Chat-Session) und **keinen Workspace-ZIP-Download**. Nach Merge oder Close eines PRs kann die Session laut Doku **nicht mehr pushen** und danach erstellte Dateien **nicht mehr gepusht, heruntergeladen oder mitgenommen** werden. Und der Download von GitHub-CI-Artifacts erfordert zusätzlich ein Token (ohne Token lief der API-Artifact-Download in unserem Test live auf `401`).
> Direkt in der laufenden Session rendern → `read_file` → `present_file` ist deshalb der zuverlässigste Weg.

---



Einfach aufzurufen mit `python3 see_game.py`:

```bash
# 1) Spiel in einem lokalen Ordner (im Workspace):
python3 see_game.py --project /home/user/mein-spiel

# 2) Ohne --project: Sucht automatisch im aktuellen Arbeitsverzeichnis und /home/user nach project.godot bzw. index.html/package.json:
python3 see_game.py

# 3) Öffentliches GitHub-Repo (Kurzform OWNER/REPO oder volle URL):
python3 see_game.py --repo OWNER/REPO --ref main
# Bei Repos mit mehreren Beispielen (Monorepo): gewünschten Unterordner direkt wählen!
python3 see_game.py --repo godotengine/godot-demo-projects --project 2d/dodge_the_creeps
# (Hinweis: große Sammelrepos wie godot-demo-projects sind beim Klonen groß — im normalen Projekt-Repo ist das kein Problem.)

# 4) Spiel als ZIP-Datei (lokal, per https://- oder file://-URL ODER als Base64-codiertes ZIP in einer .txt):
python3 see_game.py --zip /pfad/zum/spiel.zip
python3 see_game.py --zip "https://github.com/BENUTZER/REPO/archive/refs/heads/main.zip"
# (Praktisch für direkte ZIP-Links, denn .zip darf man zwar nicht in Arenas Chat-Upload stecken,
#  aber der Agent in der Sandbox kann einen solchen Link per --zip direkt von GitHub herunterladen!)
# Auch hier kann man einen Unterordner im ZIP gezielt auswählen:
python3 see_game.py --zip /pfad/zum/spiel.zip --project spiele/alpha

# 5) C#/.NET-Projekt (Godot mit C#): funktioniert ohne Sonderparameter über den normalen Start!
python3 see_game.py --project /pfad/zum/csharp-spiel --out /home/user/game_sight_out

# 5) Web-Modus oder Godot-Modus erzwingen:
python3 see_game.py --project . --engine web
python3 see_game.py --project . --engine godot
```

`--repo` klont **immer in eine temporäre Kopie** unter `/var/tmp/game_sight_work` — Game Sight pusht niemals etwas auf GitHub und schreibt niemals in dein Originalprojekt.

### Private GitHub-Repos

- **Der beste Weg in Arena Agent Mode ist der ohne Token:** Verbinde GitHub über den offiziellen Connector und schalte das GitHub-Repo in der Session AN. Arena legt eine **Sandbox-Kopie deines Repos** bereit (auch private Repos!). Lass Game Sight auf diese lokale Kopie zeigen (`--project .` bzw. `--project <unterordner>`) — dann brauchst du **kein Passwort und keinen API-Token im Chat**.
- Für eigenständige `--repo https://...`-Aufrufe außerhalb der verbundenen Arbeitskopie unterstützt Game Sight optional die Umgebungsvariable **`GITHUB_TOKEN`** (oder einen eigenen Variablennamen via `--token-env NAME`): Das Token wird nur im `git`-HTTP-Header verwendet und **überall** entschärft (Logs, Konsole, `BERICHT_FUER_AGENTEN.md`, `report.json`, `galerie.html`) — auch Zugangsdaten, die direkt in einer URL stehen (`https://user:token@github.com/…`). Mit `--no-token` unterdrückst du jegliche Token-Verwendung.
- **Ehrliche Grenze unserer Live-Tests:** Für dieses Projekt hatten wir kein echtes Nutzer-GitHub-Token. Öffentliches `git clone` haben wir live gegen GitHub getestet; das Pushen auf echte Nutzer-Repos oder private Repos per Nutzer-OAuth haben wir nicht live ausgeführt (Details in `RESEARCH.md`).

---

## Was beim Durchlauf konkret passiert

### A) Godot (`project.godot` vorhanden)

1. **Erkennung:** Liest `project.godot` (`config/name`, `run/main_scene`, `config/features` → Minor-Version z. B. `4.7`, `viewport_width/height`, `run/low_processor_mode`, `rendering_method`, `.csproj` / C#-Feature / `*.cs`-Skripte) und sammelt alle `.tscn`-Szenen (priorisiert: Level/Welten → Menüs/HUDs → Einzel-Prefabs wie `player` oder `bullet`).
2. **Engine-Binary (`ensure_godot_binary`):**
   - **Für GDScript-Projekte:** Nimmt `--godot-bin` oder `GODOT_BIN`, falls angegeben; sonst `godot`/`godot4` im `PATH`; sonst Auto-Download von `https://github.com/godotengine/godot/releases/download/<tag>/Godot_v<tag>_linux.x86_64.zip` (Tag über `git ls-remote --tags https://github.com/godotengine/godot`, kein `api.github.com`-Rate-Limit).
   - **Für C#/.NET-Projekte:** Muss eine **Mono/.NET-Build** (`Godot_v<tag>_mono_linux_x86_64.zip` — Unterstrich in `linux_x86_64` im Archivnamen, Binary `..._mono_linux.x86_64` mit Punkt plus `GodotSharp/`-Ordner daneben!) sein. Eine per `GODOT_BIN` gesetzte Nicht-Mono-Build erkennt Game Sight an der `--version`-Ausgabe und weicht für C# automatisch auf die Mono-Variante aus (sofern du `--godot-bin` nicht ausdrücklich erzwungen hast — dann warnt der Bericht deutlich).
   - Cache liegt auf **Festplatte** (`work_base/godot_cache`), nicht im RAM-tmpfs `/tmp` und nicht in deinem Repo. Fallback-Tags (`4.3-stable`, `4.4.1-stable`, `4.5.2-stable`, `4.6.3-stable`, `4.7.2-stable`) wurden per HTTP `206` bestätigt.
3. **Kopie, Import und C#-Build (alles NUR auf der isolierten Kopie!):** Kopiert alles außer `.git`, `.godot`, `node_modules`, `game_sight_out*` nach `/var/tmp/game_sight_work/run_.../isolated_copy`, setzt isoliertes `HOME`/`XDG_*` und `TMPDIR` auf Festplatte, führt `godot --headless --path <kopie> --import` aus. **Bei C#-Projekten zusätzlich** (live gelöst in v1.1.0):
   - `dotnet` (.NET SDK) suchen im `PATH` oder Cache, sonst (sofern `--no-dotnet-install` nicht gesetzt ist) über Microsofts offizielles `dotnet-install.sh` rootless nach `work-dir/dotnet_sdk` installieren (Download ca. 200 MB beim ersten Mal, Kanal `8.0` bzw. `10.0` für Godot 4.8+).
   - Liegt **keine `.csproj`** im Wurzelordner (viele unfertige Repos!), wird auf der Kopie eine passende `<Projektname>.csproj` (`Godot.NET.Sdk/<version>`, `net8.0` bzw. `net10.0` für Godot 4.8+) erzeugt.
   - **Wichtigster Hebel (aus Godot-Quelltext & live bewiesen):** In `project.godot` **auf der Kopie** wird `[dotnet] project/assembly_name="<AssemblyName>"` gesetzt — sonst sucht Godot die DLL nach `application/config/name` statt nach der echten Assembly! *(Quelltext: `modules/mono/utils/path_utils.cpp`.)*
   - `dotnet build <datei>.csproj -c Debug -m:1 -p:UseSharedCompilation=false --nologo` läuft mit RAM-Schonparametern und MSBuild-Node-Deaktivierung; `Godot.NET.Sdk` legt die fertige DLL automatisch in `.godot/mono/temp/bin/Debug/<Assembly>.dll`, genau wo Mono-Godot sie sucht. C#-Compilerfehler (`CSxxxx`) werden extrahiert und im Bericht gelistet — und Game Sight startet danach **trotzdem**, um zu zeigen, was ladbar ist!
4. **Autoload nur in Kopie:** Schreibt `game_sight_probe.gd` in die Kopie und trägt `GameSightProbe="*res://game_sight_probe.gd"` sauber unter `[autoload]` ein (hängt an bestehende Sektion an — nie zwei `[autoload]`-Sektionen!).
5. **Rendern mit echten Pixels (nie mit `--headless`):**
   - Aufruf über `xvfb-run -a -s "-screen 0 1920x1200x24" ... godot --path <kopie> --audio-driver Dummy --windowed --rendering-driver opengl3 --rendering-method gl_compatibility --resolution WxH -- <probe-args>`.
   - `LIBGL_ALWAYS_SOFTWARE=1` zwingt Mesa llvmpipe (CPU-OpenGL 4.5). Auflösung behält das Seitenverhältnis deines Projekts (z. B. bleibt 480×720 hochkant, 4K wird proportional auf max. 1280 px Breite reduziert). Kein `--fixed-fps` (das hat in Tests bei 3D-Software-Rendering zu massiven Verzögerungen geführt).
6. **Drei Sichtweisen (alle standardmäßig an):**
   - **Hauptlauf ohne Klick (`start`):** Screenshots an Frames aus `--frames` (Default `8,40`). Beobachtet auch automatisch laufende Demos.
   - **Klicklauf (`click`) mit gestaffelter Interaktion:** Neuer, sauberer Prozess. Ab `--click-frame` (Default 16) versucht Probe in Stufen, jeweils nach 12 Frames geprüft, ob sich Szenenpfad oder sichtbare UI-Texte geändert haben (sobald etwas reagiert, wird **nicht** blind weitergedrückt!):
     - **Stufe 1:** Sichtbaren `BaseButton` (Start/Play-Wörter bevorzugt) per `InputEventMouseButton` bedienen — oder, falls kein `BaseButton` sichtbar ist, einen sichtbaren **`TouchScreenButton`** per **`InputEventScreenTouch`** (`index=0`, Down, 2 Frames später Up) treffen — oder falls auch keiner da ist, ins Fenster klicken.
     - **Stufe 2** (wenn Stufe 1 keine Änderung an Szene/UI-Text bewirkt hat): zusätzlich **`Leertaste` (`ui_accept` per `InputEventKey` mit `keycode` und `physical_keycode`)** senden (plus Klick, falls noch kein Touch erprobt wurde).
     - **Stufe 3** (wenn weiterhin keine Änderung): **`Eingabetaste` (`Enter` / `ui_accept`)** senden.
     Der Probe-Autoload läuft mit `PROCESS_MODE_ALWAYS` (damit Eingaben auch bei `get_tree().paused=true` ankommen; solche Pausen werden im Bericht vermerkt). Bilder bei `--click-frames` (Default `10,50` = vorher/nachher; nötige Nachher-Shots werden automatisch eingeplant!). Klick-Infos (welcher Button, welcher Typ, Text, Position, ob Touch oder Space) stehen im Bericht.
   - **Szenen-Stichprobe (`stichprobe`):** Lädt bis zu `--scene-limit` (Default 5) weitere `.tscn`-Szenen direkt hintereinander (`change_scene_to_file`) und schießt je ein Bild — wenn eine Szenendatei nicht lädt (`error != OK`), wird ihre Godot-Fehlermeldung (`error_string`) mit Szene verknüpft; Fehler zwischen den Szenen-Markern werden genau dieser Szene zugeordnet. 3D-Szenen ohne eigene Kamera bekommen die erwähnte temporäre Übersichtskamera samt Hinweis im Bericht.
7. **Robuste Notbremsen:** Interne Zeitbremse (`--gs-max-ms`) + äußere Prozessgruppen-Kill-Bremse (`--main-timeout` Default 50 s je Lauf, `--scene-timeout` Default 80 s für die Stichprobe) + Szenen-Stichprobe wechselt spätestens nach `--per-scene-ms` (Default 3200 ms) selbst dann weiter, wenn eine 3D-Szene wegen CPU-Rendern nur 2 FPS schafft.
8. **Fehler-Triage:** Trennt `script_error`, `parse_error`, `user_error`, `engine_error` und fehlende Ressourcen (`Failed loading resource: res://...`) von harmlosen Godot-Beenden-Randmeldungen (`2 resources still in use at exit`, `libpng warning`).

### B) Web / HTML5 (`index.html` oder `package.json`)

- Arbeitet auf Kopie ohne `node_modules` (daher werden npm-Pakete in der Kopie installiert, falls nötig).
- Erkennt Vite-Projekte (`"vite"` in dependencies/devDependencies/scripts) automatisch und baut sie in der Kopie mit `npm install --no-audit --no-fund` + `npm run build` (`dist/index.html`); liegt schon ein fertiges `dist/` oder `build/` da, wird es direkt ausgeliefert (auch ohne `index.html` im Root). Nutzer können npm-Registry-Zugriff brauchen.
- Startet internen HTTP-Server auf **`127.0.0.1:<zufälliger Port>`** (aus Sicherheitsgründen nicht nach außen offen — Playwright läuft im selben Rechner). Bei `.wasm`/`.pck` (z. B. Godot-Web-Export) schaltet er automatisch `Cross-Origin-Opener-Policy` / `Cross-Origin-Embedder-Policy` (COOP/COEP) für SharedArrayBuffer ein (kann auch mit `--web-coop-coep` erzwungen werden).
- **Playwright-Modus (Hauptweg):** Nutzt Python-`playwright`, sucht den Chromium-Pfad automatisch in:
  - `--chrome` / `CHROME_PATH`,
  - `/opt/playwright/browsers/chromium-*/chrome-linux64/chrome` (höchste Versionsnummer — genau der Ort, an dem Chromium hier vorinstalliert ist, während Playwrights Default-Ordner `~/.cache/ms-playwright` oft leer ist!),
  - gängigen Playwright-Caches und `PATH` (`chromium`, `google-chrome` …).
  - Startet Chromium mit `--no-sandbox --disable-dev-shm-usage --use-gl=angle --use-angle=swiftshader --enable-unsafe-swiftshader` (WebGL läuft auf CPU-Software gerendert!).
  - **Warte auf den Engine-Start bei Web-Exporten:** Hat die Seite ein Godot-Ladeoverlay `#status`, wartet Game Sight (bis `--web-boot-timeout`, Default 40 s), bis dieses abgebaut/verborgen wurde, bevor Bild 1 kommt (sonst würde man nur einen Ladebalken fotografieren!).
  - Macht 3 `full_page=True`-Screenshots: früh geladen, nach Warten, **nach Interaktion**. Dabei werden jetzt **echte Playwright-Mausklicks (`page.mouse.click`)** auf einen sichtbaren Start/Play-Button im DOM (Koordinaten aus `getBoundingClientRect()`) oder in den tatsächlich gerenderten (nicht grauen) Inhaltsbereich verwendet — kein reines JS `el.click()`, damit auch `mousedown`/`pointerdown` ankommen! Ändert das Bild sich dadurch nicht (Pixel-Vergleich zweier Viewport-Bilder), folgt automatisch ein zweiter gezielter Klick + **`Space`** + **`ArrowUp`**.
  - Liest DOM-Text (`innerText`) und `<canvas>`-Anzahl aus, berechnet die **Bildänderung (`web_diff_pct`)** zwischen den Shots und fängt `pageerror`, `console.error` (mit URL!), fehlgeschlagene Requests und HTTP ≥ 400 ein. `favicon.ico`-404er werden nicht als Fehler aufgeblasen. **Wichtig für Canvas-Spiele (z. B. Godot-Web-Export):** Deren Texte werden im Canvas gezeichnet, `innerText` ist leer. Der Bericht weist dich deshalb ausdrücklich darauf hin, das Urteil auf dem echten Vorher/Nachher-Bild (Kacheln 2 ↔ 3) zu treffen, und warnt, wenn nach der Interaktion fast kein Pixelunterschied entstand.
- **Fallback ohne Python-`playwright`:** Startet das gefundene Chromium direkt per CLI mit `--headless=new --no-sandbox --user-data-dir=<frischer Ordner auf Festplatte>` + `--screenshot` (`--virtual-time-budget`). Live nötig gemacht, weil Chrome ohne `--user-data-dir` hier mit `Failed to create headless user data directory container` mit Exit 1 abbrach! Der CLI-Fallback macht Screenshots, kann aber nicht interaktiv klicken oder `console.error` auslesen — das steht dann transparent im Bericht.

---

## Die fertigen Dateien in deinem Ausgabeordner (Default `./game_sight_out`)

| Datei / Ordner | Wozu | Für wen |
|---|---|---|
| `01_kontaktblatt.jpg` (ggf. `02_...`) | Bis zu 9 beschriftete Bilder pro Blatt (~1300 px breit, gute Lesbarkeit für Vision-Modelle und kleines Token-Budget; Limit ist offiziell 25 MB/Upload — dieses ist meist 50–150 KB!). | **Agent** (mit `read_file` laden) & Mensch |
| `shots/*.png` | Einzelbilder in voller Auflösung — super, wenn auf dem Kontaktblatt eine kleine Schrift unklar ist. | Beide |
| `BERICHT_FUER_AGENTEN.md` | Konkrete Anleitung an den Agenten, Legende der Kachel-Nummern inkl. aus der Engine ausgelesener UI-Texte, aktiver Szenenpfad, Pixeländerungs-Prozentwerten, Gruppentabelle aller Szenen, Fehler nach Art und Szene sortiert, Pfad für `galerie.html`. | **Agent** |
| `galerie.html` | Offline-HTML-Galerie mit **eingebetteten** Bildern und aufklappbaren Fehlerblöcken. Funktioniert auch im Vorschau-iframe von Arena (kein externes CSS/JS, keine lokalen Bildpfade, die im iframe scheitern würden!). | **Mensch** (per `present_file` öffnen) |
| `report.json` | Komplette strukturierte Daten (alle Pfade, Fehler, Hinweise, Metriken, `cam_note`, UI-Texte). | Agent / Weiterverarbeitung |
| `logs/` | Vollständige Godot-Logs (`import.log`, `run_start.log`, `run_click.log`, `run_stichprobe.log`), ggf. `npm_install.log`, `npm_build.log` bzw. `chrome_cli_*.log`. | Debugging |

`BERICHT_FUER_AGENTEN.md` erklärt außerdem, falls ein Repo/ZIP **mehrere Spiele** enthielt, welche anderen Projektordner noch gefunden wurden und wie man sie mit `--project` gezielt ansehen kann.

---

## Alle Kommandozeilen-Optionen im Überblick

Hilfe jederzeit kompakt abrufbar: `python3 see_game.py --help`

| Option | Bedeutung |
|---|---|
| `--project PFAD` | Projektordner oder `project.godot` im Workspace (bei `--repo`/`--zip`: **Unterordner relativ zum Repo/ZIP**, um eines von mehreren Spielen gezielt zu wählen). |
| `--repo URL oder OWNER/REPO` | Öffentliches Git-Repository klonen (oder intern mit Token via `GITHUB_TOKEN`). |
| `--ref BRANCH` | Branch/Tag für `--repo`. |
| `--zip DATEI_ODER_URL` | Pfad zur ZIP des Spiels, **`https://…`- oder `file://`-URL** (lädt Game Sight selbst per curl in den Arbeitsordner herunter) oder Textdatei mit Base64-ZIP. |
| `--engine {auto,godot,web}` | Engine automatisch erkennen (Standard) oder erzwingen. |
| `--out PFAD` | Ausgabeordner (Empfehlung in Arena: `/home/user/game_sight_out` — persistent im Workspace und außerhalb des Repo-Branches!). |
| `--work-dir PFAD` | Basis für Arbeitskopien/Godot-Binary-Cache (Standard: automatisch bevorzugt `/var/tmp/game_sight_work` auf Festplatte). |
| `--keep-work` | Arbeitskopien nach dem Lauf behalten (Debuggen). Standard: Arbeitskopien werden aufgeräumt, Binary-Cache bleibt. |
| `--godot-bin PFAD` | Bestehende Godot-Binary nutzen (verhindert Download). |
| `--godot-version TAG` | Z. B. `4.5` oder `4.7.2-stable` erzwingen. |
| `--rendering-method {gl_compatibility,forward_plus,mobile}` | Standard `gl_compatibility` (empfohlen auf CPU!). `forward_plus` versucht Vulkan (siehe Warnung unten). |
| `--rendering-driver DRIVER` | Manueller `--rendering-driver` Override für Godot. |
| `--resolution WxH` | Default `auto` (Projektgröße, Seitenverhältnis beibehalten, maximal 1280 px breit). |
| `--import-timeout SEK` | Zeitlimit für `--import` (Default 180 s). |
| `--csharp-timeout SEK` | Zeitlimit für den `dotnet build`-Lauf bei C#-Projekten auf der Kopie (Default 180 s). |
| `--no-dotnet-install` | Kein automatischer Download von .NET SDK 8 über `dotnet-install.sh`, falls kein `dotnet` im `PATH` ist. |
| `--skip-import` | Import überspringen (meist nicht empfohlen). |
| `--frames LIST` | Frames ohne Klick (Default `8,40`). |
| `--main-timeout SEK` | Harte maximale Laufzeit pro Hauptspiel-Durchlauf (Default 50 s). |
| `--no-click` | Klick-Durchlauf weglassen. |
| `--click-frame N` | Frame des Button-Klicks (Default 16). |
| `--click-frames LIST` | Screenshot-Frames im Klicklauf (Default `10,50`). |
| `--no-scenes` / `--scene-limit N` | Szenen-Stichprobe abschalten bzw. Anzahl weitere Szenen (Default 5). |
| `--scene-timeout SEK` | Harte Zeitgrenze für gesamte Stichprobe (Default 80 s). |
| `--per-scene-frames N` / `--per-scene-ms MS` | Max. Wartezeit pro Szene in Frames bzw. Wandzeit-Millisekunden (Default `22` bzw. `3200`). |
| `--web-size WxH` | Browser-Viewport (Default `1100x850`; Screenshots werden mit `full_page=True` gemacht). |
| `--web-nav-timeout SEK`, `--web-first-wait-ms`, `--web-second-wait-ms`, `--web-after-input-ms` | Feineinstellung der Web-Wartezeiten. |
| `--web-coop-coep` | COOP/COEP-Header immer senden (Standard: auto bei `.wasm`/`.pck`). |
| `--web-boot-timeout SEK` | Maximale Zeit (Default 40 s), auf die Godot-/Web-Ladeoverlay (`#status`) abgebaut wird, bevor der erste Screenshot kommt. |
| `--chrome PFAD` | Explizites Chromium-Binary. |
| `--token-env NAME`, `--no-token` | Token-Quelle für private `--repo`-Klone festlegen bzw. Token-Verwendung abschalten. Das Token wird **nie** als Kommandozeilen-Argument übergeben (nur per `GIT_CONFIG_*`-Umgebung an genau diesen git-Prozess) und in **allen** Ausgaben redigiert. |
| `--no-home-search` | Auto-Suche ohne den zusätzlichen Blick nach `/home/user` (nur aktuelles Arbeitsverzeichnis) — schneller in großen Workspaces. |

---

## Neue Funktionen — v1.2.0 & v1.3.0 — noch einfacher für KI-Agenten

Game Sight v1.2.0 brachte sechs neue Befehle; v1.3.0 ergänzt zwei weitere (--dry-run, --json-check). Insgesamt acht Befehle senken den Aufnahmeaufwand für KI-Agenten stark:

**Neu in v1.3.0:**

- `--dry-run` — **QUELLE PRÜFEN OHNE AUFNAHME**: Quellen-Vorbereitung, Engine-Erkennung und Start-Check — aber **KEINE Screenshots**. Ideal, um vor dem eigentlichen Lauf zu prüfen, ob das Projekt startklar ist (schnell und preiswert). Bei lokalen Projekten legt er **nichts** an — weder Arbeits- noch Ausgabeordner (v1.4.39).
- `--json-check` — **Health-Check als Machine-Readable JSON** (statt Tabelle) — für Agenten, die den Umgebungsstatus programmatisch verarbeiten.

| Befehl | Was er macht |
|---|---|
| `--check` | **Umgebungs-Health-Check**: prüft in Sekunden Godot, dotnet, Chromium, Pillow, Playwright, git und Festplatte — und sagt exakt, was fehlt und welche Fallbacks gelten. **Empfohlen als ERSTES Schritt vor einem Lauf.** |
| `--guide` | Nach dem Lauf eine **strukturierte, nummerierte Anweisung** an den Agenten ausdrucken (was mit `read_file`/`present_file` zu tun ist). |
| `--quick` | **Schneller Lauf**: weniger Frames (1,20), keine Szenen-Stichprobe, kürzere Timeouts — ideal für erste Einblicke. |
| `--list-projects` | **Alle gefundenen Projekte auflisten** und abbrechen — damit `--project` das richtige gewählt wird. |
| `--json-summary` | **Machine-Readable-Zusammenfassung** (JSON) in die Konsole ausgeben — ideal für Agenten, die Ergebnisse programmatisch verarbeiten. Enthält seit v1.4.57 auch `warnings_count`, `warnings` und `broken_shots` (die Zusammenfassung darf nicht weniger sagen als der Bericht). |
| `--version` | Version ausgeben und abbrechen. |

Der Standard-Ausgabeordner ist persistent (nicht im flüchtigen `/tmp`): auf Linux `/home/user/game_sight_out`,
auf macOS `~/game_sight_out`, auf Windows `%LOCALAPPDATA%/game_sight_out`. Mit `--out` oder `GAME_SIGHT_OUT`
übersteuerbar.

## Neu in v1.4.60 — ein Teil-Fingerabdruck ist kein vollständiger Beleg (574 Kern-Tests)

| Bereich | Was v1.4.60 bringt |
|---|---|
| **Gefunden: „nicht verändert“ trotz abgebrochenem Vergleich** | `original_tree_fingerprint()` bricht bei **200 000 Dateien** ab (`truncated: True`). Der Bericht schrieb trotzdem „Dein Originalprojekt wurde **nicht** verändert (geprüft: Fingerabdruck vor und nach dem Lauf identisch — N Dateien …)“. Bei einem riesigen Projekt deckte der Beleg nur den Anfang ab. |
| **Korrigiert (Aussage an den Beleg gebunden)** | Bei Abbruch heißt es „Der **verglichene Teil** deines Originalprojekts ist unverändert … **Aber:** der Fingerabdruck ist bei 200 000 Dateien abgebrochen — nur dieser Teil wurde verglichen, der Rest deines Projekts **nicht**.“ Mit vollständigem Fingerabdruck bleibt der starke Satz. |
| **Korrigiert (Warnung)** | Zusätzlich eine Warnung in Abschnitt 3, damit der Vorbehalt nicht nur in der Kopfzeile steht. |
| **5 neue Tests** | `TestTruncatedFingerprintIsNoProof`: Teil-Beleg behauptet nicht das ganze Projekt · Abbruch wird benannt · vollständiger Fingerabdruck behält den starken Satz · Warnung im Bericht · Kopfzeile nutzt den vorsichtigen Satz. |

## Neu in v1.4.59 — der Wiederhol-Befehl erzeugt denselben Lauf (569 Kern-Tests)

| Bereich | Was v1.4.59 bringt |
|---|---|
| **Gefunden: der Befehl im Bericht startete einen anderen Lauf** | Gedruckt wurde `python3 see_game.py --project … --out …` — ohne `--engine` und ohne `--quick`. Wer ihn kopierte, startete einen vollen Godot-Lauf statt des schnellen Web-Laufs: andere Bilder, andere Fehler, andere Laufzeit. Der Bericht versprach eine Wiederholung, die es nicht war. |
| **Korrigiert** | Der Befehl enthält jetzt die Lauf-Art: `--engine web --quick --out …`. Das ist genau der Lauf, dessen Bericht darüber steht. |
| **5 neue Tests** | `TestReplayCommandIsFaithful`: `--engine` im Befehl · `--quick` bei Schnellmodus · **kein** `--quick` ohne Schnellmodus · genau eine Befehlzeile · Pfad ist der echte `--out`-Ordner. |

## Neu in v1.4.58 — „Alle Einzelbilder“ nur, wenn es welche gibt (564 Kern-Tests)

| Bereich | Was v1.4.58 bringt |
|---|---|
| **Gefunden: ein Ordner voller Bilder, die nie existierten** | Abschnitt 6 ist die Liste, die der Agent dem Menschen zeigt. Bei einem Lauf ohne ein einziges Bild stand dort „**Alle Einzelbilder in Originalgröße:** `…/shots`“ — ein Versprechen auf einen Ordner voller Bilder. Und im guten Fall fehlte jede Zahl, sodass niemand wusste, wie viele Dateien dort liegen. |
| **Korrigiert** | Ohne eigene Bilder: „**Keine eigenen Einzelbilder:** `…/shots` ist leer (bzw. existiert nicht) — es gibt hier nichts zu öffnen.“ Mit Bildern: „Alle Einzelbilder in Originalgröße **(N Datei(en))**“. |
| **Regression geprüft** | Der v1.4.48–50-Text für fremde Bilder („`shots/` ist NICHT der Stand dieses Laufs“) bleibt unverändert — der Test prüft beide Ausschlüsse. |
| **5 neue Tests** | `TestShotsBulletTellsTheTruth`: kein Versprechen ohne Bilder · Zahl bei Bildern · Pfad bleibt · alter Fremd-Text unangetastet · echter Lauf ohne Browser behauptet nichts. |

## Neu in v1.4.57 — die Maschinen-Zusammenfassung verschwieg die Vorbehalte (559 Kern-Tests)

| Bereich | Was v1.4.57 bringt |
|---|---|
| **Gefunden: `--json-summary` meldete „nichts los“, während der Bericht warnte** | Die Zusammenfassung ist der Vertrag für Agenten, die programmatisch auswerten. Sie nannte `problems_count: 0` und sonst nichts — kein Wort davon, dass `logs/` leer war, Logs aus einem früheren Lauf dalagen oder Bilder fremd/kaputt waren. Wer nur sie liest, hält den Lauf für unauffällig. |
| **Korrigiert (Warnungen im JSON)** | Neue Felder `warnings_count`, `warnings` (dieselben Texte wie im Bericht, auf 20 begrenzt) und `broken_shots`. Die Zusammenfassung darf nicht weniger sagen als der Bericht. |
| **5 neue Tests** | `TestJsonSummaryCarriesWarnings`: Felder vorhanden · Warnungen identisch mit `report.json` · keine „weiße Weste“ bei vorhandenen Warnungen · `screenshots_count` deckt sich mit dem Bericht · Zusammenfassung bleibt reines JSON mit der aktuellen Version. |

## Neu in v1.4.56 — keine leeren Versprechen im Bericht (554 Kern-Tests)

| Bereich | Was v1.4.56 bringt |
|---|---|
| **Gefunden: der Bericht forderte zum Laden nicht existierender Bilder auf** | Ohne eigene Einzelbilder stand in Abschnitt 1 „Versuche für diese Einzelbilder `read_file`:“ — und darunter nichts. Abschnitt 6 versprach „**Kontaktblatt-Dateien (zum Herunterladen …)**“, ebenfalls ohne eine einzige Datei. Ein Agent, der der Anleitung folgt, sucht Dateien, die nie existierten. |
| **Korrigiert (Abschnitt 1)** | Ohne eigene Bilder: „**Es wurden KEINE eigenen Einzelbilder erzeugt** — es gibt also nichts mit `read_file` zu laden. … behaupte nichts Gesehenes!“ Mit Bildern, aber ohne Blatt, bleibt die Lese-Aufforderung samt Pfaden (Gegenfall geprüft). |
| **Korrigiert (Abschnitt 6)** | Ohne Blätter: „**Kontaktblätter:** keine — es wurden keine Bilder aufgenommen“ bzw. „das Kontaktblatt konnte nicht erzeugt werden (Grund unter Auffälligkeiten)“. Mit Blatt bleibt die Download-Überschrift mit ihren Pfaden. |
| **6 neue Tests** | `TestNoEmptyPromises`: keine Lese-Aufforderung ohne Bilder · keine Download-Überschrift ohne Blätter · Grund wird genannt · Bilder ohne Blatt behalten die Aufforderung · echtes Blatt behält die Überschrift · echter Lauf ohne Browser verspricht nichts. |

## Neu in v1.4.55 — eine 0-Byte-PNG ist kein Screenshot (548 Kern-Tests)

| Bereich | Was v1.4.55 bringt |
|---|---|
| **Gefunden: kaputte Bilddateien zählten als Screenshots** | Ein mitten im Schreiben abgebrochener Lauf (oder eine volle Platte) hinterlässt 0-Byte-PNGs. Sie wurden als „echte Screenshots“ gezählt, im Kopf des Berichts geführt und in der Galerie als Kachel angeboten — ein Agent, der sie öffnet, sieht nichts und hält das Spiel für leer. |
| **Korrigiert (Datei ≠ Bild)** | Ein Bild zählt nur, wenn die Datei **Inhalt** hat; 0-Byte- oder unlesbare Dateien fliegen aus `with_img`, der Zählung, dem Kontaktblatt und der Galerie. Sie stehen stattdessen mit Namen im Bericht: „**1 aufgenommene Bilddatei(en) sind 0 Byte oder nicht lesbar** (…) — behandle sie nicht als „das Spiel ist leer“, sondern als fehlgeschlagene Aufnahme“. |
| **Korrigiert (JSON)** | Neues Feld `broken_shots` in `report.json`. |
| **Nebenfund (Galerie-Kosmetik)** | Markdown-Fettung (`**…**`) wurde in `galerie.html` wörtlich als Sternchen angezeigt — jetzt entfernt (gilt auch für die Warnungen aus v1.4.52–54). |
| **6 neue Tests** | `TestBrokenShotsAreNotScreenshots`: kaputtes Bild zählt nicht · Warnung sagt „zeigt nichts“ · Galerie bietet es nicht an · keine rohen Sternchen mehr · gesunder Lauf bleibt still · Bericht zählt nur echte Screenshots. |

## Neu in v1.4.54 — ein abgeschnittenes Log ist kein vollständiges Log (542 Kern-Tests)

| Bereich | Was v1.4.54 bringt |
|---|---|
| **Gefunden: „abgeschnitten mitten im Eintrag“ galt als voll ausgewertet** | v1.4.52 lehnte nur **leere** Dateien ab. Ein hart beendeter Prozess hinterlässt aber oft eine Datei, die mitten im letzten Eintrag endet — sie galt als vollständig, und „keine Fehler gefunden“ deckte auch das ab, was nie geschrieben wurde. |
| **Korrigiert (fehlendes Zeilenende wird benannt)** | Endet eine nicht-leere Logdatei nicht mit `\n`/`\r`, steht das im Bericht: Warnung („Der letzte Eintrag kann abgeschnitten sein, und was danach kam, fehlt in der Auswertung“), Abschnitt 6 („1 davon ohne Zeilenende (evtl. abgeschnitten: godot.log)`) und das Feld `log_files_unterminated` in `report.json`. |
| **Korrigiert (Freispruch mit Vorbehalt)** | Der Satz „Keine `SCRIPT ERROR` … gefunden!“ bleibt — bekommt aber in diesem Fall den Zusatz „**Aber:** … der Satz oben gilt nur für den gelesenen Teil“. |
| **Keine doppelte Meldung** | Eine 0-Byte-Datei ist „nichts ausgewertet“ (v1.4.52) und wird hier **nicht** zusätzlich als abgeschnitten gemeldet. |
| **7 neue Tests** | `TestTruncatedLogsAreFlagged`: fehlendes Zeilenende benannt · Warnung sagt „abgeschnitten“ · Freispruch mit Vorbehalt · vollständige Datei bleibt still · 0 Byte nicht doppelt gemeldet · nur die betroffene Datei genannt · echter Lauf: Feld stimmt mit den Dateien überein. |

## Neu in v1.4.53 — Logs aus einem früheren Lauf werden nicht unterschoben (535 Kern-Tests)

| Bereich | Was v1.4.53 bringt |
|---|---|
| **Gefunden: fremde Logs galten als „Logs dieses Laufs“** | `logs/` wird nicht geleert. Ein zweiter Lauf im selben `--out`-Ordner nannte die Logs des ersten „Logs (N Datei(en))“ — wer darin liest, schreibt die Fehler eines fremden Laufs diesem Spiel zu (dieselbe Falle wie bei den Rest-Bildern in v1.4.48–50, nur für Logs). |
| **Korrigiert (Herkunft statt Namen)** | Jede von `run_proc` geschriebene Logdatei wird registriert; alles andere in `logs/` gilt als fremd. Der Bericht nennt sie beim Namen: „In `logs/` liegen 1 Datei(en), die dieser Lauf NICHT geschrieben hat: chrome_cli_0.log … wer darin liest, liest einen fremden Lauf“, und Abschnitt 6 trennt „1 von diesem Lauf, 1 aus einem FRÜHEREN Lauf (chrome_cli_0.log)“. |
| **Korrigiert (JSON)** | Neues Feld `log_files_foreign` in `report.json`. |
| **Keine Behauptung ohne Wissen** | Ohne gestarteten Lauf (kein Eintrag in der Registry) wird nichts als „fremd“ bezeichnet — nur wenn der Prozess wirklich einen Lauf begonnen hat und weiß, was er schrieb. Die Registry wird erst beim echten Lauf zurückgesetzt, nicht bei `--check`/`--dry-run`/`--version`. |
| **7 neue Tests** | `TestForeignLogsAreNamed`: fremde Datei benannt · Warnung erklärt sie · Abschnitt 6 trennt eigen/fremd · nur eigene Logs ⇒ keine Warnung · ohne Lauf keine Behauptung · `run_proc` registriert seinen Log · echter zweiter Lauf nennt die alte Datei. |

## Neu in v1.4.52 — eine 0-Byte-Logdatei ist kein Log (528 Kern-Tests)

| Bereich | Was v1.4.52 bringt |
|---|---|
| **Gefunden: „Log vorhanden“ war nicht „Log ausgewertet“** | v1.4.51 band den Freispruch „keine Fehler gefunden“ an die **Existenz** einer Logdatei. Ein Lauf, der beim Start abbricht, hinterlässt aber eine Datei ohne eine einzige Zeile — und die hätte den Freispruch wieder erlaubt. |
| **Korrigiert (Inhalt zählt, nicht der Name)** | Auswertbar ist eine Logdatei nur mit `size > 0`. Ohne auswertbare Datei sagt Abschnitt 4 „**Es wurde KEIN Log ausgewertet:** `logs/` enthält nur 1 0-Byte-Datei(en), also keine Zeile Text.“, Abschnitt 6 nennt die 0-Byte-Dateien beim Namen, die Kopfzeile spricht von „KEINE auswertbare Logdatei“. |
| **Korrigiert (Warnung + JSON)** | Warnung sagt, warum eine 0-Byte-Datei typisch für einen beim Start abgebrochenen Lauf ist; `report.json` bekommt `log_bytes` und `log_files_empty` (neben `log_files`). Abschnitt 6 nennt jetzt auch die Byte-Zahl: „Logs (2 Datei(en), 3 Byte)“. |
| **Grenze** | Eine **abgeschnittene** Datei mit einem angefangenen Eintrag zählt weiterhin als auswertbar — Truncation ist an der Größe nicht erkennbar. |
| **7 neue Tests** | `TestEmptyLogsAreNotAnalyzed`: 0-Byte wird nicht ausgewertet · kein Freispruch durch leere Datei · Warnung nennt Datei und Grund · Kopfzeile · Abschnitt 6 nennt 0 Byte · eine nicht-leere Datei genügt · Byte-Zahl stimmt. |

## Neu in v1.4.51 — ohne Logdatei kein Freispruch (521 Kern-Tests)

| Bereich | Was v1.4.51 bringt |
|---|---|
| **Gefunden: der Bericht behauptete Logs, die es nicht gab** | Ein Web-Lauf ohne Browser schreibt keine Logdatei — `logs/` bleibt leer. Der Bericht nannte sie trotzdem „**Vollständige** Logs und JSON-Daten“ und hätte in einem Lauf ohne gemeldete Probleme sogar „**Keine** `SCRIPT ERROR`-, `Parse Error`-, `ERROR:`- oder JavaScript-Ausnahmen in den Läufen gefunden!“ behauptet, ohne eine einzige Datei ausgewertet zu haben. Für einen Agenten ist das die gefährlichste Sorte Aussage: ein Freispruch ohne Beweisaufnahme. |
| **Korrigiert (Aussage an die Lage gebunden)** | Ohne Logdatei steht in Abschnitt 4: „**Es wurde KEIN Log ausgewertet** … Daraus folgt **nicht**, dass das Spiel fehlerfrei ist.“ Abschnitt 6 sagt „**KEINE Logdatei** … es gibt nichts nachzulesen“ statt „vollständige Logs“, die Kopfzeile nennt die Quelle der Fehlermeldungen ehrlich („aus der Engine-Rückmeldung — es gibt KEINE Logdatei“). |
| **Korrigiert (Warnung + JSON)** | Neue Warnung in Abschnitt 3 und das Feld `log_files` in `report.json` (Liste der tatsächlich geschriebenen Logdateien). Mit Logdatei bleibt alles wie bisher — inklusive der erlaubten Aussage „Keine SCRIPT ERROR … gefunden“. |
| **Was bleibt** | Log-Schreiben selbst, Engine-Auswertung, Exit-Codes. Es wird nichts gelöscht und nichts erfunden — nur benannt, was fehlt. |
| **6 neue Tests** | `TestMissingLogsAreNotClaimed`: Bericht sagt „kein Log ausgewertet“ · kein „Keine … gefunden!“ ohne Logdatei · Warnung vorhanden · Kopfzeile nennt die Engine-Rückmeldung · mit Logdatei bleiben die alten Aussagen · echter Lauf ohne Browser nennt die fehlende Datei. Der Test-Mixin für Berichte schreibt jetzt eine Logdatei (ein echter Lauf hat immer eine). |

## Neu in v1.4.50 — ein gescheitertes Aufräumen bleibt nicht unsichtbar (515 Kern-Tests)

| Bereich | Was v1.4.50 bringt |
|---|---|
| **Gefunden: das Aufräumen scheiterte stumm** | `remove_stale_outputs()` verschluckte `OSError` (`except OSError: continue`). Reproduziert mit einem eigenen Bild und einem alten Bild, dessen `unlink()` scheitert: `stale_removed = {'shots': 0, 'sheets': 0}`, beide Dateien in `shots/`, **keine Warnung**, `stale_shots_from_earlier_runs: {'count': 0}`. Der Bericht behauptete also, im Ordner lägen genau die Bilder dieses Laufs — ein fremdes lag daneben. |
| **Korrigiert (Fehlschläge werden gesammelt)** | `remove_stale_outputs()` liefert `failed` (Dateinamen) statt zu schweigen; `write_reports()` reicht das als `stale_remove_failed` in `report.json` und als Warnung weiter. |
| **Korrigiert (Reste werden immer gesucht)** | v1.4.48/49 suchten Rest-Bilder nur, wenn der Lauf **keine** eigenen hatte. Jetzt gilt immer: alles in `shots/`, das nicht zu diesem Lauf gehört (Vergleich über aufgelöste Pfade), wird gezählt und benannt — ohne Doppelmeldung. Der Satz nennt die echte Lage („dieser Lauf hat 1 eigene(s) Bild(er) erzeugt — die genannten gehören nicht dazu“). |
| **Was bleibt** | `stale_removed` behält seine Struktur (`shots`/`sheets`), alte Dateien werden weiterhin nicht mit Gewalt entfernt, Schwellen und Aufräumpfade unverändert. |
| **6 neue Tests** | `TestFailedCleanupIsVisible`: Fehlschlag wird gelistet · Rest-Bild wird **auch mit eigenen Bildern** gezählt · Warnung und Bericht nennen Grund und Datei · `report.json` trägt die Liste · sauberes Aufräumen bleibt still · nicht löschbares Kontaktblatt fällt ebenfalls auf. |

## Neu in v1.4.49 — auch ein altes Kontaktblatt wird benannt (509 Kern-Tests)

| Bereich | Was v1.4.49 bringt |
|---|---|
| **Gefunden: das alte Kontaktblatt blieb stumm liegen** | v1.4.48 deckte `shots/` ab — die Kontaktblätter nicht. Reproduziert mit `01_kontaktblatt.jpg` und `07_kontaktblatt.png` eines früheren Laufs: `contact_sheets = []`, beide Dateien weiter im Ordner, und **weder Bericht noch `report.json` nannten sie**. Im Ordner heißen sie aber wie Ergebnisse dieses Laufs. Dasselbe passiert, wenn ein Lauf Bilder hat, aber kein Blatt erzeugen kann (z. B. ohne Pillow): der alte Stand bleibt und sieht aktuell aus. |
| **Korrigiert (benannt statt verschwiegen)** | Neue Warnung („Im Ausgabeordner liegen 2 Kontaktblatt-Datei(en) aus einem **früheren** Lauf … sie zeigen NICHT diesen Lauf“), ein Bullet in Abschnitt 6 („Alte Kontaktblätter liegen im Ordner: …“), das JSON-Feld `stale_sheets_from_earlier_runs` (Anzahl + Dateien) und ein Banner in der Galerie. |
| **Korrigiert (eigene Blätter bleiben sauber)** | Ein Blatt, das **dieser** Lauf erzeugt hat, zählt nie als alt (Vergleich über aufgelöste Pfade) — eigene Blätter ersetzen den alten Stand weiterhin über `remove_stale_outputs`. |
| **Was bleibt** | Das Löschen alter Blätter bei einem Lauf **mit** Blättern, `remove_stale_outputs`, die Schwellen der Aufräumer. Alte Dateien werden bewusst nicht gelöscht — nur benannt. |
| **6 neue Tests** | `TestStaleSheetsAreNamed`: altes Blatt im Bericht · im `report.json` (und `contact_sheets` bleibt leer) · Galerie warnt · eigenes Blatt gilt nicht als alt · ohne Altlasten kein Rauschen · echter Lauf benennt die alte Datei. |

## Neu in v1.4.48 — fremde Bilder sind keine Ergebnisse (503 Kern-Tests)

| Bereich | Was v1.4.48 bringt |
|---|---|
| **Gefunden: alte Bilder galten als Ergebnis des neuen Laufs** | Ein Lauf **ohne** Bilder lässt die Bilder des vorherigen Laufs absichtlich in `shots/` liegen (das war die Zusage: ein Lauf ohne Bilder löscht den alten Stand nicht). Der Bericht sagte dann aber nur „0 Screenshots“ — und verwies gleichzeitig auf `shots/` als „**alle** Einzelbilder in Originalgröße“. Reproduziert mit drei alten PNGs im Ausgabeordner: `screenshots_count = 0`, `shots/` mit 3 Dateien, **keine** Warnung. Ein Agent hätte fremde Bilder als Ergebnis seines Aufrufs gezeigt. |
| **Korrigiert (der Unterschied wird benannt)** | Der Bericht enthält jetzt eine Warnung („In `shots/` liegen 3 Bild(er) aus einem **früheren** Lauf … sie gehören NICHT zu diesem Lauf“) und in Abschnitt 6 statt „Alle Einzelbilder“ den Satz „`shots/` ist NICHT der Stand dieses Laufs“. `report.json` bekommt das Feld `stale_shots_from_earlier_runs` (Anzahl + Dateinamen), die Galerie einen sichtbaren Hinweis. |
| **Korrigiert (Lauf gar nicht gestartet)** | Endet der Aufruf mit **rc 4** (Sperre), liegt im Ausgabeordner womöglich der Bericht des *laufenden* anderen Laufs. Jetzt sagt Game Sight: „Der dort liegende Bericht … stammt von einem früheren Lauf und wurde NICHT überschrieben — er beschreibt diesen Aufruf nicht.“ (Bug #53) |
| **Was bleibt** | Das Aufräumen alter Bilder bei einem echten Lauf **mit** Bildern (`remove_stale_outputs`), der rc-4-Pfad selbst, die Galerie-Erzeugung. |
| **7 neue Tests** | `TestStaleShotsAreNotMistaken`: Bericht nennt den Unterschied · `report.json` zählt die fremden Dateien · Warnung vorhanden · Galerie warnt · eigene Bilder werden **nicht** als alt bezeichnet · echter Lauf ohne Bilder nennt die alten Dateien · rc 4 nennt den nicht überschriebenen Bericht (und lässt ihn unverändert). |

## Neu in v1.4.47 — ein Berichtsfehler nimmt die Bilder nicht mit (496 Kern-Tests)

| Bereich | Was v1.4.47 bringt |
|---|---|
| **Gefunden: ein Schreibfehler riss den ganzen Lauf mit** | `write_reports()` schrieb Bericht, `report.json` und Galerie am Ende mit `atomic_write_text()`. Scheiterte einer davon (Platte voll, `report.json` ist ein Verzeichnis, Rechte falsch), flog die `OSError` bis in den `except`-Zweig von `main()`: **Exit-Code 2, Bild-Zählung weg, keine Erklärung** — obwohl die Screenshots längst auf der Platte lagen. Reproduziert mit `out/report.json` als Verzeichnis: `WARNUNG … (Is a directory)`, danach Abbruch statt Bericht. |
| **Korrigiert (jeder Teil einzeln, mit Ausweichort)** | `report.json`, `galerie.html` und der Bericht werden getrennt über `safe_write_report()` geschrieben (v1.4.46) — inklusive Ausweichort. Danach: `WARNUNG: Teile des Berichts konnten nicht am gewünschten Ort geschrieben werden: report.json.` und `Der Bericht liegt ausweichlich hier: …`. |
| **Korrigiert (der Bericht sagt es selbst)** | Neuer Abschnitt **7. Hinweise zum Bericht selbst** im Bericht: welcher Teil nicht am gewohnten Ort steht und wo er stattdessen liegt — sonst zeigt der Bericht auf Dateien, die es nicht gibt (Regel aus v1.4.33). |
| **Korrigiert (ehrlicher Exit-Code)** | Ist der Bericht **nirgends** schreibbar, gibt es Code **2** mit klarem Satz („Der Bericht konnte NIRGENDS geschrieben werden … die Bilder in `shots/` bleiben, wo sie sind“). Liegt er nur woanders, bleibt der normale Code (0/3) — die Bilder sind ja da und der Ort steht im Log und im Bericht (**geändert gegenüber v1.4.46**, das für diesen Fall noch Code 2 lieferte). Alle drei Teile landen im **selben** Ausweichordner, nicht in drei Temp-Verzeichnissen. |
| **`--json-summary` zeigt es auch** | Neue Felder `report_write_errors` und `report_md` mit dem echten Ort des Berichts. |
| **7 neue Tests** | `TestReportWriteFailureKeepsImages`: kaputtes `report.json` behält die Bildzahl · der Fehler steht im Bericht samt Ausweichort · kaputter Bericht landet benannt woanders · kaputte Galerie wird vermerkt · fehlerfreier Fall unverändert · nirgends schreibbar → rc 2 mit „NIRGENDS“ · echter Lauf mit blockiertem `report.json` schreibt den Bericht trotzdem. |

## Neu in v1.4.46 — ein scheiternder Bericht reißt den Lauf nicht mehr mit (489 Kern-Tests)

| Bereich | Was v1.4.46 bringt |
|---|---|
| **Gefunden: der Abbruchbericht konnte selbst scheitern** | Läuft die Platte voll, während `BERICHT_FUER_AGENTEN.md` geschrieben wird, warf der `except`-Zweig in `main()` dieselbe `OSError` erneut. Reproduziert mit einem Schreibfehler für die Berichtsdateien: `DURCHGESCHLAGEN: OSError [Errno 28] No space left on device` — also Python-Traceback, Exit-Code 1, **kein** Bericht, genau im Moment des Bedarfs. Strg-C/SIGTERM hatten denselben blinden Fleck. |
| **Korrigiert (Bericht darf nicht werfen)** | Neuer Helfer `safe_write_report()`: erst der gewünschte Ort, dann der Notfallort aus v1.4.40 (`emergency_out_dir`), sonst `None` — und im Klartext „es gibt KEINEN Bericht“. `main()` liefert in diesem Fall weiter **Exit-Code 2** statt eines Tracebacks. Bericht und `report.json` landen im **selben** Ausweichordner, damit sie zusammen gelesen werden können. |
| **Korrigiert (ehrliche Lage im Bericht)** | Der Abbruchtext behauptete pauschal „es ist noch kein Screenshot entstanden“. Jetzt wird `shots/` gezählt (`count_output_images()`): „Es liegen 3 bereits erzeugte Bild(er) in `shots/`“ bzw. „Es ist noch kein Screenshot entstanden“ — dieselbe Regel wie überall: messen statt behaupten. |
| **Was bleibt** | Exit-Codes (2 bei Abbruch, 3 ohne Bilder, 0 mit Bildern), der Notfallort aus v1.4.40, `--json-summary`. Der Ausweichort ist temporär — das steht im Log und im Bericht. |
| **7 neue Tests** | `TestAbortReportCannotFail`: Schreibfehler → rc 2 statt Ausnahme · Ausweichbericht und -JSON liegen zusammen · `count_output_images` zählt nur Bilder · Erfolgsfall unverändert · vorgegebener Ausweichordner wird genutzt · „nirgends schreibbar“ sagt es · Gegenprobe: ein normaler Lauf schreibt Bericht **und** `report.json`. |

## Neu in v1.4.45 — Auskunft heißt Auskunft: `--dry-run` löscht nichts (482 Kern-Tests)

| Bereich | Was v1.4.45 bringt |
|---|---|
| **Gefunden: der Dry-Run löschte fremde Lauf-Ordner** | Das Aufräumen lief **vor** den Auskunfts-Zweigen. Reproduziert mit einem 100 h alten `run_rest_alt` (inkl. Projektkopie): `vorher: ['run_rest_alt']` → `--dry-run` → `nachher: LEER`. Derselbe Effekt bei `--list-projects`. Beide Modi versprechen seit v1.4.39, nichts anzulegen — gelöscht haben sie trotzdem, und niemand hat es gesagt. |
| **Korrigiert (Löschen gehört zum Lauf)** | `prune_stale_run_dirs(..., delete=False)` beantwortet nur noch die Frage „was würde weg?“ — ohne Löschen und ohne Log. Die Auskunfts-Zweige rufen es so auf; gelöscht wird erst im echten Lauf. |
| **Korrigiert (liegen bleibt, wird aber gesagt)** | Ein Dry-Run, der stillschweigend nichts aufräumt, wäre die nächste Halbwahrheit: `Auskunftsmodus: es wird nichts gelöscht — 2 Rest-Ordner aus früheren Läufen bleiben liegen (run_rest_leer, run_rest_voll …); ein echter Lauf räumt sie auf.` |
| **Was bleibt** | Schwellen (24 h/72 h), Behalten-Marker (v1.4.43/44), lebende und fremde Läufe. Ein echter Lauf räumt unverändert auf — die Gegenprobe im Test prüft das (`Aufgeräumt: Rest-Ordner run_rest_alt`). |
| **7 neue Tests** | `TestInfoModesDoNotPrune`: `delete=False` lässt alles liegen · und schweigt · `--dry-run` behält den Rest-Ordner · nennt ihn aber mit Anzahl · `--list-projects` behält ihn · `--check` fasst nichts an · Gegenprobe: ein echter Lauf räumt weiterhin auf. |

## Neu in v1.4.44 — ein unlesbarer Marker ist kein Beweis (475 Kern-Tests)

| Bereich | Was v1.4.44 bringt |
|---|---|
| **Gefunden: der Aufräumer überstimmte auch den In-Benutzung-Marker** | `run_dir_in_use()` kannte den Zustand `unreadable` (0-Byte-Platzhalter auf einem Netzlaufwerk, fremde Schreibweise, von Hand editierte Datei) — `prune_stale_run_dirs()` kannte ihn **nicht** und fiel auf das Alter zurück. Reproduziert: ein 100 h alter Ordner mit kaputter `.in_use.json` wurde samt Projektkopie gelöscht, obwohl der Marker nichts darüber sagt, ob dort jemand arbeitet. |
| **Korrigiert (im Zweifel liegen lassen)** | Ist `.in_use.json` vorhanden, aber unlesbar, bleibt der Ordner liegen und das Log sagt es: `Lauf-Ordner … der Marker .in_use.json ist unlesbar — bleibt liegen, bitte selbst prüfen: <Pfad>`. Dieselbe Regel wie bei der Behalten-Marke (v1.4.43), nur konsequent auf beiden Seiten. Ein **lesbarer** toter Marker räumt weiterhin auf — die Ehrlichkeit schaltet das Aufräumen nicht ab. |
| **Gefunden: der Lösch-Hinweis war ein Muster, das laufende Läufe trifft** | Der Start-Hinweis endete auf `rm -rf <work>/run_*`. In derselben Arbeitswurzel liegen aber auch Ordner **laufender** und **fremder** Läufe — wer den Hinweis kopierte, löschte den Lauf eines anderen Prozesses mit. Reproduziert: `run_lebt` (PID lebt) lag neben `run_behalten`, der Hinweis nannte trotzdem `run_*`. |
| **Korrigiert (genaue Pfade)** | Der Hinweis nennt jetzt die konkreten Ordner, korrekt zitiert (Leerzeichen im Arbeitsordner, `shlex.quote` bzw. Anführungszeichen unter Windows) und zählt, was nicht genannt wird (`+2 weitere aus der Liste`). Dazu ein Satz, der vom Muster abrät: „nicht das Muster `run_*` löschen — dieselbe Arbeitswurzel kann Ordner laufender oder fremder Läufe enthalten.“ |
| **Gefunden: die Meldung behauptete ein `--keep-work`, das niemand lesen konnte** | Eine kaputte Behalt-Marke galt seit v1.4.43 korrekt als „behalten“, wurde aber unter „N Lauf-Ordner wurden mit --keep-work behalten“ gemeldet — ein Grund, den Game Sight nie gelesen hat (dieselbe Regel wie v1.4.33). Jetzt getrennt: `Bei 1 Lauf-Ordner ist die Behalt-Marke unlesbar (…) — er bleibt liegen, bitte selbst prüfen`. |
| **8 neue Tests** | `TestUnreadableMarkersAreHonest`: kaputter Marker wird nicht gelöscht · leeres `{}` auch nicht · der Grund steht im Log (und lädt zum Selbstprüfen ein) · Gegenprobe: lesbarer toter Marker wird weiterhin aufgeräumt · Hinweis nennt den exakten Pfad statt `run_*` · Pfad mit Leerzeichen wird zitiert · kaputte Behalt-Marke wird nicht als `--keep-work` verkauft · mehr als fünf behaltene Ordner werden gezählt (`+2 weitere`). |
| **Was bleibt** | Schwellen (24 h/72 h), `--keep-work`, das Aufräumen von Rest-Ordnern ohne (lesbaren) Marker. Ein unlesbarer Marker bleibt jetzt **für immer** liegen, bis jemand ihn ansieht — das ist die bewusste Richtung: lieber Platz als fremde Arbeit löschen. |

## Neu in v1.4.43 — `--keep-work` wird nicht vom Aufräumer überstimmt (467 Kern-Tests)

| Bereich | Was v1.4.43 bringt |
|---|---|
| **Gefunden: der Aufräumer löschte ausdrücklich behaltene Ordner** | `--keep-work` ließ den Lauf-Ordner stehen, entfernte aber den `.in_use.json`-Marker (v1.4.42). Für `prune_stale_run_dirs()` war der Ordner damit ein Rest und wurde nach 72 h gelöscht — obwohl der Nutzer ihn zum Nachsehen behalten hatte. Ein ausdrücklicher Wunsch, der still übergangen wird: derselbe Fehler wie v1.4.31/33, nur eine Ebene tiefer. |
| **Korrigiert (Behalten-Marker)** | `--keep-work` schreibt `.keep_work.json` (Grund, Host, PID, Startzeit, Version). Neue Beurteilung `run_dir_kept()`: `kept` · `none` · `unreadable` — **im Zweifel behalten**, damit ein kaputter Marker kein Löschen auslöst. |
| **Korrigiert (Aufräumer respektiert es)** | Ein Ordner mit Behalten-Marker bleibt liegen, egal wie alt er ist und von welchem Rechner er stammt. Damit das nicht unbemerkt Platz frisst, nennt der Start sie: `1 Lauf-Ordner wurden mit --keep-work behalten und bleiben liegen (run_…) — Aufräumen, wenn nicht mehr gebraucht: rm -rf <work>/run_*`. |
| **8 neue Tests** | `TestKeepWorkIsRespected`: behaltener Ordner überlebt das Aufräumen · auch von einem anderen Rechner · kaputter Marker zählt als „behalten“ · Rest ohne Marker wird weiterhin entfernt · das Überspringen wird gemeldet (mit `rm -rf`-Hinweis) · `run_dir_kept`-Zustände · echter `--keep-work`-Lauf schreibt den Marker (und keinen In-Benutzung-Marker) · ein normaler Lauf hinterlässt **keinen** Behalten-Marker. |

## Neu in v1.4.42 — der Aufräumer löscht keinen laufenden Lauf (459 Kern-Tests)

| Bereich | Was v1.4.42 bringt |
|---|---|
| **Gefunden: das Alter war das einzige Signal** | `prune_stale_run_dirs()` räumte `run_*`-Ordner allein nach der **mtime des Ordners selbst** ab (24 h leer / 72 h mit Inhalt). Ein Lauf schreibt aber tief innen weiter (`isolated_copy/…`) — der Ordner sieht dadurch alt aus, obwohl gerade gearbeitet wird. Auf einem Netzlaufwerk kommt die Uhr eines anderen Rechners hinzu. Folge im schlimmsten Fall: die Projektkopie eines **laufenden** Laufs wird mitten im Lauf gelöscht. |
| **Korrigiert (Marker im Lauf-Ordner)** | Jeder echte Lauf schreibt `.in_use.json` (PID, Host, `pid_start`, Startzeit) und entfernt ihn am Ende wieder. Neue Beurteilung `run_dir_in_use()`: `live` · **`foreign`** · `stale` · `none` · `unreadable`. Ein `live`-Ordner bleibt liegen (mit Log-Begründung), ein `foreign`-Ordner (anderer Rechner) wird **nie** angefasst — dieselbe Regel wie bei der Ausgabeordner-Sperre (v1.4.41). |
| **Korrigiert (Alter ab jüngster mtime im Baum)** | Gezählt wird jetzt ab der jüngsten mtime **im Ordner** (gedeckelt auf 5000 Einträge, damit ein riesiger Rest-Ordner den Start nicht ausbremst). Frischer Inhalt tief innen ⇒ nicht alt ⇒ nicht löschen. |
| **Was bleibt** | Ordner einer älteren Version ohne Marker werden weiterhin nach Alter aufgeräumt (100 h, kein Marker → weg), und `--keep-work` behält den Ordner **ohne** Marker zurück, damit er beim nächsten Lauf nicht als „läuft noch“ gilt. |
| **9 neue Tests** | `TestPruneRespectsRunningRuns`: laufender Marker bleibt · fremder Rechner bleibt · toter Marker wird aufgeräumt · wiederverwendete PID wird aufgeräumt · frischer Inhalt tief innen schützt den Ordner · alter Ordner ohne Marker wird entfernt · `run_dir_in_use`-Zustände · echter Lauf schreibt **und** entfernt den Marker (`--keep-work`) · das Überspringen wird begründet. Bestehender Test-Helper geändert: ein realistischer Rest-Ordner ist **komplett** alt, nicht nur oben. |

## Neu in v1.4.41 — die Sperre kennt jetzt Rechner und Prozess (450 Kern-Tests)

| Bereich | Was v1.4.41 bringt |
|---|---|
| **Gefunden: der Host stand in der Sperre, wurde aber nie verglichen** | `.game_sight.lock` enthielt `host` — `acquire_run_lock()` prüfte nur die PID. Auf einem **Netzlaufwerk** (oder in einem Container mit eigenem PID-Namensraum) hieß das: die Sperre eines anderen Rechners wurde übernommen, sobald deren PID hier nicht existierte. Reproduziert: Sperre mit `host: anderer-rechner.example, pid: 999999` → `Alte Sperre von PID 999999 (Prozess läuft nicht mehr) wird übernommen` — laufen dort zwei Rechner, schreiben jetzt **zwei** Prozesse in dieselben `shots/` und `report.json`. Umgekehrt blockierte eine fremde Sperre, deren PID hier zufällig lebte, mit der irreführenden Meldung „Es läuft bereits ein Game-Sight-Lauf“. |
| **Korrigiert (Host wird respektiert)** | Neue zentrale Beurteilung `lock_usage()` mit fünf Zuständen: `free` · `busy` · **`foreign`** · `stale` · `unreadable`. Eine Sperre von einem **anderen Rechner** wird **nie** automatisch übernommen; die Meldung sagt, warum („von hier nicht prüfbar“) und nennt die Wege: Sperre löschen (`rm …`), `--allow-parallel` oder anderes `--out`. Das ist dieselbe Regel, die der Cache-Lock längst hatte. |
| **Gefunden: Windows-PID-Prüfung war eine Teilstring-Suche** | `str(pid) in tasklist-Ausgabe` — PID `1234` galt als lebend, sobald `12345` in der Liste stand. Eine tote Sperre konnte damit ewig blockieren. |
| **Korrigiert (exakte PID)** | `tasklist … /FO CSV /NH` wird feldweise ausgewertet; nur ein exakter Treffer zählt (`_pid_alive(1234)` mit `12345` in der Liste → `False`). |
| **Gefunden: eine wiederverwendete PID erbte die Sperre** | Verglichen wurde nur die Zahl. Starb ein Lauf per `kill -9` und bekam ein beliebiger neuer Prozess dieselbe PID, blockierte der Ausgabeordner bis zu dessen Ende. |
| **Korrigiert (PID-Identität)** | Die Sperre speichert jetzt `pid_start` (Startzeit-Ticks aus `/proc`, wie bei Kindprozessen seit v1.4.9) und `_same_process()` prüft sie: gleiche PID + andere Startzeit → `stale`, Übernahme mit Begründung „PID lebt, gehört aber einem anderen Prozess (PID wiederverwendet)“. |
| **`--check` sagt dasselbe** | Die Zeile `Ausgabeordner-Sperre` nutzt dieselbe Beurteilung: fremde Sperre → `FEHLT` mit Host/PID und Löschhinweis, veraltete Sperre → `OK … wird übernommen`, gerade geschriebene unlesbare Sperre → „gleich erneut prüfen“. Vorher stand bei einer fremden Sperre „frei“, wenn ihre PID hier nicht existierte. |
| **12 neue Tests** | `TestRunLockHonesty`: fremde Sperre wird nie übernommen (Datei bleibt unverändert) · fremd bleibt fremd, auch bei lebender lokaler PID · veraltete Sperre desselben Hosts wird übernommen · wiederverwendete PID gilt als veraltet · echter laufender Lauf blockiert weiterhin · Sperre enthält `host` und `pid_start` · frische unlesbare Sperre blockiert, alte wird übernommen · `lock_usage`-Zustände · `--check`-Zeile für fremd und veraltet · Windows-PID-Vergleich exakt. Zwei alte Test-Fixtures schrieben `host: "alt"` bzw. `"h"` — sie nutzen jetzt den echten Host (sonst sind sie „fremd“). |

## Neu in v1.4.40 — der Notfallbericht hat einen benannten Ort (438 Kern-Tests)

| Bereich | Was v1.4.40 bringt |
|---|---|
| **Gefunden: der Notfallort war ein nacktes `mkdtemp()`** | Ist `--out` unbrauchbar, schrieb Game Sight den Notfallbericht bisher in ein einzelnes `tempfile.mkdtemp(prefix="game_sight_notfall_")`. Schlug das fehl (kein Platz im `/tmp`, read-only gemountetes Temp, volle Platte), starb `main()` mit einem **Traceback** statt mit einem Bericht — genau in dem Moment, in dem der Bericht gebraucht wird. |
| **Gefunden: das JSON nannte einen Ausweichort wie einen normalen** | Im `--json-summary` stand `"out_dir": "/tmp/game_sight_notfall_…"` — ohne Kennzeichnung, dass das ein **Ausweichort** und zudem **flüchtig** ist. Ein Agent hätte dem Menschen einen Pfad genannt, der beim nächsten Neustart weg ist. |
| **Korrigiert (Ortswahl)** | `emergency_out_dir(prefer_near=…)` sucht in drei Stufen: System-Temp → **neben dem gewünschten `--out`** → aktuelles Verzeichnis; jeder Ort wird mit einer Probedatei geprüft. Ist keiner beschreibbar, gibt es `None` — dann sagt Game Sight im Klartext „kein beschreibbarer Ort für einen Notfallbericht“ und liefert weiter **rc 2** statt eines Tracebacks. |
| **Korrigiert (Aussage)** | JSON: `out_dir_is_fallback`, `out_dir_temporary`, `report_md` — ein Agent weiß damit, dass der Pfad ein Ausweichort ist und wie flüchtig er ist. Der Notfall-`report.json` markiert sich selbst (`best_effort_report: true`), und im Markdown steht bei flüchtigen Orten: „dieser Ordner ist **temporär** … bitte den Bericht jetzt lesen oder kopieren“. Beim unbrauchbaren `--work-dir` ist `out_dir_is_fallback: false` — dort liegt der Bericht wirklich im gewünschten `--out`. |
| **9 neue Tests** | `TestEmergencyReportLocation`: Temp als Standard · Ausweichen neben `--out`, wenn Temp scheitert · `None`, wenn nichts geht · `main()` überlebt ohne Notfallort (`rc 2`, kein Traceback) · Bericht markiert sich als flüchtig bzw. nicht · `--json-summary` bleibt reines JSON und nennt den Ausweichort · `--work-dir`-Notfall liegt im echten `--out` · `emergency_dir_is_temporary()` für Temp, `/var/tmp` und `None`. |

## Neu in v1.4.39 — Auskunft heißt: hinterlässt nichts (429 Kern-Tests)

| Bereich | Was v1.4.39 bringt |
|---|---|
| **Gefunden: der Dry-Run baute Gerüst auf** | Nach `--dry-run` auf ein lokales Projekt blieben ein **leerer Arbeitsordner** (`/var/tmp/game_sight_work` bzw. `--work-dir`) und ein **leerer Ausgabeordner samt `logs/`** zurück — obwohl ein Dry-Run keinen Bericht schreibt. `--list-projects` legte ebenfalls einen Arbeitsordner an. Dazu kam ein zweiter, gleich benannter Lauf-Ordner: `main()` legte ihn an **und** der Dry-Run noch einmal; fiel dazwischen ein Sekundenwechsel, blieb einer liegen. |
| **Korrigiert (`--dry-run`/`--list-projects` legen nichts an)** | `prepare_out_dir(..., create=False)` prüft genauso streng (Pfad ist keine Datei, nächster vorhandener Ordner beschreibbar), legt aber nichts an. Dieselbe Auskunfts-Variante nutzt die Ordnerwahl (`work_root_choice(create=False)`, seit v1.4.38). Beweis: `--dry-run --work-dir <neu> --out <neu>` → beide Ordner existieren danach **nicht**. |
| **Korrigiert (kein doppelter Lauf-Ordner)** | `main()` legt den Lauf-Ordner erst für den **echten** Lauf an; Dry-Run und `--list-projects` legen nur an, was sie wirklich brauchen (`--repo`/`--zip`: klonen/entpacken) — und räumen es wieder weg. |
| **Was bleibt** | Ein Dry-Run für `--repo`/`--zip` lädt weiterhin (er muss die Quelle sehen) und schreibt dabei sein Klon-Log in `--out/logs`; der echte Lauf legt Arbeits- und Ausgabeordner wie bisher an. Der Unterschied steht im Bericht/Log, nicht in einer stillen Annahme. |
| **6 neue Tests + 3 geschärfte** | `TestAuskunftLeavesNothing`: Dry-Run legt weder Arbeits- noch Ausgabeordner an · `--list-projects` ebenso · `--zip`-Dry-Run nutzt einen Lauf-Ordner und räumt ihn weg · `prepare_out_dir(create=False)` legt nichts an und weist eine Datei ab · **der echte Lauf** legt beides an und schreibt `report.json`. Geschärft: `--out`/`--work-dir` werden vom Dry-Run akzeptiert, aber nicht angelegt (vorher Assertion auf „existiert“), und `--keep-work` wird am echten Lauf geprüft. |

## Neu in v1.4.38 — `--check` schreibt nichts mehr, Notordner räumen sich auf (423 Kern-Tests)

| Bereich | Was v1.4.38 bringt |
|---|---|
| **Gefunden: eine „Auskunft“, die Ordner anlegt** | Seit v1.4.35 stand in der Doku, die Zeile `Godot-Download-Ziel` lege „nichts an (`--check` bleibt eine Auskunft)“. Tatsächlich riefen die Zeile `Festplatte (work-dir)` und `work_base_for_inspection()` weiter `safe_work_root()`, und das macht `mkdir(parents=True)`. Nachgewiesen: `GAME_SIGHT_WORK_DIR=/tmp/…/neu see_game.py --check` legte `/tmp/…/neu` an; `godot_cache_dir(..., create=False)` erzeugte bei Platzmangel sogar einen echten `mkdtemp()`-Ordner. |
| **Korrigiert (`--check` ist jetzt wirklich nur Auskunft)** | Neuer Auskunfts-Modus `create=False`: kein `mkdir`, kein `mkdtemp`. Die Schreibbarkeit wird mit einer Probedatei im **vorhandenen** Ordner (bzw. im nächsten existierenden Elternordner, neue Hilfe `nearest_existing_dir()`) geprüft; die Datei verschwindet sofort wieder. Ein noch fehlender Ordner wird als geplant gekennzeichnet: `… (19.2 GB frei) — wird beim Lauf angelegt (--check legt nichts an)`. |
| **Gefunden: falsches „FEHLT“ bei noch nicht existierendem Ordner** | `Festplatte (work-dir)` meldete `FEHLT [Errno 2] No such file or directory: '…/neu'` für einen Ordner, den ein Lauf einfach anlegen würde, und `Godot-Download-Ziel` sagte `nicht prüfbar: [Errno 2]` — beides nur, weil der Platz des gemeinten statt des nächsten vorhandenen Ordners gemessen wurde. |
| **Korrigiert (Notordner verschwindet wieder)** | Ein `game_sight_fb_…`-Ordner (kein Arbeitsordner nutzbar) blieb nach jedem Lauf liegen — samt Projektkopie und womöglich ~90 MB Godot-Download im RAM-`tmpfs`. Neu `cleanup_temp_work_root()`: der Ordner wird am Ende aufgeräumt (`Temporärer Arbeitsordner aufgeräumt: …`) und bleibt nur mit `--keep-work` liegen; der Hinweis im Bericht sagt das jetzt auch. |
| **Korrigiert (`--out` im Projekt wird benannt)** | Liegt der Ausgabeordner **innerhalb** des Projekts, gilt „Original unverändert“ nur für den Rest — der Fingerabdruck lässt `--out` absichtlich aus. Der Satz im Bericht sagt das nun: „Der Ausgabeordner `…/out` liegt **innerhalb** des Projekts und zählt absichtlich nicht mit — die Bilder und Berichte darin sind neue Dateien in deinem Projektordner“. |
| **12 neue Tests** | `TestCheckIsReadOnly`: `--check` legt den fehlenden Arbeitsordner nicht an (`GAME_SIGHT_WORK_DIR` + isoliertes `TMPDIR` bleiben leer) · legt keinen Godot-Cache an und nennt den geplanten Pfad · unbrauchbarer `--work-dir` wird weiter als Fehler benannt · `work_root_choice(create=False)` · `godot_cache_dir(create=False)` ohne `mkdtemp` · `nearest_existing_dir()` läuft nach oben und lehnt Dateien ab. `TestTempWorkRootCleanup`: Hinweis kündigt Aufräumen an · Ordner ist nach dem Lauf weg · `--keep-work` behält ihn. `TestOutputInsideProjectNote`: `--out` im Projekt wird benannt, außerhalb nicht. |

## Neu in v1.4.37 — der Arbeitsordner schweigt nicht mehr (411 Kern-Tests)

| Bereich | Was v1.4.37 bringt |
|---|---|
| **Gefunden: die 2-GB-Schwelle war folgenlos** | `safe_work_root()` suchte einen Ordner mit mindestens 2 GB frei (damit die Arbeit nicht im kleinen RAM-`tmpfs` landet). Erreichte **kein** Kandidat die Schwelle, gab die Funktion den zu kleinen Ordner kommentarlos zurück — und wenn gar kein Kandidat nutzbar war, einen `mkdtemp()`-Ordner, der nirgends auftauchte. Reproduziert mit `shutil.disk_usage` = 0,4 GB: gewählt wurde `/var/tmp/game_sight_work`, **keine** Warnung, keine Zeile in `--check`, der Dry-Run meldete nur das fehlende Xvfb. Wer danach mit „No space left on device“ abbrach, sah keine Ursache. |
| **Korrigiert (Wahl mit Protokoll)** | `work_root_choice()` liefert Pfad **und** Begründung: `explicit`/`default` (≥ 2 GB frei) · `explicit_small` (Wunsch übernommen, aber knapp) · `low_space` (Default-Kandidat unter der Schwelle) · `temp_fallback` (nichts nutzbar). `safe_work_root()` bleibt als reine Pfad-Funktion erhalten. |
| **Korrigiert (Klartext)** | `work_root_note()` nennt bei jedem Befund Pfad, freien Platz, was dort landet (Projektkopie, Godot-Download, Zwischenbilder) und die Abhilfe `--work-dir` — bei `temp_fallback` zusätzlich, dass dieser Ordner nach dem Lauf **nicht** aufgeräumt wird. Ein ausdrücklich gewählter Ordner wird weiter nie ersetzt (Regel aus v1.4.31/33), nur benannt. |
| **Korrigiert (sichtbar an drei Stellen)** | Der Lauf protokolliert `WARNUNG: …` und schreibt den Satz in `report.json`/Markdown/Galerie (`warnings` + `details.work_dir_info`); der Dry-Run führt ihn unter `problems`; `--check` hat die neue Zeile **Arbeitsordner** mit Pfad und freiem Platz (bzw. „unter 2 GB“ + Abhilfe) und räumt einen dabei angelegten Ausweichordner wieder ab. |
| **Nebenbei ehrlich** | Auch der Web-Modus schreibt jetzt `work_base` in den Bericht — vorher stand dort im Fall „kein Browser/keine index.html“ schlicht `null`, obwohl gearbeitet wurde. |
| **8 neue Tests** | `TestWorkRootHonesty`: zu kleiner Default-Kandidat wird gemeldet (mit 0,4 GB und Abhilfe) · genug Platz bleibt still · kleiner `--work-dir` wird behalten **und** benannt · `temp_fallback` nennt den Ordner und „NICHT aufgeräumt“ · unbrauchbarer `--work-dir` wirft weiterhin (`WorkDirUnusable`) · `--check`-Zeile nennt Pfad und GB · Dry-Run-Warnung in `problems` · Web-Bericht enthält Warnung, `work_dir_info` und `work_base`. |

## Neu in v1.4.36 — „Original unverändert“ ist jetzt ein Messwert (403 Kern-Tests)

| Bereich | Was v1.4.36 bringt |
|---|---|
| **Gefunden: der Bericht behauptete Unversehrtheit, ohne je hinzusehen** | `prepare_source()` setzte `original_untouched` für `--project`, für die Auto-Erkennung und für Zip/Repo **fest auf `True`**. Markdown-Bericht und `galerie.html` schrieben daraufhin „Dein Originalprojekt wurde **nicht** verändert“ — ein Satz ohne jede Prüfung. Falsch wurde er genau dann, wenn der Lauf das Original *doch* berührt: ein `--work-dir` **innerhalb** des Projektordners, ein Ausgabeordner im Spiel, oder ein fremder Prozess, der während des Laufs schreibt. |
| **Korrigiert (Fingerabdruck)** | Neu `original_tree_fingerprint()`: SHA-256 über die sortierte Liste `(relativer Pfad, Größe, mtime_ns)` aller Dateien (`.git` und der eigene `--out`-Ordner bleiben außen vor, Obergrenze 200 000 Dateien mit Kennzeichnung `truncated`). Er wird **vor** dem Kopieren und **nach** dem Lauf gemessen. |
| **Korrigiert (Aussage)** | `verify_original_untouched()` setzt `original_untouched` aus dem Vergleich und liefert bei Abweichung eine Warnung — auch im `--dry-run`, der bisher ebenfalls nur behauptete: `Original unverändert? NEIN — der Ordner … hat sich während des Laufs geändert (1 -> 2 Dateien)`. Liegt der Arbeitsordner im Projekt, nennt der Hinweis das als Ursache. |
| **Korrigiert (drei ehrliche Zustände)** | „geprüft: Fingerabdruck … identisch — 1 Datei, 0.0 MB“ · „**Achtung:** … hat sich **während** des Laufs geändert“ · „kein Fingerabdruck-Vergleich möglich“. Für `--repo`/`--zip` gibt es kein Original → dort steht gar keine Aussage mehr. |
| **Grenze, offen genannt** | Der Fingerabdruck ist **metadatenbasiert** (Pfad, Größe, mtime), kein Inhalts-Hash jedes Bytes: eine Änderung, die Größe *und* Zeitstempel unberührt lässt, bliebe unsichtbar. `.git` zählt nicht mit. Ein vollständiger Byte-Vergleich wäre bei großen Projekten um ein Vielfaches langsamer — bewusst nicht gemacht. |
| **10 neue Tests** | `TestOriginalUntouchedProof`: unverändert → keine Warnung, Beweis im Bericht · hinzugefügte Datei während des Laufs → `Achtung` und `original_untouched=False` · Schreiben in `--out` verändert den Fingerabdruck **nicht** · leerer Ordner zählt nicht als Datei · Arbeitsordner im Projekt wird als Ursache benannt · ohne Fingerabdruck „kein Vergleich möglich“ · Repo-Quelle ohne Aussage · Dry-Run liefert **gemessene** vor/nach-Fingerabdrücke. |

## Neu in v1.4.35 — keine Prüfsummen-Behauptung ohne Prüfsumme (393 Kern-Tests)

| Bereich | Was v1.4.35 bringt |
|---|---|
| **Gefunden: „SHA-512 verifiziert“ ohne jede Prüfung** | Die `--check`-Zeile `Godot im Cache` prüfte nur, **ob** die Datei `.verified_sha512.json` existiert. Stand darin `"checksum": "unverified:keine Prüfsumme in SHA512-SUMS.txt"` (der Normalfall, wenn die Prüfsummenliste nicht erreichbar war), meldete der Health-Check trotzdem `(SHA-512 verifiziert)`. Reproduziert mit einem Cache-Ordner, einer Datei `Godot_v4.7.2-stable_linux.x86_64` und genau diesem Nachweis — die Ausgabe behauptete eine Integritätsprüfung, die nie stattfand. |
| **Korrigiert** | Neuer `cached_binary_integrity()` liest den Nachweis wirklich und liefert vier ehrliche Zustände: `SHA-512 verifiziert` · `SHA-512 NICHT verifiziert (<Grund>)` · `ohne Prüfsummen-Nachweis` · `Prüfsummen-Nachweis unlesbar (<Fehler>)`. `--check` gibt genau das aus. |
| **Gefunden: der Ausweich-Cache schwieg** | Hatte kein Kandidat (`<work-dir>/godot_cache`, `~/.cache/game_sight/godot`) mindestens 1,2 GB frei, legte `ensure_godot_binary()` still einen `mkdtemp()`-Ordner an — der Download (~90 MB, entpackt mehr) landete dann oft im kleinen RAM-`tmpfs`, ohne Warnung und ohne Zeile in `--check`. |
| **Korrigiert** | Gemeinsame Wahl `godot_cache_dir()` mit Kennzeichnung „Ausweichordner“; der Lauf **warnt** jetzt laut (Pfad, Grund, Abhilfe `--work-dir`), und `--check` hat die neue Zeile `Godot-Download-Ziel` mit Pfad und freiem Platz — bzw. `FEHLT` samt Ausweichordner, wenn es eng wird. Die Zeile legt **nichts** an (`--check` bleibt eine Auskunft). |
| **9 neue Tests** | `TestCacheIntegrityHonesty`: unverifizierter Nachweis wird als **nicht** verifiziert angezeigt · verifizierter als verifiziert · fehlender Nachweis und kaputter Nachweis werden benannt · `cached_binary_integrity()` direkt für alle Zustände · `godot_cache_dir()` nimmt den work-dir bei Platz und markiert den Ausweichordner ohne Platz · die `--check`-Zeile nennt Pfad und GB bzw. warnt mit `--work-dir`-Hinweis. |

## Neu in v1.4.34 — „nicht installiert“ heißt nicht mehr „kaputt installiert“ (384 Kern-Tests)

| Bereich | Was v1.4.34 bringt |
|---|---|
| **Gefunden: `--check` diagnostizierte jede Import-Panne als „nicht installiert“** | Die Zeilen `Pillow` und `Playwright` fingen **jede** Ausnahme mit demselben Text ab. Reproduziert mit einem installierten, aber defekten Pillow (`ImportError: libjpeg.so.62: cannot open shared object file`): der Health-Check sagte trotzdem „nicht installiert -> Godot-Image-Fallback“. Wer daraufhin installiert oder aktualisiert, kommt nie weiter — die echte Ursache (fehlende Systembibliothek, unvollständige Installation) wurde nie genannt. |
| **Korrigiert (`--check`)** | Neue Diagnose `diagnose_module()` unterscheidet drei Fälle: **fehlt** (`ModuleNotFoundError` auf das Paket selbst) → „nicht installiert“ · **unvollständig** (fehlende Abhängigkeit) → „unvollständig installiert (fehlt: jpeg_backend)“ · **installiert, aber defekt** → „installiert, aber defekt (ImportError: libjpeg.so.62 …)“ inklusive Hinweis, die Ursache zu beheben statt neu zu installieren. Gilt für Pillow **und** Playwright. |
| **Gefunden: die Begründung fehlte genau dort, wo der Bericht auf sie verweist** | Ohne Kontaktblatt schreibt `BERICHT_FUER_AGENTEN.md`: „Es wurde kein zusammenhängendes Kontaktblatt erzeugt (siehe Begründung unter Fehler/Hinweise)“. Die Begründung (`Pillow nicht verfügbar oder fehlgeschlagen …`) ging aber nur über `log()` an die Konsole — im JSON-Modus nach stderr. In `report.json`, `galerie.html` und im Markdown-Bericht stand **nichts**. |
| **Korrigiert (Bericht)** | `make_contact_sheets()` nimmt ein optionales `problems`-Ziel und meldet dort, *warum* es kein Blatt gibt (Pillow-Fehler inkl. Typ/Meldung, bzw. „weder Pillow noch Godot-Binary“). `write_reports()` übernimmt diese Gründe in `warnings` — also in JSON, Galerie, Markdown und Konsolenbericht. Der Verweis „siehe Begründung unter Fehler/Hinweise“ stimmt damit. |
| **7 neue Tests** | `TestToolDiagnosisHonesty`: kaputtes Pillow wird als **defekt** (mit `libjpeg.so.62`) gemeldet, fehlendes als „nicht installiert“, unvollständiges nennt die fehlende Abhängigkeit, kaputtes Playwright als defekt · `diagnose_module` deckt die drei Fälle direkt ab · ohne Pillow enthält `report.json` **und** das Markdown die Begründung · mit Pillow entsteht ein Blatt **ohne** solche Warnung (keine erfundenen Warnungen). |

## Neu in v1.4.33 — auch die Godot-Binary wird geprüft, nicht nur gesucht (377 Kern-Tests)

| Bereich | Was v1.4.33 bringt |
|---|---|
| **Gefunden: ein Ordner als `--godot-bin` galt als Binary** | Die Prüfung war `Path(explicit).exists()`. Ein **Ordner** oder eine Datei ohne x-Bit kam damit bis in den Startversuch durch: der Lauf brach mit einem nackten `[Errno 13] Permission denied: '/tmp/…/fakebin'` ab — ohne den Schalter zu nennen und mit einem rc, den niemand zuordnen kann. `--dry-run` hatte vorher **kein Problem** gemeldet (nur das fehlende Xvfb). |
| **Und `GODOT_BIN` wurde komplett ignoriert, wenn es ins Leere zeigte** | Geprüft wurde nur `--godot-bin`. Ein `GODOT_BIN=/tippfehler` fiel ohne jede Meldung durch und Game Sight nahm die Binary aus PATH/Cache/**Download** — inklusive ~90 MB Netzverkehr für eine Version, die der Nutzer nie wollte. |
| **Der Dry-Run hat das Gegenteil behauptet** | `has_godot = … or bool(os.environ.get("GODOT_BIN"))` wertete ein **gesetztes** (nicht vorhandenes) `GODOT_BIN` als „Godot ist da“ — der Download-Hinweis entfiel, und die Startbarkeit sah besser aus als sie war. |
| **Korrigiert** | Neuer `explicit_godot_binary()` liefert (brauchbarer Pfad, Quelle, Problem) für beide Quellen; `explicit_godot_problem()` prüft vorhanden / kein Ordner / x-Bit. Beim ersten Problem bricht der Lauf **vor** dem Start mit **rc 2** ab („… zeigt auf einen Ordner, nicht auf eine ausführbare Datei … (Tipp: Pfad prüfen oder `--godot-bin` weglassen)“), `--dry-run` meldet es in `problems` samt „Exit-Code 2“ und nennt den Ausweg („Ohne `--godot-bin` würde Game Sight die passende Version selbst von GitHub laden“), und `--check` hat die neue Zeile `Godot (ausdrücklich)` — sie erscheint **nur**, wenn wirklich eine Quelle gesetzt ist. |
| **9 neue Tests** | `TestExplicitGodotBinary`: Dry-Run meldet fehlendes `GODOT_BIN` und Ordner/fehlendes x-Bit bei `--godot-bin` · brauchbare Binary ist kein Problem · Lauf bricht mit klarer Meldung statt `Permission denied` ab · `GODOT_BIN` bricht ebenfalls sichtbar ab · `--check` meldet kaputt und brauchbar, erfindet aber ohne Quelle keine Zeile. |

## Neu in v1.4.32 — ausdrückliche Angaben werden nicht mehr still ignoriert (368 Kern-Tests)

| Bereich | Was v1.4.32 bringt |
|---|---|
| **Gefunden: `--chrome` wurde ersetzt, ohne es zu sagen** | `find_chromium_binary(explicit)` nahm den angegebenen Pfad nur als **ersten Kandidaten** in einer Liste. War er unbrauchbar (Tippfehler, nicht ausführbar, Ordner), lief die Suche einfach weiter und Game Sight nahm einen **anderen** Browser — z. B. den aus `CHROME_PATH`. Reproduziert: `--dry-run --chrome /tmp/gibtsnicht` mit `CHROME_PATH=/tmp/fakechrome` meldete als Hinweis `Browser für Web-Modus: /tmp/fakechrome` und nannte den angegebenen Pfad **nirgends**. Im Playwright-Pfad gab es zusätzlich einen stillen Zweitversuch mit einer anderen Binary, wenn der Start scheiterte. |
| **Und `--check` ignorierte `--chrome` komplett** | Die Zeile `Chromium/Chrome` fragte immer die Umgebung ab (`find_chromium_binary(None)`); ein unbrauchbares `--chrome` kam in der Ausgabe nicht vor — die Vorab-Prüfung sagte also „ok“, während der Lauf abbrach. |
| **Gefunden: `--token-env` mit Tippfehler fiel still zurück** | `os.environ.get(args.token_env or "GITHUB_TOKEN") or os.environ.get("GH_TOKEN")`: hieß die Variable z. B. `TYPO_XYZ`, wurde still `$GH_TOKEN` benutzt — beim privaten Repo also womöglich das **falsche Konto** — oder anonym geklont. Die Fehlermeldung war dann nur `Repository not found`, ohne jeden Hinweis auf den Namensfehler. |
| **Korrigiert (`--chrome`)** | Neuer `explicit_chrome_problem()`: nicht vorhanden / Ordner statt Datei / kein x-Bit. Im Lauf bricht Game Sight **vor** jedem Rendering mit **rc 2** ab („Game Sight ersetzt eine ausdrückliche Angabe nicht still“), im `--dry-run` steht das Problem samt „Exit-Code 2“ in `problems`, und ein vorhandener Ersatzbrowser wird nur noch **benannt** („Ohne --chrome würde Game Sight … nutzen“). Der stille Playwright-Zweitversuch entfällt, wenn `--chrome` gesetzt war. |
| **Korrigiert (`--check`)** | `Chromium/Chrome` prüft das angegebene `--chrome` und meldet `FEHLT … Exit-Code 2`; neue Zeile `GitHub-Token (--token-env)`, die **nur** bei ausdrücklich genanntem `--token-env` erscheint und **nie** den Token-Inhalt ausgibt. |
| **Korrigiert (`--token-env`)** | `resolve_github_token()` liefert (Token, Quelle) und **warnt** sichtbar, wenn die genannte Variable leer ist: entweder „es wird stattdessen $GH_TOKEN genutzt“ (falsches Konto möglich) oder „der Klon läuft anonym — private Repos scheitern dann mit Repository not found“. Die Klon-Zeile nennt jetzt die Token-Quelle (`Token: $GH_TOKEN (Fallback)`), nie den Wert. Ohne `--token-env` ist alles unverändert. |
| **12 neue Tests** | `TestExplicitFlagsNotIgnored`: Dry-Run meldet fehlendes `--chrome` (inkl. Exit-Code 2) · Ersatzbrowser wird benannt statt still benutzt · gültige Binary ist kein Problem · `--check` erkennt fehlende Datei und fehlendes x-Bit und akzeptiert `/bin/sh` · echter Lauf bricht mit rc 2 **vor** dem ersten Screenshot ab · `--token-env`-Tippfehler warnt mit und ohne `$GH_TOKEN` · ohne `--token-env` keine Warnung · `--check`-Zeile für Token fehlt/gesetzt, **Inhalt nie ausgegeben**. |

## Neu in v1.4.31 — der Arbeitsordner wird genauso ernst genommen wie der Ausgabeordner (356 Kern-Tests)

| Bereich | Was v1.4.31 bringt |
|---|---|
| **Gefunden: der zweite stille Ausweichpfad** | Dieselbe Klasse wie v1.4.30, eine Ebene höher. War `--work-dir` unbrauchbar (typisch: ein Tippfehler, der auf eine **Datei** zeigt, oder ein Laufwerk, das gerade nicht eingehängt ist), legte `safe_work_root()` still einen frischen Ordner `/tmp/game_sight_fb_*` an und führte den Lauf dort aus. Godot-Download (~90 MB), Projektkopie und C#-Build landeten damit auf einem **anderen** Laufwerk als gewünscht — ohne eine einzige Warnung. Wer `--work-dir` auf ein großes Laufwerk zeigt, um das RAM-`tmpfs` zu schonen, bekam genau das Gegenteil. |
| **Und `--check` bestätigte den falschen Ordner als OK** | Die Zeilen `Festplatte (work-dir)` und `work-dir beschreibbar` liefen durch denselben stillen Fallback — und meldeten dann **zwei verschiedene** erfundene `/tmp/game_sight_fb_*`-Pfade als OK. Der Nutzer sah „alles in Ordnung“, obwohl sein Ordner nie benutzt wurde. Jeder `--check`-Aufruf hinterließ dabei zwei leere Temp-Ordner. |
| **Korrigiert (Lauf)** | `safe_work_root()` ersetzt einen **ausdrücklich** gewünschten Ordner (`--work-dir` **oder** `GAME_SIGHT_WORK_DIR`) nie mehr still: ist er unbrauchbar, gibt es `WorkDirUnusable` → klare Meldung („Es wird KEIN Lauf gestartet — kein Screenshot, kein Download“), **Exit-Code 2** und einen Notfallbericht im (nutzbaren) Ausgabeordner. Nur die plattformbewussten Default-Kandidaten dürfen weiterhin automatisch durchfallen. |
| **Korrigiert (`--check`)** | Beide Zeilen prüfen jetzt den **angeforderten** Ordner selbst und melden `FEHLT … ist eine Datei, kein Ordner -> ein Lauf würde mit Exit-Code 2 abbrechen`. Es werden keine Temp-Ordner mehr erfunden und keine mehr hinterlassen; die reinen Anzeige-Zeilen (Demos, Godot-Cache) greifen auf den Default-Kandidaten zurück, statt zu werfen. |
| **Korrigiert (Bericht)** | `write_emergency_report()` kennt jetzt beide Pflicht-Ordner: Titel, Flag, Beispiel-Pfad und die zuständige `--check`-Zeile sind Parameter. `report.json` enthält bei einem Arbeitsordner-Fehler `requested_work_dir` (und `out_dir`), im Bericht steht, dass er **im** nutzbaren Ausgabeordner liegt — nicht „außerhalb“. |
| **7 neue Tests** | `TestWorkDirHonesty`: `--check` erkennt Datei und nicht beschreibbares Elternverzeichnis (inkl. „Exit-Code 2“) · `--check` erfindet keinen `game_sight_fb_*`-Pfad mehr · Lauf bricht mit rc=2 ab, JSON nennt `requested_work_dir` · Bericht nennt den angeforderten Pfad und die zuständige `--check`-Zeile · `GAME_SIGHT_WORK_DIR` als Datei bricht ebenfalls ab · ein gültiger Arbeitsordner funktioniert unverändert. |

## Neu in v1.4.30 — der Ausgabeordner wird nicht mehr still umgebogen (349 Kern-Tests)

| Bereich | Was v1.4.30 bringt |
|---|---|
| **Gefunden: stiller Ausweichpfad** | War `--out` unbrauchbar (z. B. eine **Datei** oder ein nicht beschreibbarer Ort), legte Game Sight den Ausgabeordner heimlich als `./game_sight_out` im **aktuellen Verzeichnis** an — und führte den **kompletten Lauf** dort aus, inklusive Godot-Download. Im schlechtesten Fall landeten Bericht, Logs und Screenshots mitten im Git-Repo des Nutzers, während `--out` ins Leere zeigte. |
| **Und die Vorab-Prüfung hat es nicht gemerkt** | `--check` meldete denselben Pfad als **„frei" (OK)** — die Komponente `Ausgabeordner-Sperre` prüfte nur die Sperrdatei, nie die Nutzbarkeit. Die Vorab-Prüfung kündigte den Abbruch also nicht an. |
| **Korrigiert (Lauf)** | `prepare_out_dir()` legt den Ordner an **und beweist** mit einer Schreibprobe, dass er nutzbar ist. Schlägt das fehl: klare Fehlermeldung („Es wird KEIN Lauf gestartet — kein Screenshot, kein Download"), **Exit-Code 2**, Notfallbericht in einem **Temp-Ordner außerhalb** des Wunschpfads, und bei `--json-summary` ein JSON mit `fatal_error`, `requested_out_dir` und `out_dir` auf stdout. |
| **Korrigiert (`--check`)** | Die Komponente prüft jetzt zuerst die Nutzbarkeit: Datei statt Ordner oder nicht beschreibbares Elternverzeichnis → **FEHLT** mit genauem Grund und dem Hinweis auf Exit-Code 2. Der Health-Check bleibt bei rc=0 (er ist eine Auskunft, kein Gate). |
| **Wurzel des Problems gefunden (CI hat sie aufgedeckt)** | Der Fix hat sofort drei echte Tests rot gemacht: der **Default**-Ausgabeordner war auf Linux hart auf `/home/user/game_sight_out` verdrahtet. Auf einem GitHub-Runner (`HOME=/home/runner`, `/home/user` existiert nicht) griff vorher genau der stille Ausweichpfad — deshalb fiel es nie auf. Jetzt gilt dieselbe Regel wie beim Arbeitsordner: `/home/user/game_sight_out`, **wenn `/home/user` existiert**, sonst `~/game_sight_out`. Die Arena-Sandbox bleibt beim dokumentierten Pfad. |
| **6 neue Tests** | `TestOutputDirHonesty`: `--check` erkennt Datei und nicht beschreibbares Elternverzeichnis · Dry-Run bricht mit rc=2 ab, **ohne** `game_sight_out` im cwd · Notfallbericht liegt außerhalb des Wunschpfads und nennt ihn · ein gültiger Ordner wird weiterhin angelegt und benutzt. |

## Neu in v1.4.29 — Zugangsdaten bleiben in der Maschine (343 Kern-Tests)

| Bereich | Was v1.4.29 bringt |
|---|---|
| **Gefunden: Token aus der Repo-URL landete unmaskiert in der Ausgabe** | `--repo https://user:TOKEN@github.com/…` speicherte die **rohe** URL in `source_info` — und damit ins `--json-summary` auf **stdout**, in `report.json`, in `BERICHT_FUER_AGENTEN.md` und in den `--repo`-Hinweis zur Reproduktion. Ein Agent, der die Kurzfassung in seinen Kontext oder in einen Chat kopiert, hätte das Token mitgeschickt. `log()` entschärfte die Logzeilen schon immer, die strukturierten Ausgaben gingen daran vorbei. |
| **Zweiter Leck-Pfad im ZIP-Modus** | Bei `--zip https://user:TOKEN@host/x.zip` steckte die rohe URL in der Ausnahmemeldung („Download fehlgeschlagen für …") — und die ging über die direkte Menschen-Ausgabe **ungeschützt** raus. Der neue Test hat diesen zweiten Pfad gefunden, nicht der Blick auf den Code. |
| **Korrigiert** | Neue Helfer `strip_url_credentials()` (entfernt `user:pass@` **komplett** — die bisherige Maskierung `user:***@` verrät den Nutzernamen und ist als Reproduktions-Hinweis unbrauchbar) und `_json_text()` (JSON-Ausgabe wird vor dem Druck entschärft). `_human()` entschärft jetzt ebenfalls, `sanitize_report_input()` reinigt die Quellfelder als zweite Verteidigungslinie. |
| **5 neue Tests** | `TestCredentialLeaks`: Dry-Run mit Token-URL → kein Token in stdout/stderr, `repo_url` ohne Zugangsdaten · ZIP-URL mit Token → kein Leck · `strip_url_credentials` entfernt Nutzer **und** Passwort und registriert das Geheimnis · `sanitize_report_input` entschärft `source_info` · `_json_text` entschärft beliebige Payloads. |

## Neu in v1.4.28 — die JSON-Ausgaben sind wirklich JSON (338 Kern-Tests)

| Bereich | Was v1.4.28 bringt |
|---|---|
| **Gefunden: der JSON-Vertrag war kaputt** | `--check --json-check` schrieb erst die Komponenten-Tabelle und **danach** das JSON auf **stdout**. Die im README dokumentierte Agenten-Kette `see_game.py --check --json-check \| python3 -m json.tool` scheiterte an Zeile 1 (`Expecting value: line 1 column 2`), und `json.loads(stdout)` warf eine Exception. Dasselbe bei `--json-summary` (dry-run): Logzeilen und JSON lagen gemischt auf stdout. Genau dieser Kanal ist der Zweck des Werkzeugs für Agenten. |
| **Ursache** | Es gab keinen zentralen Ausgabepfad: `log()` und rund 25 weitere `print()`-Aufrufe schrieben immer auf stdout. Nur der `--check`-Zweig setzte überhaupt `_GS_ARGS`, sodass eine Umschaltung für Läufe/Dry-Runs gar nicht greifen konnte. |
| **Korrigiert** | Neuer zentraler Helfer `_human()`: bei aktiven JSON-Modi (`--json-summary`/`--json-check`) geht **alles Menschliche nach stderr**, stdout gehört dem JSON. `_GS_ARGS` wird jetzt **sofort** in `main()` gesetzt, damit der Schalter auf jedem Pfad greift. Betroffen: Health-Check-Tabelle, Dry-Run-Zeilen, Agenten-Anleitung, `--list-projects`-Ausgabe, alle `log()`-Zeilen. |
| **Beweis** | `python3 see_game.py --check --json-check \| python3 -m json.tool` → ok · `--dry-run --json-summary` → `json.loads(stdout)` liefert `mode: dry-run` · ohne JSON-Schalter bleibt die Tabelle auf stdout (keine Regression für Menschen). |
| **5 neue Tests** | `TestJsonContracts`: stdout ist bei `--json-check`/`--json-summary` **ohne Vorverarbeitung** parsebar, die Tabelle steht auf stderr, die dokumentierte Shell-Pipeline läuft durch, und ohne JSON-Schalter bleibt alles beim Alten. Zusätzlich parsen vier bestehende Tests jetzt **echt** (`json.loads(stdout)` statt `stdout.index("{")`-Hack) — der Hack war der Grund, warum der Fehler nie auffiel. |

## Neu in v1.4.27 — auch die Zeiger bleiben frisch (333 Kern-Tests)

| Bereich | Was v1.4.27 bringt |
|---|---|
| **Gefunden: drei Zeiger in die Vergangenheit** | Nachdem v1.4.26 die *Zahlen* stimmig gemacht hat, zeigten drei *Verweise* weiter falsch: der QA-Kopf nannte als „geprüfte Anwendung" **v1.4.4** (und einen längst gemergten Branch-Namen), der CI-Abschnitt verwies auf „Letzter grüner Lauf: run 52175422297" (ein Lauf von vor zwanzig Versionen), und die Spielarten-Notiz in den Grenzen stand auf „(Version 1.4.1)". Wer oben einsteigt, liest zuerst etwas Falsches. |
| **Korrigiert** | QA-Kopf nennt **Stand v1.4.27** (keine Branch-Angabe mehr — die ist nach dem Merge falsch), der CI-Abschnitt gibt eine **Abfrage** statt einer eingefrorenen Run-Nummer (`gh run list --branch main --limit 3`; die konkreten Läufe stehen in Abschnitt 8), die Spielarten-Notiz sagt **Stand v1.4.27**. |
| **Damit es nicht wiederkommt** | 3 neue Tests (`TestDocFreshness`): der QA-Kopf nennt die **aktuelle** Version und keinen Branch-Namen, die Doku enthält **keine** „Letzter grüner Lauf"-Zeile (sondern die Abfrage) und die Spielarten-Notiz trägt den aktuellen Stand. |
| **Warum das zählt** | Ein Dokument, dessen *Zeiger* veralten, verliert genau die Eigenschaft, für die es existiert: Prüfbarkeit. Die Zahlen stimmten — aber der Weg dorthin führte auf einen Lauf von vor zwanzig Versionen. |

## Neu in v1.4.26 — die Doku darf nicht mehr lügen (330 Kern-Tests)

| Bereich | Was v1.4.26 bringt |
|---|---|
| **Gefunden: veraltete Aussagen im eigenen Dokument** | „Ehrliche Grenzen" behauptete **135/135** Tests für macOS und Windows — Stand v1.4.5, während die CI längst 325 fuhr (Faktor 2,4 zu niedrig). Dieselbe Passage führte den `taskkill /T`-Pfad als **ungeprüft**, während die CI-Tabelle drei Abschnitte weiter unten genau diesen Pfad als geprüft auswies. Wer eine Zahl im Dokument prüft und daneben einen Widerspruch findet, glaubt keiner der beiden. |
| **Korrigiert** | Grenzen-Abschnitt nennt jetzt `330/330` für macOS und Windows (16 POSIX-Skips), den `taskkill /T`-Pfad als **abgedeckt** und die Schnelltest-Zeile die echte Testzahl statt 125. |
| **Damit es nicht wiederkommt** | 5 neue Tests (`TestDocClaims`) zählen die Kern-Suite **selbst** über den `unittest`-Loader und prüfen nur die Stellen, die den **aktuellen** Stand beschreiben: Grenzen-Abschnitt (README + QA), Nachprüf-Befehl, Kurzfazit-Zeile, CI-Tabelle, Versionsabschnitt. Historische Abschnitte („Neu in v1.4.5") bleiben unangetastet — dort sind die alten Zahlen korrekt. |
| **Ein Test prüft den Widerspruch selbst** | Der „Nicht abgedeckt"-Teil der Grenzen darf `taskkill` nicht mehr nennen — sonst widerspricht er wieder der CI-Tabelle. |

## Neu in v1.4.25 — Wochenlauf ohne Queue-Blocker (325 Kern-Tests)

| Bereich | Was v1.4.25 bringt |
|---|---|
| **Die Ampel blockierte sich selbst** | Erster echter Lauf von `macos-weekly.yml` (Lauf `52828239219`): Pflichtspur `macos-15-intel` nach **~3 Minuten grün** (324/324 Kern-Tests, 2 Skips, 61,1 s; Suite 14/14) — der **Lauf als Ganzes blieb aber `queued`**, weil der Bonus-Job auf `macos-13` nie zugeteilt wurde. Ein hängender Job hält den Gesamtstatus bis zum Timeout (45 min) und endet dann womöglich als `cancelled`. |
| **Bonus-Job raus aus dem Wochenlauf** | Der Wochenlauf hat jetzt **genau eine** Spur: `macos-15-intel`. `macos-13` bleibt nur im CI-Workflow auf Abruf, wo ein Mensch zusieht. Ergebnis: der Wochenlauf ist nach ~3 Minuten eindeutig grün oder rot. |
| **Test hält es fest** | `TestCiWiring.test_weekly_workflow_has_no_queue_bound_bonus_job`: genau ein Job, nur `macos-15-intel`, kein „darf scheitern"-Job, Timeout ≤ 60 min. |
| **Erster bestätigter Wochenlauf** | Job `163531025978` (`macos-15-intel`): **324/324 Kern-Tests OK (2 Skips)** in 61,1 s, Suite-Gruppen 1 + 1b **14/14**, `[FAIL]-Zeilen: 0` — ausgeführt über die gemeinsame Composite Action. |

## Neu in v1.4.24 — macOS-Ampel bleibt frisch (324 Kern-Tests)

| Bereich | Was v1.4.24 bringt |
|---|---|
| **Wöchentlicher macOS-Lauf** | Neuer Workflow `macos-weekly.yml`: **montags 05:17 UTC** automatisch, jederzeit per Hand (`gh workflow run macos-weekly.yml`). Bisher lief der macOS-Nachweis nur auf Abruf — „auf macOS zuletzt grün" konnte damit unbemerkt wochenalt werden. |
| **Eine Definition statt zwei Kopien** | Die macOS-Kern-Suite ist jetzt eine **Composite Action** (`.github/actions/core-suite`): Setup, `compileall`, `ruff`, Health-Check, Kern-Suite, Suite-Gruppen 1 + 1b und Ergebnis-Annotation an genau einer Stelle. Die Jobs in `ci.yml` sind nur noch `checkout` + `uses` — vorher waren es zwei gepflegte Kopien desselben Ablaufs. |
| **Pushes bleiben unbelastet** | Die macOS-Jobs in `ci.yml` hängen weiter an `workflow_dispatch`; ein Push kann also nie an der macOS-Warteschlange scheitern. Im Wochen-Workflow ist `macos-15-intel` die Pflichtspur und `macos-13` Bonus mit `continue-on-error` (dieser Pool hat am 30.12.2026 dreimal nicht zugeteilt). |
| **Behoben: Annotation meldete Grün als Rot** | `tests/ci_annotate.py` zählte jede Zeile mit `[FAIL]` **irgendwo** darin als Fehlschlag — also auch Ausgaben des getesteten Programms (z. B. „Projekt fehlt" von `check_parallel_runs.py`). Im Windows-Job von Lauf `52823315178` stand deshalb „1 [FAIL]-Zeile" bei vollständig grünen Tests, und die Annotation wurde als `error` veröffentlicht — ein Agent hätte einen Fehlschlag gemeldet, den es nie gab. Jetzt zählt nur der Zeilenanfang. |
| **Die Verdrahtung ist selbst getestet** | 6 neue Kern-Tests (`TestCiWiring`), 5 für die Zähl-Logik (`TestAnnotationCounting`), prüfen: Workflows parsen · macOS-Jobs delegieren an genau die Action ohne Inline-Schritt · kein `macos-14` · echter Wochenplan · primäre Spur nicht „darf scheitern" · genannte Pfade existieren · nur deklarierte Eingaben · gleiche Gates wie Linux. |

## Neu in v1.4.23 — macOS erstmals grün bestätigt (313/313)

| Bereich | Was v1.4.23 bringt |
|---|---|
| **Zweiter macOS-Job** | Zusätzlich zu `macos-13` (chronisch überlastet) läuft die Kern-Suite auf `macos-15-intel` — beide **nur auf Abruf**. Zwei unabhängige Warteschlangen; ein grüner Lauf aus einem der beiden genügt als Nachweis. |
| **Warum** | Ein echter Dispatch am 30.12.2026: Lauf `52744170830` startete 11:51:46 UTC — um 12:09:47 waren **alle anderen Jobs grün**, der macOS-Job stand nach 18 Minuten immer noch auf `queued` (dann abgebrochen). Der Engpass ist die GitHub-Runner-Zuteilung, nicht der Code. |
| **Erster bestätigter macOS-Lauf** | Job `platform-macos-arm` auf `macos-15-intel`, Lauf `52749792143`: **313/313 Kern-Tests OK (2 Skips)** in 79 s, Suite 1+1b **14/14**, Health-Check grün. Die engine-freie Logik ist damit auch auf macOS belegt. |
| **Warum nicht `macos-14`** | GitHub lehnt es für dieses Repository sofort ab (*„The configuration 'macos-14-arm64-us-default' is not supported"*) — arm64 gibt es hier nicht. `macos-15-intel` ist x86 wie `macos-13`, hat aber eine eigene, offenbar verfügbare Warteschlange. |

## Neu in v1.4.22 — parallele Läufe: im echten Betrieb bewiesen

| Bereich | Was v1.4.22 bringt |
|---|---|
| **Drei echte Prozesse gleichzeitig** | `tests/check_parallel_runs.py` startet **drei** Game-Sight-Läufe parallel mit demselben `--work-dir` (gemeinsamer Godot-Cache) und verschiedenen `--out`-Ordnern — im CI mit echtem Xvfb, Mesa und Godot 4.3. Bisher war die Parallelität nur in Unit-Tests belegt. |
| **Was dabei geprüft wird** | Jeder Lauf: Exit-Code 0 und ≥ 1 echter Screenshot · `report.json` gehört zu **seinem** Ordner und die Bildpfade liegen darin (keine Vermischung) · keine Sperrdatei, kein `run_…`-Ordner, kein `.part`-Download bleibt liegen · genau **ein** entpackter Godot-Baum im Cache · Godot wurde über alle Läufe **höchstens einmal** geladen (die anderen haben auf die Cache-Sperre gewartet). |
| **Die Prüflogik ist selbst getestet** | 10 neue Kern-Tests prüfen offline, dass der Beweis nicht lügt: 0 Screenshots, fremder `out_dir`, Bild aus einem anderen Lauf, zurückgebliebene Sperre und ein halb entpackter Cache werden erkannt. |
| **Mehr Tests** | **313 Kern-Tests** (+10). |

## Neu in v1.4.21 — Langlauf-Speicher: gemessen statt behauptet

| Bereich | Was v1.4.21 bringt |
|---|---|
| **`--check` zeigt den Speicher** | Neue Komponente **`Speicher (RSS)`**: `OK 34 MB aktuell verbraucht`, ab 2 GB `FEHLT … sehr hoch; ein Lauf braucht normalerweise < 500 MB`. Auch in `--json-check` — ein Agent sieht damit sofort, ob die Maschine unter Druck steht. |
| **Gemessen statt Gefühl** | 60 Berichte hintereinander (je mit Screenshot, Fehlern, Warnungen): RSS-Wachstum **< 8 MB** — gemessen waren es ~0,5 MB über 160 Iterationen, tracemalloc-Netto **+51 KB**. 100 kaputte Rohdatensätze durch die Bereinigung: stabil. 25 `run_proc`-Aufrufe: keine Prozessgruppen-Leichen. 500× dasselbe Geheimnis: genau ein Registry-Eintrag. |
| **Auch unter Windows messbar** | `/proc` und `resource` gibt es dort nicht — die Arbeitsmenge kommt über die Win32-API (`K32GetProcessMemoryInfo`, Fallback `psapi`). Der Windows-Lauf hat diese Lücke gefunden. |
| **Ehrliche Grenze** | Gemessen sind hunderte Iterationen in einem Prozess, nicht Stunden Betrieb. Die Zahl ist jetzt aber jederzeit per `--check` abrufbar. |
| **Mehr Tests** | **303 Kern-Tests** (+6), Coverage **61 %** (CI-Messung). |

## Neu in v1.4.20 — die Coverage-Zahl sagt jetzt die Wahrheit (51 % → 62 %)

| Bereich | Was v1.4.20 bringt |
|---|---|
| **Kindprozesse werden mitgemessen** | Ein großer Teil der Tests startet `see_game.py` als eigenen Prozess — `coverage run` sah davon nichts. Mit `.coveragerc` (`parallel = true`) und `COVERAGE_PROCESS_START` plus `coverage combine` zählen die CLI-Wege mit: **51 % → 62 %**. Die CI-Schwelle steigt entsprechend von 40 % auf **55 %**. |
| **14 neue Tests für die Entscheidungswege** | Genau die Stellen, an denen Game Sight sagt, **warum** ein Lauf nicht geht: `--dry-run --json-summary` (inkl. Invariante „Exit-Code 0 nur ohne Probleme"), grüner Godot-Dry-Run, `--repo` mit lokalem Repository inklusive **Pfad-Escape-Schutz** und Alternativ-Vorschlag bei fehlendem Unterordner, `--zip`-Quelle, `--list-projects` (verschachtelt und ehrlich leer), `find_chromium_binary` (nur ausführbare Dateien). |
| **Browser-Entscheidung ist umgebungsunabhängig getestet** | `web_browser_status()` entscheidet „kein Browser“ bzw. „Browser: …“; die CI-Runner bringen echte Chromium-Builds mit, deshalb nehmen die CLI-Tests die Umgebung als Oracle statt sie zu erraten. |
| **Die Messung selbst ist getestet** | Drei Tests halten fest, dass `.coveragerc` Subprozesse misst, die CI `COVERAGE_PROCESS_START` setzt und `coverage combine` aufruft und die Schwelle nicht unter 50 % fällt. |
| **Mehr Tests** | **297 Kern-Tests** (+18), Coverage **62 %**. |

## Neu in v1.4.19 — der gemeinsame Cache hält parallele Läufe aus

| Bereich | Was v1.4.19 bringt |
|---|---|
| **Kein zerschossener Godot-Cache** | Zwei Läufe mit demselben `--work-dir` luden in **dieselbe** ZIP-Datei und entpackten in **denselben** Ordner (inklusive `rmtree` davor). Ein Lauf konnte dem anderen die Binary unter den Füßen wegräumen. Jetzt serialisiert eine **Cache-Sperre** nur das Befüllen — danach wird erneut geprüft, ob der andere Lauf schon fertig ist. Gilt genauso für das rootless .NET-SDK. |
| **Downloads sind atomar** | Geladen wird nach `<name>.part<pid>`, erst nach Erfolg folgt `os.replace`. Ein abgebrochener Download hinterlässt keine abgeschnittene ZIP-Datei mehr, die später wie ein gültiger Cache-Eintrag aussieht. |
| **Entpacken ist atomar** | `unpack_zip_atomic()` entpackt in einen `.tmp_…`-Ordner und ersetzt dann den Zielordner in einem Schritt — Mitleser sehen entweder den alten oder den vollständigen neuen Stand. |
| **Die Sperre blockiert nie ewig** | Karteileichen toter Prozesse werden übernommen; nach 900 s Wartezeit geht es mit Warnung ohne Sperre weiter. Ein Cache ist ein Beschleuniger, kein Grund für einen hängenden Lauf. |
| **Mehr Tests** | **279 Kern-Tests** (+11), Coverage **51 %** — inklusive zwei echter Threads, die zusammen einen Cache füllen. |

## Neu in v1.4.18 — parallele Läufe stören sich nicht mehr

| Bereich | Was v1.4.18 bringt |
|---|---|
| **Abbruch trifft nur eigene Prozesse** | Game Sight merkte sich bisher nur die PID seiner Kindprozesse. PIDs werden wiederverwendet — endet das Kind vorher, gehört dieselbe PID einem fremden Prozess, und `killpg(pid, SIGKILL)` trifft dessen **komplette Gruppe**. Jetzt wird zusätzlich die Startzeit aus `/proc/<pid>/stat` gemerkt und vor dem Töten verglichen: passt sie nicht, passiert **nichts**. |
| **Eigenes HOME pro Lauf** | Zwei Läufe mit demselben `--work-dir` schrieben vorher in dasselbe `isolated_home` — also in dieselbe Godot-Editor-Konfiguration, dieselben XDG-Caches, dasselbe `TMPDIR`. Jetzt hat jeder Lauf sein eigenes HOME (`run_…/isolated_home`); nur der per SHA-512 geprüfte Godot-Download-Cache bleibt geteilt. Das Chromium-CLI-Profil enthält zusätzlich PID + Nanosekunden, statt sich auf die Sekunde zu verlassen. |
| **Mehr Tests** | **268 Kern-Tests** (+8), Coverage **50 %**: u. a. echter Kindprozess mit absichtlich falscher Startzeit (muss überleben) und eigener Kindprozess (muss sterben). |

## Neu in v1.4.17 — ein kaputtes Feld kostet nie mehr den ganzen Bericht

| Bereich | Was v1.4.17 bringt |
|---|---|
| **Bericht überlebt unbrauchbare Rohdaten** | `write_reports` prüfte die Laufdaten nicht: `project_meta=None`, `records=None`, eine Zahl als Bildpfad, `js_errors=[None]`, `import_info=None` oder ein fremdes Objekt in `details` beendeten den Bericht mit `AttributeError`/`TypeError`/`KeyError`. Ergebnis war der schlechteste Zustand überhaupt: **Screenshots liegen auf der Platte, aber es gibt keinen Bericht, der sie nennt.** Ein Fuzz mit 67 feindseligen Varianten stürzte in **21** davon ab — jetzt in **0**. |
| **Korrekturen werden genannt** | Neue Funktion `sanitize_report_input()` normalisiert alles vor dem Schreiben (Diktate, Listen, Texte, Pfade, Laufzeit inkl. `NaN`/`inf`, Werkzeug-Umgebung). Jede Korrektur steht im Bericht („Der Bericht enthielt unbrauchbare Rohdaten …") und in `report.json` unter `report_notes` — nichts wird stillschweigend geschluckt. |
| **Mehr Tests** | **260 Kern-Tests** (+4), Coverage **50 %** (vorher 48 %): `TestReportFuzz` prüft 17 feindselige Varianten als Subtests und dass jeder Lauf drei Dateien erzeugt. |

## Neu in v1.4.16 — die Godot-Versionen werden jetzt wirklich geprüft

| Bereich | Was v1.4.16 bringt |
|---|---|
| **Älteste unterstützte Godot-Version wird echt getestet** | Neuer CI-Job `godot-compat` startet eine offizielle Demo mit **Godot 4.3-stable** — der ältesten Version, die Game Sight unterstützt. Bisher lief in der CI immer nur die Default-Version (4.7.2); „unterstützt 4.3" war damit eine Behauptung. Geprüft werden Exit-Code, Screenshot-Anzahl und der Bericht; die Bilder landen als Artefakt. |
| **Offline-Tabelle gegen die echten Tags geprüft** | Wenn GitHub gerade nicht erreichbar ist, nimmt Game Sight die hinterlegten Versionen (`VERIFIED_FALLBACK_TAGS`). Genau dann darf dort kein Tippfehler stehen. `tests/check_godot_tags.py` vergleicht die Tabelle bei jedem Push mit den echten Release-Tags (derzeit 81) **und** dem Download-URL-Schema — 12 Prüfungen. Ohne Netz: `[SKIP]`, Exit-Code 0. |
| **Mehr Tests** | **256 Kern-Tests** (+2), Coverage **48 %**: die Tabelle muss zur Minor-Version passen (`4.4` → `4.4.x-stable`), die Default-Version muss in der Tabelle stehen, das Prüfskript muss ohne Netz importierbar sein. |

## Neu in v1.4.15 — `--check` kennt jetzt die Sperre, und tote Schalter fallen auf

| Bereich | Was v1.4.15 bringt |
|---|---|
| **`--check` zeigt die Ausgabeordner-Sperre** | `Ausgabeordner-Sperre OK /var/tmp/x frei` oder `FEHLT … ist von PID 1234 belegt (seit …) → dieser Lauf würde mit Exit-Code 4 abbrechen`. Eine tote PID gilt als frei; auch als Komponente in `--json-check`. |
| **Tote Schalter fallen auf** | Ein Test prüft, dass **jeder** in Quelltext, README, CHANGELOG und QA-Bericht genannte Schalter-Namen (mit zwei Bindestrichen) existiert (Fremd-Flags von Godot/Chromium/git/curl/dotnet/npm/gh sind explizit gelistet). Er hat sofort einen echten Fehler gefunden: die Meldung bei zu wenig Platz empfahl einen Schalter „no-copy", den es nie gab — jetzt steht dort `--work-dir` (den gibt es wirklich). |
| **Mehr Tests** | **254 Kern-Tests** (+6), Coverage **48 %**; zusätzlich prüft ein Test, dass die wichtigen Schalter in `--help` auftauchen. |

## Neu in v1.4.14 — der lokale Webserver ist jetzt selbst getestet

| Bereich | Was v1.4.14 bringt |
|---|---|
| **MIME-Typen garantiert richtig** | `.wasm` → `application/wasm`, `.pck` → `application/octet-stream`, `.js`/`.json`/`.glb` korrekt — mit falschem Typ bricht der Streaming-Start von Godot 4. Jetzt per echtem HTTP-Test festgenagelt. |
| **COOP/COEP nur bei Bedarf** | Neue testbare Funktion `web_should_enable_coi()` (automatisch an, wenn `.wasm`/`.pck` daneben liegen) und Tests für beide Fälle — ohne diese Header gibt es kein SharedArrayBuffer (Threads). |
| **Sicherheit des Servers geprüft** | Pfad-Traversal (`/../`, URL-kodiert, verschachtelt) liest nichts außerhalb des ausgelieferten Ordners; der Server bindet nur an `127.0.0.1`. |
| **Spam-Schutz** | Ein Spiel, das hunderte fehlende Dateien anfragt, flutet weder Speicher noch Bericht (`HTTP_ERRORS_MAX = 200`). |
| **Mehr Tests** | **248 Kern-Tests** (+9), Coverage **48 %** — die Server-Tests laufen mit echtem `ThreadingHTTPServer`. |

## Neu in v1.4.13 — keine Altlasten im Ausgabeordner

| Bereich | Was v1.4.13 bringt |
|---|---|
| **Nur aktuelle Bilder im Ordner** | Der Standard-Ausgabeordner wird wiederverwendet. Bisher blieb `02_kontaktblatt.jpg` eines älteren, größeren Laufs liegen (samt alter Einzelbilder in `shots/`) — ein Agent, der den Ordner zeigt, präsentierte damit **veraltete** Bilder als aktuell. Jetzt räumt der Lauf seine Altlasten weg und schreibt es in den Bericht: „**Aufgeräumt:** 10 veraltete Einzelbilder und 1 Kontaktblatt aus früheren Läufen …". |
| **Vorsichtig dabei** | Aufgeräumt wird nur, wenn der Lauf selbst Bilder/Blätter erzeugt hat (0-Screenshot-Lauf zerstört nichts) und nur eigene Bilddateien — `report.json`, `logs/`, `galerie.html`, Sperrdatei bleiben. |
| **Mehr Tests** | **239 Kern-Tests** (+6), Coverage **48 %** — inkl. Nachweis, dass ein zweiter Lauf nur seine eigenen Shots hinterlässt. |

## Neu in v1.4.12 — ein Token landet garantiert nicht im Bericht

| Bereich | Was v1.4.12 bringt |
|---|---|
| **Redaktion greift überall** | `redact` reinigte bisher nur das **Logfile**. Die *zurückgegebenen* Ausgaben eines Kindprozesses gingen unverändert in Fehlermeldungen — und damit in `BERICHT_FUER_AGENTEN.md`/`report.json`. Live nachgewiesen: ein gesprächiges `git` (z. B. mit `GIT_CURL_VERBOSE=1`) schrieb `AUTHORIZATION: bearer ghp_…` in den Notfallbericht. Jetzt gilt eine zentrale Geheimnis-Registry (`register_secret`/`scrub_secrets`), die bei `log()`, `run_proc()` **und** `atomic_write_text()` entschärft. |
| **Zugangsdaten in URLs** | `--repo https://user:token@github.com/…` wird erkannt: das Passwort wird registriert, maskiert geloggt (`bob:***@github.com`) und im Bericht nie gezeigt — plus Hinweis, stattdessen `GITHUB_TOKEN` zu nutzen (taucht nicht in `ps` auf). |
| **Ehrlich bleibt ehrlich** | Die echte Fehlermeldung (`Authentication failed for private repo`) steht weiterhin im Bericht — nur ohne Geheimnis. |
| **Mehr Tests** | **233 Kern-Tests** (+9), Coverage **47 %** — inkl. End-to-End mit einem **Fake-`git`**, das den Authorization-Header ausgibt: Konsole, Bericht, JSON und Clone-Log bleiben sauber. |

## Neu in v1.4.11 — ein Symlink im Projekt kann nicht mehr die Platte füllen

| Bereich | Was v1.4.11 bringt |
|---|---|
| **`/dev/zero`-Symlink entschärft** | Ein Symlink auf eine Sonderdatei ließ `copytree` unendlich kopieren — live: **ENOSPC nach mehreren GB**. Solche Links werden erkannt und übersprungen. |
| **Sonderdateien brechen nichts mehr ab** | FIFO/Pipe, Unix-Socket, kaputte Symlinks und unlesbare Dateien ließen den ganzen Lauf mit `shutil.Error` scheitern. Jetzt: überspringen, im Bericht nennen (`copy_skipped_entries`), weitermachen. |
| **Platz-Check vor dem Kopieren** | Projekt größer als `(frei − 200 MB) × 85 %` → Klartext-Abbruch **vor** dem Kopieren. Ignorierte Ordner (`.git`, `node_modules`) zählen nicht mit. |
| **Mehr Tests** | **224 Kern-Tests** (+11), Coverage **47 %** — inkl. Nachweis, dass die Kopie bei einem `/dev/zero`-Link **unter 1 MB** bleibt. |

## Neu in v1.4.10 — parallele Läufe vermischen keine Berichte mehr

| Bereich | Was v1.4.10 bringt |
|---|---|
| **Ausgabeordner ist gesperrt** | Zwei Läufe in denselben `--out`-Ordner schrieben bisher beide `shots/f0001.png` und `BERICHT_FUER_AGENTEN.md` — der Bericht zeigte dann Bilder des *anderen* Laufs. Jetzt hält ein Lauf eine Sperre (`.game_sight.lock`: PID, Host, Startzeit); der zweite endet **sofort mit Exit-Code 4** und einer Meldung, die PID, Host und den Ausweg nennt. |
| **Karteileichen blockieren nicht** | Ist der Sperr-Inhaber tot, wird die Sperre übernommen und protokolliert; unlesbare Sperren gelten nach 10 s als Karteileiche. |
| **`--allow-parallel`** | Für bewusst parallele Läufe — Sperre wird ignoriert, der Hilfetext sagt ehrlich, dass sich Berichte dann vermischen können. |
| **Mehr Tests** | **213 Kern-Tests** (+9), Coverage **46 %**: Sperrlogik inkl. toter/frischer/kaputter Sperren, `_pid_alive`-Randfälle und zwei echte CLI-Läufe (rc 4 bei fremder Sperre, Freigabe am Laufende). |

## Neu in v1.4.9 — ZIP-Entpacken fragt vorher, wie viel Platz da ist

| Bereich | Was v1.4.9 bringt |
|---|---|
| **Kein vollgelaufenes Dateisystem durch ein ZIP** | Bisher zählten nur absolute Grenzen (200 000 Einträge, 8 GB). Auf einem Rechner mit 3 GB frei lief ein 4-GB-ZIP mitten in die volle Platte. Jetzt gilt zusätzlich **`(frei − 200 MB Reserve) × 70 %`** — und die Ablehnung kommt **vor** dem ersten Byte: „ZIP ist entpackt 4.0 GB, aber es sind nur 2.0 GB verfügbar …". |
| **Platz wird beim Entpacken laufend geprüft** | Alle 16 MB: läuft die Platte durch einen parallelen Schreiber voll, bricht Game Sight kontrolliert ab und entfernt den halb entpackten Ordner. |
| **Klare Meldungen statt Traceback** | Beschädigte Einträge (CRC), Schreibfehler und Ablehnungen nennen den Grund auf Deutsch; es bleibt kein halber/leerer Ordner zurück. |
| **Echtes Ausführbar-Bit** | `safe_extract_zip` entpackt in 1-MB-Chunks selbst statt per `extractall()` — dadurch bleiben `+x`-Bits aus dem ZIP erhalten (Godot-Projekte mit `.sh`-Startskripten). |
| **Mehr Tests** | **204 Kern-Tests** (+7), Coverage **45 %**; der Disk-voll-Test prüft auf einem echten 24-MB-`tmpfs` jetzt **16** Punkte (u. a. ZIP-Ablehnung ohne Platzverbrauch). |

## Neu in v1.4.8 — ein `kill` von außen räumt jetzt auf

| Bereich | Was v1.4.8 bringt |
|---|---|
| **SIGTERM/SIGHUP räumen auf** | Wird Game Sight von außen beendet (Timeout, CI-Abbruch, `kill`), stirbt Python normalerweise **sofort** — kein `finally`, kein Bericht, und die Godot-/Xvfb-Kinder (eigene Session!) **überleben** den Elternprozess, während die Projektkopie liegen bleibt. Jetzt wird daraus ein geordneter Abbruch: Kindprozessgruppen beendet, Notfallbericht geschrieben, Arbeitsordner aufgeräumt. Exit-Code **143** (SIGTERM), **129** (SIGHUP), Strg-C bleibt **130**. |
| **Ehrlicher Abbruchgrund** | Der Bericht sagt, was wirklich passierte — „abgebrochen (SIGTERM von außen (Timeout/Cancel))" statt pauschal „Strg-C". |
| **Sicherheitsnetz** | Beim Verlassen werden noch aktive Kindprozessgruppen immer beendet und protokolliert, nicht nur im Strg-C-Zweig. |
| **Mehr Tests** | **197 Kern-Tests** (vorher 192), Coverage **44 %**: Exit-Codes, Handler-Installation (inkl. No-op im Neben-Thread), direkter Handler-Aufruf und ein **echter** End-to-End-Test (SIGTERM an den Elternprozess → Enkelkind tot, rc 143). |

## Neu in v1.4.7 — Robustheit gegen kaputte Ausgaben und mehr Testtiefe

| Bereich | Was v1.4.7 bringt |
|---|---|
| **Kein Absturz mehr an kaputten Logs** | Kindprozess-Ausgaben werden mit `errors="replace"` gelesen. Vorher riss **ein einziges ungültiges Byte** (kaputtes Werkzeug, fremde Codepage, Binärmüll) den ganzen Lauf ab — gefunden von einem Fuzz-Test, behoben und mit Tests festgenagelt (UTF-8-Müll, UTF-16, Umlaute). |
| **Kontaktblätter ohne vorhandenen Zielordner** | `make_contact_sheets` legte den Ausgabeordner nicht selbst an: das Speichern scheiterte, der Fehler wurde als „Pillow fehlgeschlagen" verschluckt und der Bericht behauptete „kein Kontaktblatt". Jetzt legt die Funktion den Ordner an. |
| **Fuzz-Rauchtest** | Fester Seed, 500+ zufällige Eingaben gegen Logparser, Frame-Parser, CLI-Entschärfung, Text-Entschärfung und ZIP-Extraktor: kein Absturz, Invarianten halten. |
| **Mehr Tests, mehr Abdeckung** | **192 Kern-Tests** (vorher 153), Coverage **39 % → 44 %**. Neu geprüft: Chromium-Erkennung, `download_file` mit echten `file://`-URLs, Rekonstruktion abgebrochener Läufe, Bildanalyse und Kontaktblätter (Pillow). |
| **Keine Plattenfresser durch Abbrüche** | Nach einem harten Abbruch (SIGKILL/Timeout) blieb die komplette isolierte Projektkopie in `run_*` **für immer** liegen. `prune_stale_run_dirs` räumt jetzt zweistufig auf: leere Rest-Ordner ab **24 h**, volle (Kopie) ab **72 h**, Fremdordner (`godot_cache`, `isolated_home`, …) nie. Das ist genau der Fall, den der Disk-voll-Test als Risiko zeigt. |
| **Coverage-Schwelle** | Die CI bricht jetzt unter **40 %** Coverage ab (`coverage report --fail-under=40`) — Rückschritte fallen sofort auf. |

## Neu in v1.4.6 — volle Festplatte, fremde Projektnamen und mehr Testtiefe

| Bereich | Was v1.4.6 bringt |
|---|---|
| **Volle Festplatte ist jetzt getestet** | `tests/test_disk_full.py` legt ein 24-MB-`tmpfs` an, füllt es und prüft: vorhandener Bericht bleibt **heil** (kein 0-Byte-File), keine `.part`-Reste, `copy_project_to` bricht ab, Quellprojekt unangetastet, echter CLI-Lauf endet mit **`rc=2`**, deutscher Meldung, **ohne Traceback** und schreibt den Notfallbericht. Läuft im CI-Lint-Job mit root; ohne root sauberes `[SKIP]` mit Nachhol-Befehl. |
| **`--check --work-dir` wirkt jetzt** | Vorher prüfte `--check` immer den Default-Ordner — die Platz-Warnung galt also für die falsche Platte. Jetzt zählt der Ordner, den ein Lauf wirklich benutzt. |
| **Kein Markdown-Injection-Risiko mehr** | Projektname, Szenennamen, UI-Texte und Fehlermeldungen stammen aus dem (potenziell fremden) Spiel. `<`/`>` und Backticks werden beim Einbau in `BERICHT_FUER_AGENTEN.md` entschärft (z. B. `<img onerror=…>` landet nicht mehr roh im Bericht), Pipes werden in Tabellenzellen ersetzt. `report.json` bleibt roh und ehrlich. |
| **Mehr offizielle Godot-Demos** | Gruppe 12 war auf drei fest verdrahtete Demos beschränkt. Jetzt wird **jede** Demo mit `project.godot` im Demos-Ordner geprüft (CI: fünf — `dodge_the_creeps`, `control_gallery`, `squash_the_creeps`, `rich_text_bbcode`, `custom_drawing`); ein weiterer Download (`tests/fetch_godot_demo.py`) erweitert die Abdeckung ohne Codeänderung. Godot-Job: **39/39** Prüfungen. |
| **Mehr Testtiefe** | **153 Kern-Tests** (vorher 135), Coverage der Kern-Tests **32 % → 36 %**: die komplette Berichts-Ausgabe (`write_reports`) wird jetzt ohne Engine geprüft — Markdown-Abschnitte, JSON-Vertrag, Galerie, Fehler-Gruppierung, Szenen-Stichprobe, Escaping, Atomarität. |

## Neu in v1.4.5 — auch außerhalb von Linux getestet (und dort lauffähig gemacht)

| Bereich | Was v1.4.5 bringt |
|---|---|
| **CI-Plattform-Matrix** | Die engine-freie Kern-Suite läuft jetzt zusätzlich auf **Windows** (bei jedem Push, Lauf `52284380352`) und **macOS** (auf Abruf, Lauf `52285043991`, weil der arm64-macOS-Pool knapp ist). Ergebnis: **macOS 135/135 + Suite 14/14 grün**, **Windows 135/135 grün mit 4 übersprungenen POSIX-Tests**. Die Engine-E2E-Tests (Godot/Web/C#) bleiben Linux, weil dort Xvfb + Mesa llvmpipe nötig sind. |
| **Der erste Windows-Lauf hat echte Fehler gefunden** | 10 von 135 Tests waren rot: `%TEMP%` liefert 8.3-Kurznamen (`RUNNER~1`), Windows bringt einen **WSL-`bash`-Stub** im `PATH` (der ohne Distro scheitert), die Auto-Suche suchte im nicht existierenden `/home/user`, und `zipfile` normalisiert Pfadtrenner. Alles behoben bzw. mit klarer Begründung übersprungen — nicht „grün geredet“. |
| **Plattformbewusste Ordner** | `--out` und Arbeitsordner richten sich nach dem System (`%LOCALAPPDATA%/game_sight_out` bzw. `~/Library/Caches/game_sight/work`), Env-Overrides `GAME_SIGHT_OUT` / `GAME_SIGHT_WORK_DIR`. Die Auto-Suche nutzt außerhalb von Linux das Home-Verzeichnis statt eines hart kodierten `/home/user`. |
| **Nebenbei einen Race gefunden und behoben** | `atomic_write_text` benutzte einen nur PID-basierten Temp-Namen: zwei Threads im selben Prozess teilten sich eine `.part`-Datei, ein `os.replace` konnte eine noch **leere** Datei an ihren Platz schieben (Leser sahen kurz 0 Byte). Jetzt `tempfile.mkstemp`. Aufgefallen ist es dem eigenen Parallelitäts-Test aus v1.4.4, der sporadisch rot wurde. |
| **Tests** | 135 Kern-Tests (vorher 125): Default-Ordner pro Plattform, Env-Overrides, Schreibbarkeit des Arbeitsordners. |

## Neu in v1.4.4 — Feinschliff für Betrieb und Werkzeuge

| Bereich | Was v1.4.4 bringt |
|---|---|
| **`--check` sagt mehr** | Zwei neue Zeilen: **`Web-Export-Templates`** (für eigene HTML5-Exporte / Test-Gruppe 10) und **`Godot-Demos (Cache)`** (Test-Gruppe 12) — jeweils mit dem exakten Befehl zum Nachholen. Ein Agent sieht damit vorab, was für Zusatz-Features fehlt, statt es im Lauf zu erraten. |
| **Klarere ZIP-Fehler** | Eine kaputte ZIP-Datei meldet jetzt „Das ist keine gültige ZIP-Datei: …“ (statt englischem `BadZipFile`-Traceback), eine leere ZIP „ZIP enthält keine Dateien“ — beides als sauberer `ValueError`. |
| **Reproduzierbares Lint** | Neu `pyproject.toml` (Metadaten + Ruff-Konfiguration: `E9`/`F`, Zeilenlänge 130). Die CI ruft nur noch `ruff check .` auf — dieselbe Konfiguration gilt lokal, ohne lange Kommandozeile. |
| **Härter getestet** | 125 Kern-Tests (vorher 120): parallele Schreiber (zwei Threads, 240 Schreibvorgänge — nie eine halbe `report.json`), 1,6-MB-Godot-Log in unter 5 s geparst (kein quadratisches Verhalten), leere/kaputte ZIPs, neue `--check`-Zeilen. |

## Neu in v1.4.3 — echter Godot-Web-Export in der CI

| Bereich | Was v1.4.3 bringt |
|---|---|
| **Gruppe 10 läuft jetzt wirklich** | Der letzte komplett ungetestete Pfad ist zu: `tests/fetch_export_templates.py` holt die offiziellen Export-Templates (`Godot_v<tag>_export_templates.tpz`, ~1,3 GB) **einmalig in einen Cache** außerhalb des Repos und entpackt daraus nur `web_nothreads_release.zip` / `web_release.zip` (Backslash-Pfade in Windows-Archiven inklusive). Der Web-CI-Job exportiert damit ein Text-Fixture mit Godot zu einem echten HTML5-Build (`index.html` + `.pck` + `.wasm`) und **spielt ihn im Chromium** — inkl. Klick-Test im Canvas. |
| **Selbstheilende Gruppe 10** | Fehlt ein lokales Godot-Binary, holt sich der Test es jetzt selbst (wie der Hauptlauf); fehlen Templates, wird die Gruppe `[SKIP]` **mit dem exakten Befehl** zum Nachholen gemeldet — statt eines falschen Grün oder eines harten Fails. |
| **Tests** | 120 Kern-Tests (vorher 112): Template-Extraktor (nur Web-Teil, flach entpackt, Windows-Backslash-Pfade, defekter Cache → Exit 1, Paket ohne Web-Templates → Exit 2, Dry-Run lädt nichts). |

## Neu in v1.4.2 — offizielle Godot-Demos + Coverage in der CI

| Bereich | Was v1.4.2 bringt |
|---|---|
| **Echte Fremdprojekte in der CI** | Neues Werkzeug `tests/fetch_godot_demo.py` lädt ein **einzelnes offizielles Godot-Demo** spärlich über die GitHub-API (statt das mehrere hundert MB große Sammelrepo zu klonen): `python3 tests/fetch_godot_demo.py --demo 2d/dodge_the_creeps`. Die CI holt damit `dodge_the_creeps` (2D), `control_gallery` (UI) und `squash_the_creeps` (3D) und rendert sie live (Suite-Gruppe 12) — inkl. Beweis, dass das Original unverändert bleibt (SHA-256). Fällt der Download aus, wird die Gruppe ehrlich `[SKIP]` statt rot. |
| **Coverage sichtbar** | Der Lint-Job fährt die Kern-Tests unter `coverage` und veröffentlicht die `TOTAL`-Zeile in der Check-Run-Annotation. Bewusst **ohne Schwelle**: die Engine-Pfade (Godot-/Browser-Sitzungen) decken die E2E-Gruppen ab, nicht die Unit-Tests — der Prozentwert der Unit-Tests allein wäre irreführend. |
| **Tests** | 112 Kern-Tests (vorher 97): Demo-Fetcher (Dateiplan, Skip-Regeln, Größenlimit, Dry-Run, Fehlerpfad), Bild-Differenz (`sig_diff_pct`), HTML-Escaping, Szenen-Label, isolierte Umgebung. |

## Neu in v1.4.1 — Robustheit im Betrieb

Kleine, aber praxisrelevante Nacharbeit (vollständige Historie: `CHANGELOG.md`):

| Bereich | Was v1.4.1 verbessert |
|---|---|
| **Atomare Dateien** | Bericht, `report.json` und `galerie.html` werden über eine temporäre Datei + `os.replace` geschrieben. Ein zweiter paralleler Lauf in denselben `--out`-Ordner oder ein voller Datenträger kann keine halbe Datei mehr sichtbar machen. |
| **Saubere Überschriften** | Projektnamen mit Zeilenumbrüchen/Tabs werden für die Markdown-Überschrift zusammengefasst (`md_plain`) — der Bericht bleibt korrekt formatiert. |
| **Nicht-Linux** | Prozessgruppen werden plattformabhängig beendet (`killpg` bzw. `taskkill /T`), und es gibt einen ehrlichen `Plattform-Hinweis`: Windows/macOS sind **nicht** getestet (Empfehlung WSL2/Linux-Container); `--check` zeigt eine Zeile `Plattform`. |
| **Doku = Realität** | `repo_templates/` (AGENTS-, Prompt- und gitignore-Vorlagen) und `examples/` (Beispiel-Kontaktblätter + Offline-Galerie) existieren jetzt wirklich — vorher verwies das README auf nicht vorhandene Ordner. |
| **Tests** | 97 Kern-Tests (statt 40 vor der Finalisierung), neu u. a. für Bericht/JSON/Galerie ohne Engine, atomare Schreibvorgänge, HTML-/Markdown-Escaping bei böswilligen Projektnamen, Plattform-Hinweise, Timeout-Kill der Prozessgruppe, Projekt-/Web-Erkennung, Token-Redaktion im Logfile und die `--guide`-Anweisung. |

## Neu in v1.4.0 — Härtung nach dem systematischen QA-Durchlauf

v1.4.0 schließt **alle** im QA-Bericht (`TESTBERICHT_QA.md`, Abschnitt 4) dokumentierten Rest-Risiken. Es gibt **keine neuen Pflichtparameter** — bestehende Aufrufe funktionieren unverändert.

| Bereich | Was v1.4.0 verbessert |
|---|---|
| **Download-Integrität** | Die automatisch geladene Godot-Binary wird gegen die **offizielle `SHA512-SUMS.txt`** der jeweiligen Release geprüft. Bei Abweichung wird der Download **gelöscht** und der Lauf mit klarer Meldung abgebrochen (statt eine manipulierte/defekte Datei zu starten). Ergebnis steht im Bericht: „(SHA-512 verifiziert)“, ungeprüfte Downloads werden als solche benannt. |
| **Token-Handling** | Das GitHub-Token für private `--repo`-Klone steht nicht mehr in der Prozessliste (`ps`), sondern nur in der Umgebung des einen `git`-Prozesses (`GIT_CONFIG_COUNT`/`GIT_CONFIG_KEY_0`/`GIT_CONFIG_VALUE_0`) und wird in Logs weiterhin redigiert. |
| **ZIP-Sicherheit** | ZIPs mit **Backslash-Pfaden** (`..\..\evil.txt`) werden wie Zip-Slip-Versuche abgewiesen; zusätzlich gelten die ZIP-Limits (max. 200 000 Einträge, max. 8 GB entpackt). |
| **`project.godot`-Parser** | Mehrzeilige Arrays (`config/features=PackedStringArray("4.6",` ↵ `"GL Compatibility")`) werden korrekt zusammengeführt — Engine-Version und C#-Erkennung stimmen damit auch bei von Hand umbrochenen Projektdateien. |
| **Symlink-Schleifen** | Ein Projekt, das auf sich selbst (oder ein übergeordnetes Verzeichnis) verlinkt, führt zu einer **klaren Fehlermeldung** statt zu einem hängenden Kopiervorgang. Normale (nicht-schleifende) Symlinks werden weiterhin mitkopiert. |
| **Parameter-Validierung** | Ungültige Werte (`--frames abc`, `--web-size quatsch`, `--main-timeout -1`, `--resolution 0x0`, …) werden nicht mehr still ignoriert: Game Sight korrigiert sie und schreibt **`Parameter-Hinweis: …`** ins Log (bei `--json-summary` auf stderr, damit das JSON sauber bleibt). |
| **`--dry-run` ist jetzt billig** | Der Startbarkeits-Test **kopiert lokale Projekte nicht mehr** (bei großen Repos spürbar schneller, kein zusätzlicher Plattenplatz). `--repo`/`--zip` werden wie bisher entpackt. Im JSON steht dann `"copy_skipped": true`. |
| **`--list-projects` liest nur** | Auch die Projektliste arbeitet ohne Kopie und räumt ihren Lauf-Ordner **in jedem** Fall auf (vorher blieb beim Fehlerpfad ein leerer Ordner liegen). |
| **Notfall-Bericht** | Fehlermeldungen im Markdown-Bericht werden entschärft (Backticks, Zeilenumbrüche), damit ein Fehlertext nie das Format des Berichts zerlegt. |
| **Aufräumen** | Leere `run_*`-Restordner hart abgebrochener Läufe werden beim nächsten Start (älter als 24 h) automatisch entfernt — laufende und fremde Ordner bleiben unberührt. |
| **`--check`** | Prüft zusätzlich **Schreibrechte** im Arbeitsverzeichnis (echter Schreibtest), warnt unter 3 GB freiem Platz und zeigt bereits **gecachte Godot-Binaries** inkl. Verifikationsstatus. |
| **Testsuite** | Die Kern-Tests decken alle obigen Punkte als Regressionstests ab (Prüfsummen-Pfade, Token-Env, Backslash-ZIP, mehrzeilige Features, Symlink-Schleife, Argument-Korrektur, `--dry-run` ohne Kopie, Restordner-Aufräumen). Gruppen, die nur wegen fehlender Umgebung (kein Xvfb/Browser) nicht laufen können, werden jetzt sauber als **`[SKIP]`** statt als Fehler gemeldet. |

Details, Reproduktionen und Messwerte: `TESTBERICHT_QA.md` (Abschnitte 3 und 4).

### Minimales Workflow für einen Agenten (3 Befehle)
```bash
# 1. Prüfe Umgebung (was ist bereit?)
python3 see_game.py --check

# 2. Schneller erster Blick (oder voller Lauf ohne --quick)
python3 see_game.py --project . --quick --json-summary --guide

# 3. Vollständiger Lauf mit Stichprobe
python3 see_game.py --project . --json-summary --guide
```

## Ehrliche Grenzen — was du wissen musst

1. **Unterstützte Spielarten (Stand v1.4.60):** **Godot 4.x** — GDScript **und** C#/.NET auf Desktop (live getestet an 4.7.x; Binary-Auflösung und HTTP-200/206-Prüfungen für `4.3`, `4.4.1`, `4.5.2`, `4.6.3`, `4.7.2` belegt) — und **HTML5/Web-Spiele** (statisches JS/Canvas/WebGL, Vite-Builds sofern npm-Registry erreichbar, sowie **fertige Godot-Web-Exporte** mit `.wasm`/`.pck`).
2. **Godot 3 (`config_version=3`):** Wird erkannt und gibt eine deutliche Warnung im Bericht aus, weil Game Sights Rendering-Aufrufe und Autoload für Godot 4 geschrieben sind. Für echte Godot-3-Projekte ist das Paket nicht optimiert.
3. **C# / .NET (seit v1.1.0 live bewiesen — mit klaren Bedingungen):** C#-Projekte funktionieren jetzt end-to-end live (Kompilieren, Mono-Godot-Start, Button-Klick in C#-Methode, Screenshots des laufenden C#-Spiels — in unserer Suite getestet an einem C#-Projekt **ohne eigene `.csproj`** und mit abweichendem Projektnamen). Zu beachten:
   - **Kein C#-Web-Export:** Laut offizieller Godot-Doku (*"Projects written in C# using Godot 4 currently cannot be exported to the web platform"*) kann Game Sight C#-Projekte nur als **Linux-Desktop-Build mit Mono-Godot** starten, nicht über das Web-Modul.
   - **Erst-Download beim C#-Einsatz kostet einmal Zeit & Netz:** Ist weder Mono-Godot im Cache (~108 MB ZIP) noch ein `.NET SDK` auf dem Rechner (~200 MB via `dotnet-install.sh`), lädt Game Sight beides beim ersten C#-Projekt aus dem Internet — und `dotnet restore` holt das NuGet-Paket `Godot.NET.Sdk` von `nuget.org` (Offline ohne warmen Cache geht `dotnet restore` daher nicht; Game Sight meldet den Fehler dann ehrlich inkl. `dotnet build`-Log).
   - **Build-Fehler sind Spiel-Befunde, kein Absturz von Game Sight:** Schlägt `dotnet build` mit Compilerfehlern fehl, stehen diese (`CSxxxx` + Datei) unter „Probleme“ im Bericht, und Game Sight versucht trotzdem Screenshots (z. B. wenn eine alte DLL existiert oder Teile laden).
4. **`forward_plus` sieht in `gl_compatibility` etwas anders aus:** Projekte, die mit Forward+ (Vulkan) gebaut wurden, werden standardmäßig mit `gl_compatibility` gerendert — sonst hängen Vulkan-Software-Renderings auf CPU häufig ewig (in unserem Test mit `platformer_3d` und Vulkan lavapipe: **>60 s Stillstand nach Frame 1, 0 Bilder**!). Hinweis steht im Bericht. Erzwingen mit `--rendering-method forward_plus` ist möglich, aber nicht empfohlen.
5. **3D auf CPU braucht Sekunden pro Frame.** `platformer_3d` lief auf Mesa llvmpipe teilweise bei ~0,5 s realer Wandzeit **pro Frame**. Deshalb macht Game Sight frühe Shots (`8,40`), kippt Frameschwellen in der Stichprobe notfalls durch `--per-scene-ms` um und bewahrt schon geschossene Bilder. Schwerste 3D-Spiele können trotzdem `Timeout=True` im Log haben — die fertigen Shots sind dann **trotzdem da**.
6. **Weitere Engines (Unity, Unreal, Pygame) sind nicht eingebaut.** `pygame` ist in dieser Sandbox nicht installiert (geprüft: `ModuleNotFoundError`), Unity/Unreal verlangen schwere Installationen bzw. Lizenzen. Godot 4 + HTML5 decken die Spielprojekte ab, die Coding-Agenten in dieser Umgebung typischerweise bauen.
7. **Bildannahme durch das zufällig zugewiesene Arena-Modell ist nicht in allen Sessions garantiert:** Laut offizieller Arena-Doku routet Agent Mode Sessions auf ein **zufällig gewähltes Modell** (das dir nicht angezeigt wird und bei drohendem Antwort-Fehler sogar automatisch gewechselt werden kann). Deshalb hat Game Sight sowohl kompakte Kontaktblätter als auch strukturierte Text-Infos UND den **ehrlichen Fallback**, falls `read_file` einem Modell keine Pixel in den Kontext liefert.
8. **Plattform:** Das **Rendering** (Godot, HTML5, C#) ist nur auf **Linux** geprüft und unterstützt (Xvfb + Mesa llvmpipe, Chromium/SwiftShader) — für macOS/Windows gilt weiterhin: WSL2 oder Linux-Container. Die **engine-freie Logik** läuft dagegen in der CI zusätzlich auf **macOS** (574/574) und **Windows** (574/574, 28 POSIX-Tests übersprungen), inklusive `--check`, ZIP-Schutz, Berichten, Datei-Handling und dem echten `taskkill /T`-Pfad (Job `platform-windows`). **Nicht** abgedeckt: der Godot-/Web-Start ohne Xvfb.
9. **Flüchtige Dateisysteme verstehen:** In dieser Sandbox ist `/tmp` ein kleines **RAM-Dateisystem (tmpfs, ~1 GB)** und `/tmp` wie `/var/tmp` ist **nicht** Teil des persistenten Snapshots. Game Sight legt Arbeitskopien und Cache in `/var/tmp/game_sight_work` an (schnell, viel Platz, nach dem Lauf aufgeräumt — Cache kann liegen bleiben) und die fertigen Berichte/Bilder in `--out` (Empfehlung: `/home/user/...`, also im persistenten Workspace!). Beim Kopieren ins eigene Projekt auf GitHub niemals alles aus `/var/tmp` in ein Git-Repo kopieren.

## Testsuite selbst ausführen

Im Paket liegt eine vollständige, reproduzierbare Suite (`tests/run_tests.py` + ausschließlich textbasierte Test-Fixtures unter MIT, siehe `tests/fixtures/fixtures_README.txt`), die jedes Original-Fixture per SHA-256 und `.godot`-Freiheit auf Unverändertheit kontrolliert:

```bash
python3 tests/run_tests.py                                   # Offline-Kern ohne GitHub-Netzwerktests:
python3 tests/run_tests.py --skip-external --godot-bin /pfad/zu/godot
# Kompletter Lauf inkl. Netzwerktests und offiziellen Godot-Demos (siehe RESEARCH.md für unsere Messwerte):
python3 tests/run_tests.py --godot-demos-dir /pfad/zu/godot-demo-projekten --web-templates-dir /pfad/zu/export_templates/4.7.2.stable
```
- Gruppe 8 (C#) braucht einmal .NET SDK und eine Mono-Godot-Build (wählt/baut Game Sight selbst, falls nicht per `--no-dotnet-install` verboten).
- Einzelne Gruppen auswählen (schneller, CI-freundlich): `python3 tests/run_tests.py --groups 2,3,7` oder Aliase `core`, `godot`, `web`, `csharp`, `export`.
- **Offizielle Godot-Demos live testen (Gruppe 12)** — ohne das riesige Sammelrepo zu klonen:
  ```bash
  python3 tests/fetch_godot_demo.py --demo 2d/dodge_the_creeps            # ~2 MB, spärlich über die GitHub-API
  python3 tests/fetch_godot_demo.py --demo gui/control_gallery --dry-run  # erst ansehen, dann laden
  python3 tests/run_tests.py --groups 12 --godot-demos-dir /var/tmp/godot_demos
  ```
  Die Demo-Assets landen **nicht** im Repo (Code MIT, Assets teils CC-BY — siehe `THIRD_PARTY_NOTICES.md`).
- Zusätzliche Schnelltests ohne Engine: `python3 -m unittest discover -s tests -p "test_core.py" -v` (574 Tests, lokal gemessen 20–30 s; im CI 25–34 s)
- Läuft die Umgebung nicht (kein Xvfb/Browser/Netz für den Godot-Download), markiert die Suite die betroffenen Gruppen als **`[SKIP]` mit Begründung** statt als Fehler — der Exit-Code bleibt dann `0`. Auf dem CI-Runner laufen sie wirklich.
- Härtetests auf einem echten Linux-Runner (kaputte/grenzwertige Projekte): `python3 tests/test_edge_godot.py -v` (braucht Xvfb) bzw. `python3 tests/test_edge_web.py -v` (braucht Playwright + Chromium).
- Gruppe 10 exportiert ein reines Text-Fixture live zu einem Godot-HTML5-Web-Build und testet den Klick im Canvas. Dafür braucht sie offizielle Web-Export-Templates — am einfachsten holen mit:
  ```bash
  python3 tests/fetch_export_templates.py          # ~1,3 GB einmalig in /var/tmp/gs_templates_cache, nur Web-Teil entpackt
  python3 tests/run_tests.py --groups 10 --web-templates-dir /var/tmp/gs_web_templates
  ```
  Alternativ `--web-templates-dir <ordner>` oder `GODOT_EXPORT_TEMPLATES_DIR` auf bereits vorhandene Templates zeigen lassen. Ohne Templates wird der Block sauber als `[SKIP]` **mit Hinweis** markiert statt falsche Grün-Meldungen auszugeben.

## Automatisierte Tests in GitHub Actions (CI)

`.github/workflows/ci.yml` prüft jede Änderung auf einem echten Ubuntu-Runner (dort sind Xvfb, Mesa llvmpipe, Godot, Chromium und .NET verfügbar):

| Job | Inhalt |
|---|---|
| `lint-and-core` | `compileall`, `ruff check .` (Konfiguration aus `pyproject.toml`), 574 `unittest`-Kern-Tests (Coverage-Bericht mit Schwelle 55 %), Suite-Gruppen 1 + 1b (ohne Engine), **Disk-voll-Test** (tmpfs) |
| `godot-e2e` | Suite-Gruppen 2,3,4,6,7,9 + **12 (fünf offizielle Demos, spärlich geladen)** + `tests/test_edge_godot.py` (kaputte/grenzwertige Projekte) |
| `godot-compat` | **älteste unterstützte Godot-Version (4.3-stable)** auf einer offiziellen Demo, **drei parallele Läufe mit gemeinsamem Cache** (`tests/check_parallel_runs.py`) + Tag-Tabelle gegen die echten Release-Tags (`tests/check_godot_tags.py`) |
| `web-e2e` | Suite-Gruppen 5 + 11 + **10 (echter Godot-HTML5-Export im Browser)** + `tests/test_edge_web.py` (JS-Fehler, 404, Canvas ohne DOM-Button) |
| `csharp-e2e` | Suite-Gruppe 8 (Mono-Godot + `dotnet build` auf der Kopie) |
| `platform-windows` | **Windows** bei jedem Push (574 Kern-Tests ohne Engine, **Sonderdatei-/Shell-Tests sind POSIX-gebunden** — inkl. echtem `taskkill /T`-Timeout-Pfad). |
| `platform-macos` / `platform-macos-arm` | **macOS auf Abruf** (`workflow_dispatch`), beide über die gemeinsame Composite Action `.github/actions/core-suite`: `macos-13` und `macos-15-intel` (zwei unabhängige Warteschlangen — ein grüner Lauf genügt als Nachweis). **Zusätzlich jede Woche automatisch** über `macos-weekly.yml` (montags 05:17 UTC, dort **nur** `macos-15-intel` — ein hängender Queue-Job würde den Gesamtstatus blockieren): der macOS-Runner-Pool ist knapp, Pushes hingen dort länger als 15 Minuten in der Warteschlange und wurden von GitHub abgebrochen. Engine-Rendering bleibt Linux vorbehalten. |

Die Ergebnisse werden über `tests/ci_annotate.py` als **Check-Run-Annotation** veröffentlicht. Das ist Absicht: CI-Rohlogs und Artifacts liegen bei GitHub auf Azure-Blob-Storage, das eine Agenten-Sandbox mit Netzwerk-Allowlist (nur `github.com`/`api.github.com`) nicht erreicht. Annotationen sind dagegen per API lesbar:

```bash
gh api /repos/OWNER/REPO/check-runs/<job-id>/annotations --jq '.[].message'
```

### Exit-Codes von `see_game.py`

| Code | Bedeutung |
|---|---|
| `0` | Lauf erfolgreich, mindestens ein echter Screenshot erzeugt |
| `1` | `--dry-run`: Projekt erkannt, aber Start nicht möglich (z. B. fehlendes Xvfb/Browser) |
| `2` | Abbruch mit Notfall-Bericht (`BERICHT_FUER_AGENTEN.md` wird trotzdem geschrieben) |
| `3` | Lauf beendet sich regulär, aber **0 Screenshots** — z. B. kein Browser installiert oder Spiel liefert keine Frames. Gilt bewusst als Fehler, damit Agenten/CI nicht fälschlich „alles ok“ annehmen |
| `4` | **Es läuft bereits ein Lauf für diesen Ausgabeordner** (Sperre `.game_sight.lock`); mit `--allow-parallel` übergehbar |
| `130` / `129` / `143` | Abbruch durch Strg-C / SIGHUP / SIGTERM — Bericht und Aufräumen laufen trotzdem |

## Maschinenlesbare Ausgaben — der JSON-Vertrag für Agenten

Alle JSON-Ausgaben sind stabil gehalten; ein Agent darf sich darauf verlassen. Die Genauigkeit steht in `report.json`
(dort landen zusätzlich alle Rohdaten unter `details`), die Kurzfassung kommt mit `--json-summary` auf stdout.

| Datei / Aufruf | Wichtige Felder |
|---|---|
| `report.json` (im `--out`-Ordner) | `version`, `engine` (`godot`/`web`), `screenshots_count`, `contact_sheets` (Pfade), `problems` (`category`/`message`/`location`), `problem_counts_by_cat`, `warnings`, `records` (Kachel-Nr. → Bild, Szene, Frame, UI-Texte), `not_rendered_records`, `scene_table`, `source_info`, `source_hint_orig_path`, `resolution`, `render_method`, `elapsed_s`, `details` (Rohdaten: Logs, Godot-Version, Backend) |
| `--json-summary` | dieselbe Kurzfassung wie oben, direkt auf stdout — **stdout ist dann reines JSON**, alle Menschen-Logs und Hinweise gehen nach stderr (v1.4.28) |
| `--dry-run --json-summary` | `mode: "dry-run"`, `engine`, `problems` / `problems_count` (Startbarkeit), `hints`, `source_info` (inkl. `copy_skipped` — es wurde nichts kopiert) |
| `--check --json-check` | `version`, `all_ok`, `components[]` mit `name`/`ok`/`info` (Plattform, Python, Godot, dotnet, Chromium, Pillow, Playwright, git, Festplatte, Schreibtest, Arbeitsordner, Godot-Cache, Godot-Download-Ziel)
**stdout = reines JSON**: die Komponenten-Tabelle geht nach stderr, `json.loads(stdout)` funktioniert direkt (v1.4.28) |

Ein Beispiel für die typische Agenten-Kette:

```bash
python3 see_game.py --check --json-check | python3 -m json.tool >/dev/null && echo "Umgebung ok"
python3 see_game.py --project . --dry-run --json-summary   # startbar? (ohne Screenshots, ohne Kopie)
python3 see_game.py --project . --json-summary --guide     # voller Lauf, Maschinen-Kurzfassung
```

## Projektstruktur dieses Pakets

```text
see_game.py                  die Anwendung (eine Datei, nur Standardbibliothek nötig)
tests/                       Testsuite + textbasierte Fixtures (MIT)
repo_templates/              Vorlagen für den Einbau in dein Spiel-Repo (AGENTS.md, Prompts, .gitignore)
examples/                    Beispiel-Kontaktblätter + fertige Offline-Galerie
.github/workflows/ci.yml     CI: Lint, Kern-Tests, Godot-/Web-/C#-E2E auf echtem Runner
README_REPO_EINBAU.md        Schritt-für-Schritt-Anleitung "Weg 2" (Einbau ins Spiel-Repo)
TESTBERICHT_QA.md            QA-Bericht (Befunde, Fixes, Grenzen, Reproduktion)
CHANGELOG.md                 Versionshistorie
RESEARCH.md                  Messwerte/Machbarkeitsbelege der Recherchephase
```

Game-Sight-spezifische Pfade im Spiel-Repo (Beispiel-Fixture dieses Repos): `project.godot`, `main.tscn`, `level_*.tscn`,
`index.html`, `Main.cs` — sie zeigen, wie ein halbfertiges Spiel aussieht, und dienen der Auto-Erkennung.

## Lizenz & Drittkomponenten

Eigener Code und alle Test-Fixtures: **MIT** (`LICENSE`). Alle genutzten oder geprüften freien Komponenten (Pillow `MIT-CMU`, Playwright `Apache-2.0`, Godot `MIT` & Godot-.NET-Mono-Builds `MIT`, `Godot.NET.Sdk` `MIT`, Microsoft .NET SDK / `dotnet-install.sh` `MIT`, Mesa `MIT`, Chromium BSD, Liberation-Schrift `SIL-OFL-1.1` usw.) und die Lizenzen der nur zum Live-Test genutzten Fremdspiele sind vollständig in `THIRD_PARTY_NOTICES.md` und `RESEARCH.md` dokumentiert.
