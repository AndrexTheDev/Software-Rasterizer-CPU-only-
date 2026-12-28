# Third-Party Notices & Lizenzen (Game Sight)

Alle Kernlogik von **Game Sight** (`see_game.py`, `tests/run_tests.py`, die GDScript-Autoload-Skripte, `tests/fixtures/*`)
ist **eigener Code unter der MIT-Lizenz** (siehe `LICENSE`, für die Test-Fixtures zusätzlich `tests/fixtures/LICENSE.txt`).
Es wird kein Quellcode dieser Fremdkomponenten in Game Sight eingebettet.

Game Sight benutzt die folgenden freien Komponenten **zur Laufzeit aus der Umgebung** (bzw. lädt sie offiziell nach) —
geprüfte Lizenzangaben (Prüfdatum: **21.12.2026**):

| Komponente | Woher / Rolle in Game Sight | Lizenz (geprüft) | Prüfquelle |
|---|---|---|---|
| **Python 3.13 (Standardbibliothek)** | Orchestration, Dateikopien, HTTP-Server, ZIP/Zip-Slip-Schutz, Prozessgruppen-Timeouts | Python Software Foundation License (PSF-2.0) | Python-Lizenz (PSF), `https://docs.python.org/3/license.html` |
| **Pillow 13.0.0** (optional) | Jpg-Kontaktblätter mit Beschriftung, Bildhelligkeit/Einfarbigkeit, Galerie-Thumbnails | `MIT-CMU` (`License-Expression` aus Paket-Metadaten gelesen) | `importlib.metadata.metadata("pillow")["License-Expression"]` |
| **Godot Engine 4.x** (offizielle Editor-Binary von GitHub Releases) | Import (`--headless --import`), Echtzeit-Rendering unter Xvfb, im Fallback `Image`-Klasse für Kontaktblätter | MIT: Copyright (c) 2014-present Godot Engine contributors; Copyright (c) 2007-2014 Juan Linietsky, Ariel Manzur | `https://raw.githubusercontent.com/godotengine/godot/4.7.2-stable/LICENSE.txt` |
| **Godot Engine 4.x .NET-Build („Mono“)** (`Godot_v<tag>_mono_linux_x86_64.zip`, inkl. `GodotSharp/`) | Wird NUR bei C#-Projekten geladen/gecached (erkennbar an `C#`-Feature, `*.csproj` oder `*.cs`-Skripten): startet die kompilierte C#-Assembly unter Xvfb | MIT (gleiches Godot-Engine-Copyright) | `https://github.com/godotengine/godot/releases` und `https://raw.githubusercontent.com/godotengine/godot/4.7.2-stable/LICENSE.txt` |
| **Godot.NET.Sdk** (NuGet-Paket, beim `dotnet build` heruntergeladen; liegt nicht im Paket!) | MSBuild-SDK, das die C#-Projektdateien mit der Godot-Runtime baut und `.godot/mono/temp/bin/Debug/` setzt | **MIT** (`<license type="expression">MIT</license>` im offiziellen NuGet-Metadaten-XML gelesen) | `https://api.nuget.org/v3-flatcontainer/godot.net.sdk/4.7.2/godot.net.sdk.nuspec` |
| **Microsoft .NET SDK (`dotnet`) & offizielles Installskript `dotnet-install.sh`** | Nur für C#-Projekte benötigt: baut auf der Kopie die DLL (MSBuild + Roslyn-Compiler). Falls kein `dotnet` im `PATH` ist, kann Game Sight es **ohne Root** über Microsofts eigenes `dotnet-install.sh` nach `work-dir/dotnet_sdk` installieren (per `--no-dotnet-install` abstellbar). Nicht Teil unseres Pakets! | **MIT** (`The MIT License (MIT) Copyright (c) .NET Foundation and Contributors`; Kopfzeile von `dotnet-install.sh`: `Licensed under the MIT license`) | `https://raw.githubusercontent.com/dotnet/runtime/main/LICENSE.TXT` und `https://dot.net/v1/dotnet-install.sh` |
| **Mesa 3D (`llvmpipe`, OpenGL-Software-Rasterizer)** | Rendert `opengl3` / `gl_compatibility` ohne echte GPU | MIT (MesaLib) | Paket `libgl1-mesa-dri` / `mesa-libgallium` (Ubuntu/Debian, Mesa 25.0.7 im Test) |
| **Xvfb / `xvfb-run` (X.Org Server)** | Virtuelles X11-Display ohne Monitor | MIT/X11 (X.Org Standardcopyright, Variante der MIT-Lizenz) | `/usr/share/doc/xvfb/copyright` |
| **Playwright Python 1.63.0** (vorinstalliert bzw. Nutzerinstallation) | Web-Screenshots, Mausklick/Tasten, Abgreifen von `pageerror`, `console.error`, HTTP-Statuscodes | `Apache-2.0` (`License-Expression` aus Paket-Metadaten gelesen) | `importlib.metadata.metadata("playwright")["License-Expression"]` |
| **Chromium** (in Arena-Sandbox unter `/opt/playwright/browsers/` vorinstalliert; wird von Playwright oder per CLI-Fallback gestartet) | Browser-Rendering für HTML5 / WebGL (mit ANGLE + SwiftShader) | Chromium-BSD-Lizenz (BSD-Stil, plus Lizenzen der gebündelten Chromium-Drittkomponenten) | `https://chromium.googlesource.com/chromium/src/+/main/LICENSE` |
| **Liberation Sans** (`fonts-liberation`, falls im System installiert) | Nur zur Laufzeit von Pillow per Pfad `/usr/share/fonts/...` geladen, damit Umlaute im Bild ohne □ dargestellt werden. Die `.ttf`-Datei liegt NICHT in unserem Paket. | `SIL-OFL-1.1` (der Copyright-Text von Liberation schreibt ausdrücklich aus, dass erzeugte Dokumente/Bilder nicht unter OFL fallen müssen) | `/usr/share/doc/fonts-liberation/copyright` |

