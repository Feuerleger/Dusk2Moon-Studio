# \# Dusk2Moon Studio \& Blender RoomSuite

# 

# Eine integrierte Modding-Umgebung und Blender-Pipeline für \*\*The Legend of Zelda: Twilight Princess\*\* (GameCube), optimiert für das Testen mit \*\*Dusklight\*\*.

# 

# \## ✨ Funktionen

# 

# \### 1. Dusk2Moon Studio (`studio/Dusk2Moon\_Studio.py`)

# \* \*\*3-Spalten-Projekt-Explorer:\*\* Schneller Wechsel zwischen den Verzeichnissen \*\*Original\*\*, \*\*Import\*\* und \*\*Mod\*\* in einer Windows-Explorer-ähnlichen Baumansicht.

# \* \*\*Direkt-Launcher:\*\* Startet \*\*Blender\*\*, \*\*Dusklight\*\* oder verknüpfte \*\*Sound-Tools\*\* direkt aus der Oberfläche.

# \* \*\*Log-Debugger:\*\* Liest das aktuellste Dusklight-Log per Klick unter \*Debugging\* aus und zeigt Absturz- oder Lade-Meldungen direkt im Workspace an.

# \* \*\*Konfigurierbare Pfade:\*\* Alle Tool- und Projektpfade lassen sich über \*Einstellungen\* anpassen.

# 

# \### 2. Blender RoomSuite (`blender\_addon/Dusk2Moon\_RoomSuite.py`)

# \* \*\*Raum- \& Archiv-Import:\*\* Entpackt `.arc`-Raumarchive und lädt 3D-Geometrie (`model.bmd`), Kollisionen (`room.kcl`) sowie Szenen-Daten (`room.dzr`) nach Blender.

# \* \*\*Szenenwechsel-Editor (`SCLS`):\*\* Bearbeitet Tür- und Raumübergänge (Ziel-Stage, Ziel-Raum, Spawn-ID, Fade-Typ) direkt im Blender-UI.

# \* \*\*Actor- \& Spawnpunkt-Verwaltung:\*\* Ermöglicht das Bearbeiten und Platzieren von `ACTR`- und `OBJA`-Objekten unter Beibehaltung der originalen `PLYR`-Spawnpunkte.

# \* \*\*GameCube-RARC-Export:\*\* Erstellt über `gclib` und `wszst` originalgetreue, Yaz0-komprimierte `.arc`-Archive für das Mod-Overlay.

# 

# \---

# 

# \## 🛠️ Voraussetzungen \& Tools

# 

# \* \*\*Python 3.11+\*\* (inkl. `tkinter`)

# \* \*\*Blender 5.3\*\*

# \* \*\*\[gclib](https://github.com)\*\* (in Blenders Python-Umgebung installiert für GameCube-RARC-Archive)

# \* \*\*Wiimm's SZS Tools (`wszst.exe`)\*\* für Yaz0-Komprimierung / -Dekomprimierung

# \* \*\*SuperBMD\*\* \& \*\*KCL-Tools\*\* für Modell- und Kollisions-Konvertierung

# \* \*\*Dusklight\*\* zum Ausführen und Debuggen der Mods

# 

# \---

# 

# \## 🚀 Installation \& Schnellstart

# 

# 1\. \*\*Repository klonen:\*\*

# &#x20;  ```bash

# &#x20;  git clone https://github.com

# &#x20;  cd Dusk2Moon-Studio

# &#x20;  ```

# 

# 2\. \*\*`gclib` in Blenders Python installieren:\*\*

# &#x20;  ```cmd

# &#x20;  "PFAD\\ZU\\BLENDER\\python\\bin\\python.exe" -m pip install "gclib @ git+https://github.com.git"

# &#x20;  ```

# 

# 3\. \*\*Studio starten:\*\*

# &#x20;  ```cmd

# &#x20;  python studio/Dusk2Moon\_Studio.py

# &#x20;  ```

# &#x20;  Passe anschließend unter \*\*Einstellungen\*\* deine lokalen Pfade für \*Original\*, \*Import\*, \*Mod\*, \*Blender\* und \*Dusklight\* an.

# 

# \---

# 

# \## 📁 Projektstruktur

# 

# ```text

# Dusk2Moon-Studio/

# ├── studio/

# │   └── Dusk2Moon\_Studio.py        # Desktop-Launcher, Explorer \& Log-Viewer

# ├── blender\_addon/

# │   └── Dusk2Moon\_RoomSuite.py     # Blender-Suite für BMD, KCL, DZR, SCLS \& RARC-Export

# ├── .gitignore

# └── README.md

# ```

# 

# \---

# 

# \## ⚠️ Rechtlicher Hinweis

# Dieses Repository enthält ausschließlich selbst entwickelten Werkzeug- und Skript-Code. Es werden keinerlei urheberrechtlich geschützte Spieldateien, Assets oder ISOs bereitgestellt.



