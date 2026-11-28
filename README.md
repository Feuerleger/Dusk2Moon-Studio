# 🌙 Dusk2Moon Studio & Blender RoomSuite

![Status](https://shields.io)
![Development](https://shields.io)

> [!WARNING]
> **🇩🇪 Hinweis zum Entwicklungsstand (Work in Progress):**
> Dieses Projekt befindet sich noch aktiv in der Entwicklung und ist unvollständig. Einzelne Funktionen, Pfade oder Datenformate können sich noch ändern oder Fehler enthalten. Bitte erstelle vor dem Bearbeiten immer Backups deiner Mod- und Spieldateien.
>
> **🇬🇧 Work in Progress Notice:**
> This project is still under active development and is incomplete. Features, workflows, or file formats may change or contain bugs. Always back up your mod and game files before editing.

> [!NOTE]
> **🇩🇪 Transparenz-Hinweis (KI-Unterstützung):**
> Teile des Codes, der Architektur und der Dokumentation dieses Projekts wurden mit Unterstützung von Künstlicher Intelligenz (KI) entwickelt und anschließend manuell getestet und angepasst.
>
> **🇬🇧 AI Assistance Disclosure:**
> Parts of the code, architecture, and documentation in this repository were developed with the assistance of Artificial Intelligence (AI) and subsequently tested and refined manually.
[🇩🇪 Deutsch](#-deutsch) | [🇬🇧 English](#-english)

---

## 🇩🇪 Deutsch

**Dusk2Moon Studio** ist eine komplette Modding Umgebung für **Dusklight** , bestehend aus einer Python-Desktop-App und einem **Blender-Addon (`Dusk2Moon_RoomSuite.py`)** für den direkten Raum-, Kollisions- und Actor-Workflow.

### ✨ Funktionen

* **Dusk2Moon Studio (`studio/Dusk2Moon_Studio.py`)**
  * **3-Tab Datei-Explorer:** Schneller Wechsel zwischen **Original** (entpackte Spieldateien), **Import** (eigene 3D-Assets) und **Mod** (aktives Mod-Projekt) – inklusive Live-Suche nach Dateien & Ordnern.
  * **Stage- & Raum-Datenbank:** Erkennt beim Anklicken automatisch Stage-Codes (`R_SP01`, `F_SP103`, `D_MN05`, …) und Raum-Dateien (`R04_00.arc`, `stg_00.arc`) über mehrsprachige JSON-Datenbanken (`studio/locales/<lang>/tp_database.json`).
  * **Integrierter JSON / TXT Editor:** Bearbeite `mod.json`, C++-Quellcode oder Sprachdateien direkt im Studio mit Syntax-Prüfung, Formatierung und `Strg+S`.
  * **1-Klick Build & Launch:** Packt deinen Mod automatisch als `.dusk`-Archiv in den Dusklight-Mod-Ordner und startet das Spiel direkt.
  * **Mehrsprachige Oberfläche:** Live-Sprachwechsel zwischen Deutsch (`de`) und Englisch (`en`) über `studio/locales/<lang>/ui.json`.

* **Blender Addon (`blender_addon/Dusk2Moon_RoomSuite.py`)**
  * **Raum-Import:** Lädt gepackte `.arc`-Archive (Yaz0/RARC) sowie ungepackte Raum-Ordner (`bmdr/`, `dzr/`, `kcl/`) direkt aus dem Studio oder manuell in Blender.
  * **Visuelles Editing:** Bearbeite 3D-Geometrie (`Visual_Mesh`), Kollisionsflächen (`Collision_Mesh`), DZR-Actors und SCLS-Raumübergänge im 1:1-Originalmaßstab.
  * **Direkter Mod-Overlay-Export:** Exportiert bearbeitete Räume wahlweise als gepackte `YAZ0.RARC`-`.arc` oder ungepackt direkt in `<Mod>/overlay/res/Stage/<Stage>/`.

### 📁 Projektstruktur

```text
Dusk2Moon-Studio/
├── Start_Studio.bat                  # Startskript für Windows
├── studio/
│   ├── Dusk2Moon_Studio.py           # Hauptanwendung (Tkinter GUI)
│   └── locales/
│       ├── de/
│       │   ├── ui.json               # Deutsche UI-Texte
│       │   └── tp_database.json      # Deutsche Stage- & Raum-Datenbank
│       └── en/
│           ├── ui.json               # Englische UI-Texte
│           └── tp_database.json      # Englische Stage- & Raum-Datenbank
└── blender_addon/
    └── Dusk2Moon_RoomSuite.py        # Blender RoomSuite Addon
```

### ⚙️ Voraussetzungen & Einrichtung

1. **Python 3.10+** (inklusive `tkinter`).
2. **Blender 4.2+ / 5.x** mit installiertem **`gclib`** (kann direkt im Studio unter *Addon-Setup* installiert werden).
3. **Externe Modding-Tools:**
   * **Wiimms SZS Tools (`wszst.exe`)** – zum Entpacken und Yaz0-Komprimieren von `.arc`-Dateien.
   * **SuperBMD (`SuperBMD.exe`)** – zum Konvertieren von `model.bmd` ↔ FBX/DAE.
4. **Start:** Doppelklick auf `Start_Studio.bat` und beim ersten Start unter **Einstellungen** deine lokalen Pfade festlegen.

---

## 🇬🇧 English

**Dusk2Moon Studio** is an all-in-one modding suite for **Dusklight** (*The Legend of Zelda: Twilight Princess* PC port), combining a Python desktop workspace with a **Blender Addon (`Dusk2Moon_RoomSuite.py`)** for seamless room, collision, and actor editing.

### ✨ Features

* **Dusk2Moon Studio (`studio/Dusk2Moon_Studio.py`)**
  * **3-Tab File Explorer:** Switch between **Original** (extracted game files), **Import** (custom 3D models), and **Mod** (active mod workspace) with real-time file and folder search.
  * **Stage & Room Database:** Automatically identifies stage codes (`R_SP01`, `F_SP103`, `D_MN05`, …) and room archives (`R04_00.arc`, `stg_00.arc`) via localized JSON databases (`studio/locales/<lang>/tp_database.json`).
  * **Built-in JSON / TXT Editor:** Edit `mod.json`, source files, or locale files right inside the workspace with JSON validation, formatting, and `Ctrl+S`.
  * **One-Click Pack & Play:** Automatically packages your mod into a `.dusk` archive inside Dusklight's mod directory and launches the game.
  * **Multilingual UI:** Live language switching between English (`en`) and German (`de`) powered by `studio/locales/<lang>/ui.json`.

* **Blender Addon (`blender_addon/Dusk2Moon_RoomSuite.py`)**
  * **Room Importer:** Loads compressed `.arc` archives (Yaz0/RARC) as well as unpacked room folders (`bmdr/`, `dzr/`, `kcl/`) directly from the Studio or inside Blender.
  * **Scene Editing:** Modify visual geometry (`Visual_Mesh`), collision meshes (`Collision_Mesh`), DZR actors, and SCLS exits at exact 1:1 game scale.
  * **Direct Mod-Overlay Export:** Exports modified rooms either as Yaz0-compressed `.arc` files or unpacked folders straight into `<Mod>/overlay/res/Stage/<Stage>/`.

### ⚙️ Prerequisites & Quickstart

1. **Python 3.10+** (with `tkinter`).
2. **Blender 4.2+ / 5.x** with **`gclib`** installed (one-click installer included in the Studio's *Addon Setup* dialog).
3. **External Tools:**
   * **Wiimms SZS Tools (`wszst.exe`)** – for extracting and Yaz0-compressing `.arc` archives.
   * **SuperBMD (`SuperBMD.exe`)** – for converting `model.bmd` ↔ FBX/DAE.
4. **Launch:** Run `Start_Studio.bat` and configure your local paths in **Settings** on first launch.


---

## 🗺️ Roadmap & Projektstatus / Project Status

### 🇩🇪 Deutsch

#### ✅ Bereits umgesetzt
* [x] **3-Tab Datei-Explorer** (`Original`, `Import`, `Mod`) mit Live-Suche nach Dateien & Ordnern
* [x] **Rechtsklick-Kontextmenü** (*Im Explorer öffnen*, *In Mod-Overlay kopieren*, *Löschen*)
* [x] **Umschaltbarer Arbeitsbereich** mit Konsole/Debugging und integriertem JSON/TXT-Editor
* [x] **Mehrsprachige Oberfläche & Datenbank** (`de` / `en`) mit Live-Sprachwechsel (`ui.json` & `tp_database.json`)
* [x] **1-Klick Build & Launch** (`.dusk`-Paketierung und direkter Start in Dusklight)
* [x] **Blender RoomSuite Addon** für Import (`.arc` & ungepackt), DZR/SCLS/KCL-Editing und direkten Mod-Overlay-Export

#### 🚧 Geplant / In Arbeit
* [ ] **Erweiterung der Stage- & Raum-Datenbank** (`tp_database.json`) um alle Dungeons, Sub-Räume und `res/Object/`-Modelle
* [ ] **Visueller DZR-Pfad- & Kamera-Editor** im Blender-Addon
* [ ] **Batch-Export** für mehrere Räume gleichzeitig
* [ ] **Weitere Sprachen** (z. B. Französisch, Spanisch, Japanisch)
* [ ] **Feinschliff der Fehlerbehandlung** & automatische Backup-Funktion vor dem Überschreiben

---

### 🇬🇧 English

#### ✅ Implemented
* [x] **3-Tab File Explorer** (`Original`, `Import`, `Mod`) with real-time file and folder search
* [x] **Right-Click Context Menu** (*Open in Explorer*, *Copy to Mod Overlay*, *Delete*)
* [x] **Switchable Workspace** with Console/Debugging and built-in JSON/TXT Editor
* [x] **Multilingual UI & Database** (`en` / `de`) with live language switching (`ui.json` & `tp_database.json`)
* [x] **One-Click Build & Launch** (`.dusk` packaging and direct launch in Dusklight)
* [x] **Blender RoomSuite Addon** for room import (`.arc` & unpacked), DZR/SCLS/KCL editing, and direct Mod-Overlay export

#### 🚧 Planned / Work in Progress
* [ ] **Expand Stage & Room Database** (`tp_database.json`) with all dungeons, sub-rooms, and `res/Object/` assets
* [ ] **Visual DZR Path & Camera Editor** inside the Blender addon
* [ ] **Batch Export** for multiple rooms at once
* [ ] **Additional Locales** (e.g., French, Spanish, Japanese)
* [ ] **Improved Error Handling** & automatic backups before overwriting files

## 🐛 Bug Reports & Contributions

* **🇩🇪 Deutsch:** Aktuell nehme ich noch keine fremden Code-Änderungen (Pull Requests) entgegen, da sich das Projekt noch im Aufbau befindet. **Fehlermeldungen und Feedback über den Reiter [Issues](../../issues) sind aber jederzeit willkommen!**
* **🇬🇧 English:** I am currently not accepting external code contributions (Pull Requests) while the project is still under active development. **However, bug reports and feedback via the [Issues](../../issues) tab are always welcome!**