## Freie Projekte, die NUR als externe Testobjekte live getestet wurden (NICHT im Paket enthalten!)

Diese Spiele werden von Game Sight **nicht ausgeliefert**. Wir haben sie nur im Rahmen der Systemtests heruntergeladen/geklont und damit die Bildgenauigkeit bewiesen:

| Spiel / Projekt | Quelle & Version | Lizenz & Copyright (aus Originaldateien gelesen) |
|---|---|---|
| **Dodge the Creeps** (2D Godot-Demo) | `godotengine/godot-demo-projects`, Tag `4.7-6ad6167` (Commit `6ad6167e0577fe3622c18546138f456b107ce93c`), Unterordner `dodge_the_creeps` (im offiziellen Release-ZIP liegt sie unter `2d/dodge_the_creeps`) | MIT, `Copyright (c) 2017 KidsCanCode` (aus der Datei `LICENSE` dieses Ordners gelesen) |
| **Squash the Creeps (3D)**, **Platformer 3D**, **Control Gallery** | Gleiche Quelle (Tag `4.7-6ad6167`); diese Ordner hatten keine eigene `LICENSE`-Datei -> es gilt die Root-`LICENSE.md` des Repos | MIT: `Copyright (c) 2014-present Godot Engine contributors`, `Copyright (c) 2007-2014 Juan Linietsky, Ariel Manzur` (`LICENSE.md` im Root von `godot-demo-projects`, geprüft via raw.githubusercontent.com) |
| **Automatischer Demo-Download (seit v1.4.2)** | `tests/fetch_godot_demo.py` lädt einzelne Demo-Ordner zur Testzeit über die GitHub-API (`api.github.com`, Blob-API) | Die Dateien werden **nicht** mit diesem Paket ausgeliefert; es gelten die Lizenzen der jeweiligen Demo-Datei (Code MIT, Assets teils CC-BY) — siehe `LICENSE`/`README.md` im geladenen Demo-Ordner. |
| **Godot Export-Templates (seit v1.4.3)** | `tests/fetch_export_templates.py` lädt `Godot_v<tag>_export_templates.tpz` aus den offiziellen Godot-Releases und entpackt daraus nur die Web-Templates | MIT (Godot Engine, `Copyright (c) 2014-present Godot Engine contributors`) — die Dateien werden **nicht** mit diesem Paket ausgeliefert, sondern nur zur Testzeit in `/var/tmp` zwischengespeichert. |
| **2048** (HTML5-Spiel) | `gabrielecirulli/2048` (Branch `master`, Commit `478b6ec346e3787f589e4af751378d06ded4cbbc` per `git ls-remote` bestätigt; getestet als ZIP und via `git clone` / `--repo`) | MIT, `Copyright (c) 2014 Gabriele Cirulli` (aus `LICENSE.txt` im Original-ZIP gelesen) |

## Weitere in der Recherche geprüfte Komponenten (für Vergleich & Entscheidungen, Details in RESEARCH.md)

- **gdUnit4** — MIT, `Copyright (c) 2023-2026 Mike Schulze` (`https://raw.githubusercontent.com/MikeSchulze/gdUnit4/master/LICENSE`). Bewertet, aber nicht integriert (eigenes schlankes Python-Test-Skript benötigt kein Godot-Addon und testet genau unsere kompletten Pipeline-Wege).
- **Tesseract OCR** — Apache-2.0 (in Teil 2 rootless installiert und getestet, Version 5.5.0). Hier bewusst nicht nötig, weil UI-Texte direkt und fehlerfrei aus den Godot-Nodes bzw. dem DOM kommen statt aus Pixel-OCR.
- **`mss`** — MIT (schnelle X11-Desktop-Screenshots). In RESEARCH.md als Alternative für künftige Nicht-Godot-Fensterspiele diskutiert; für Godot ist der direkte Viewport-Zugriff sauberer.
- **SmolVLM2-256M-Video-Instruct** — `apache-2.0` (Modellkarten-Frontmatter auf `huggingface.co/HuggingFaceTB/SmolVLM2-256M-Video-Instruct` geprüft). In Teil 2 lokal auf CPU getestet: zu langsam (~30 s/Bild) und halluzinierte Farben -> für Sichtprüfungen NICHT verwendet; der Nutzer-Agent selbst soll die echten Bilder mit seinem Bild-Lese-Werkzeug sehen.
