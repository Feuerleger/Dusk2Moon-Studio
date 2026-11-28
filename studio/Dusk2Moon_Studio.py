import json
import os
import shutil
import subprocess
import threading
import urllib.request
import zipfile
import webbrowser
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

def get_available_languages():
    studio_dir = os.path.dirname(os.path.abspath(__file__))
    locales_dir = os.path.join(studio_dir, "locales")
    if not os.path.exists(locales_dir):
        return ["de"]
    langs = sorted(
        d for d in os.listdir(locales_dir)
        if os.path.isdir(os.path.join(locales_dir, d))
    )
    return langs or ["de"]


def load_tp_database(lang="de"):
    studio_dir = os.path.dirname(os.path.abspath(__file__))
    locales_dir = os.path.join(studio_dir, "locales")

    cand = os.path.join(locales_dir, lang, "tp_database.json")
    if not os.path.exists(cand):
        cand = os.path.join(locales_dir, "de", "tp_database.json")

    if os.path.exists(cand):
        try:
            with open(cand, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            print(f"[WARN] Konnte Sprachdatenbank nicht laden ({cand}): {exc}")
    return {"stages": {}, "rooms": {}, "objects": {}, "labels": {}}


def describe_tp_stage_or_room(filepath, db):
    norm = os.path.normpath(filepath)
    parts = [p.upper() for p in norm.split(os.sep)]
    base_name, _ = os.path.splitext(os.path.basename(norm))
    base_name = base_name.upper()

    stages = db.get("stages", {})
    rooms = db.get("rooms", {})
    objects = db.get("objects", {})
    labels = db.get("labels", {})

    # 1. Prüfen, ob es ein bekanntes Object aus res/Object/ ist
    if "OBJECT" in parts and base_name in objects:
        return f"Object {base_name}: {objects[base_name]}"

    # 2. Passende Stage im Pfad suchen
    stage_code = ""
    for p in parts:
        if p in stages:
            stage_code = p
            break

    if not stage_code:
        return ""

    stage_desc = stages[stage_code]
    st_lbl = labels.get("stage_prefix", "Stage")
    rm_lbl = labels.get("room_prefix", "Raum")

    if base_name == stage_code:
        return f"{st_lbl} {stage_code}: {stage_desc}"

    if base_name == "STG_00":
        stg_txt = labels.get("stg_00_desc", "Globale Stage-Hauptdatei")
        return f"{st_lbl} {stage_code} ({stage_desc}) ➔ {stg_txt}"

    if base_name.startswith("R") and "_" in base_name:
        room_desc = rooms.get(f"{stage_code}/{base_name}")
        if room_desc:
            return f"{stage_code} ({stage_desc}) ➔ {rm_lbl} {base_name}: {room_desc}"
        return f"{stage_code} ({stage_desc}) ➔ {rm_lbl} {base_name}"

    return f"{st_lbl} {stage_code}: {stage_desc}"

def load_ui_strings(lang="de"):
    studio_dir = os.path.dirname(os.path.abspath(__file__))
    locales_dir = os.path.join(studio_dir, "locales")
    defaults = {}
    de_file = os.path.join(locales_dir, "de", "ui.json")
    if os.path.exists(de_file):
        try:
            with open(de_file, "r", encoding="utf-8") as f:
                defaults.update(json.load(f))
        except Exception:
            pass

    lang_file = os.path.join(locales_dir, lang, "ui.json")
    if lang != "de" and os.path.exists(lang_file):
        try:
            with open(lang_file, "r", encoding="utf-8") as f:
                defaults.update(json.load(f))
        except Exception as exc:
            print(f"[WARN] Konnte ui.json nicht laden ({lang_file}): {exc}")
    return defaults

class Dusk2MoonStudio(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Dusk2Moon Modding Studio")
        self.geometry("1280x760")
        self.configure(bg="#F2F2F2")
        self.config_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
        self.paths = {
            "Original": "",
            "Import": "",
            "Mod": "",
            "Blender": "",
            "Dusklight": "",
            "SoundTool": "",
            "ModTarget": "local",
            "Language": "de",
        }

        self.active_tab = tk.StringVar(value="Original")
        has_config = self.load_config()
        self.tp_db = load_tp_database(self.paths.get("Language", "de"))
        self.ui_strings = load_ui_strings(self.paths.get("Language", "de"))
        self._apply_modern_theme()
        self._build_topbar()
        self._build_main_area()


        if not has_config:
            self.after(150, lambda: self.on_settings(first_setup=True))
        else:
            self.switch_tree_tab("Original")
        self._apply_ui_language()    
    def t(self, key, fallback=""):
        return self.ui_strings.get(key, fallback or key)
    def log(self, key, fallback="", **kwargs):
        msg = self.t(key, fallback)
        if kwargs:
            try:
                msg = msg.format(**kwargs)
            except Exception:
                pass
        if hasattr(self, "workspace_text"):
            self.workspace_text.insert("end", f"\n{msg}\n")
            self.workspace_text.see("end")

    
    def load_config(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                if isinstance(saved, dict):
                    self.paths.update(saved)
                    return True
            except Exception as exc:
                print(f"[WARN] Konnte config.json nicht laden: {exc}")
        return False

    def save_config(self):
        try:
            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(self.paths, f, indent=4, ensure_ascii=False)
        except Exception as exc:
            messagebox.showerror("Fehler beim Speichern", f"config.json konnte nicht gespeichert werden:\n{exc}")
    def _update_status_bar(self):
        if not hasattr(self, "status_label"):
            return
        tab = self.active_tab.get()
        path = self.paths.get(tab, "-")
        t_key = "target_short_appdata" if self.paths.get("ModTarget") == "appdata" else "target_short_local"
        self.status_label.configure(
            text=self.t("status_bar").format(tab=tab, path=path, target=self.t(t_key))
        )

    def _apply_modern_theme(self):
        self.colors = {
            "bg_main": "#1E1E1E",
            "bg_panel": "#252526",
            "bg_elevated": "#2D2D30",
            "bg_hover": "#3E3E42",
            "accent": "#5B6EE1",
            "accent_hover": "#4B5ED1",
            "text": "#E4E4E7",
            "text_muted": "#9CA3AF",
            "border": "#333337",
            "danger": "#D9383A",
        }
        self.configure(bg=self.colors["bg_main"])

        style = ttk.Style(self)
        style.theme_use("clam")

        style.configure(
            "Studio.Treeview",
            background=self.colors["bg_panel"],
            foreground=self.colors["text"],
            fieldbackground=self.colors["bg_panel"],
            borderwidth=0,
            rowheight=26,
            font=("Segoe UI", 9)
        )
        style.map(
            "Studio.Treeview",
            background=[("selected", self.colors["accent"])],
            foreground=[("selected", "#FFFFFF")]
        )
        style.configure(
            "Vertical.TScrollbar",
            background=self.colors["bg_elevated"],
            troughcolor=self.colors["bg_panel"],
            borderwidth=0,
            arrowcolor=self.colors["text_muted"]
        )

    def _make_flat_button(self, parent, text, command, primary=False):
        bg = self.colors["accent"] if primary else self.colors["bg_elevated"]
        hover = self.colors["accent_hover"] if primary else self.colors["bg_hover"]
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg="#FFFFFF" if primary else self.colors["text"],
            activebackground=hover,
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            padx=12,
            pady=6,
            cursor="hand2",
            font=("Segoe UI", 9, "bold" if primary else "normal")
        )
        btn.bind("<Enter>", lambda _e: btn.configure(bg=hover))
        btn.bind("<Leave>", lambda _e: btn.configure(bg=bg))
        return btn

    def _build_topbar(self):
        topbar = tk.Frame(self, bg=self.colors["bg_panel"], height=46)
        topbar.pack(side="top", fill="x")
        topbar.pack_propagate(False)

        # Untere Trennlinie
        tk.Frame(self, bg=self.colors["border"], height=1).pack(side="top", fill="x")

        # Dropdown-Menü "Neu ▾"
        self.new_mb = tk.Menubutton(
            topbar, text=self.t("menu_new", "Neu ▾"),
            bg=self.colors["bg_panel"], fg=self.colors["text"],
            activebackground=self.colors["bg_hover"], activeforeground="#FFFFFF",
            relief="flat", bd=0, padx=8, pady=8, cursor="hand2",
            font=("Segoe UI", 9, "bold")
        )
        self.new_menu = tk.Menu(
            self.new_mb, tearoff=0,
            bg=self.colors["bg_elevated"], fg=self.colors["text"],
            activebackground=self.colors["accent"], activeforeground="#FFFFFF",
            font=("Segoe UI", 9)
        )
        self.new_menu.add_command(
            label=self.t("new_template"),
            command=self.on_download_mod_template
        )
        self.new_menu.add_command(
            label=self.t("new_overlay"),
            command=self.on_create_overlay_mod
        )
        self.new_mb.configure(menu=self.new_menu)
        self.new_mb.pack(side="left", padx=(8, 2), pady=6)

        self.top_menu_btns = {}
        for key, cmd in (
            ("menu_edit", self.on_edit),
            ("menu_settings", self.on_settings),
            ("menu_addon_setup", self.on_blender_setup),
            ("menu_debugging", self.on_debugging),
        ):
            btn = tk.Button(
                topbar, text=self.t(key), command=cmd,
                bg=self.colors["bg_panel"], fg=self.colors["text"],
                activebackground=self.colors["bg_hover"], activeforeground="#FFFFFF",
                relief="flat", bd=0, padx=10, pady=8, cursor="hand2",
                font=("Segoe UI", 9)
            )
            btn.bind("<Enter>", lambda _e, b=btn: b.configure(bg=self.colors["bg_hover"]))
            btn.bind("<Leave>", lambda _e, b=btn: b.configure(bg=self.colors["bg_panel"]))
            btn.pack(side="left", padx=2, pady=6)
            self.top_menu_btns[key] = btn

        # Vertikaler Trenner
        tk.Frame(topbar, bg=self.colors["border"], width=1).pack(side="left", fill="y", padx=10, pady=8)

        # Haupt-Workflow-Buttons
        self.btn_dusklight = self._make_flat_button(
            topbar, self.t("btn_test_dusklight"), self.launch_dusklight, primary=True
        )
        self.btn_dusklight.pack(side="left", padx=4, pady=7)

        self.btn_blender = self._make_flat_button(
            topbar, self.t("btn_load_blender"), self.launch_blender
        )
        self.btn_blender.pack(side="left", padx=4, pady=7)

        self.btn_sound = self._make_flat_button(
            topbar, self.t("btn_open_sound"), self.launch_sound_tool
        )
        self.btn_sound.pack(side="left", padx=4, pady=7)


        # Rechts: Hilfe & Schließen
        close_btn = tk.Button(
            topbar, text="✕", command=self.destroy,
            bg=self.colors["bg_panel"], fg=self.colors["text_muted"],
            activebackground=self.colors["danger"], activeforeground="#FFFFFF",
            relief="flat", bd=0, width=4, cursor="hand2", font=("Segoe UI", 10)
        )
        close_btn.bind("<Enter>", lambda _e: close_btn.configure(bg=self.colors["danger"], fg="#FFFFFF"))
        close_btn.bind("<Leave>", lambda _e: close_btn.configure(bg=self.colors["bg_panel"], fg=self.colors["text_muted"]))
        close_btn.pack(side="right", fill="y")
        # Rechts: Sprach-Menü (🌐 DE ▾)
        lang_names = {
            "de": "Deutsch (de)",
            "en": "English (en)",
            "fr": "Français (fr)",
            "es": "Español (es)",
            "ja": "日本語 (ja)",
        }
        cur_lang = self.paths.get("Language", "de")
        self.lang_mb = tk.Menubutton(
            topbar,
            text=f"🌐 {cur_lang.upper()} ▾",
            bg=self.colors["bg_panel"],
            fg=self.colors["text_muted"],
            activebackground=self.colors["bg_hover"],
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            padx=10,
            cursor="hand2",
            font=("Segoe UI", 8, "bold")
        )
        lang_menu = tk.Menu(
            self.lang_mb,
            tearoff=0,
            bg=self.colors["bg_elevated"],
            fg=self.colors["text"],
            activebackground=self.colors["accent"],
            activeforeground="#FFFFFF",
            font=("Segoe UI", 9)
        )
        for code in get_available_languages():
            label = lang_names.get(code.lower(), code.upper())
            lang_menu.add_command(
                label=label,
                command=lambda c=code: self._change_language(c)
            )
        self.lang_mb.configure(menu=lang_menu)
        self.lang_mb.pack(side="right", fill="y", padx=(0, 4))

        self.help_btn = tk.Button(
            topbar, text=self.t("menu_help"), command=self.on_help,
            bg=self.colors["bg_panel"], fg=self.colors["text_muted"],
            activebackground=self.colors["bg_hover"], activeforeground="#FFFFFF",
            relief="flat", bd=0, padx=12, cursor="hand2", font=("Segoe UI", 9)
        )
        self.help_btn.bind("<Enter>", lambda _e: self.help_btn.configure(bg=self.colors["bg_hover"], fg="#FFFFFF"))
        self.help_btn.bind("<Leave>", lambda _e: self.help_btn.configure(bg=self.colors["bg_panel"], fg=self.colors["text_muted"]))
        self.help_btn.pack(side="right", fill="y")

    def _build_main_area(self):
        # Statusleiste unten zuerst reservieren
        status_bar = tk.Frame(self, bg=self.colors["bg_panel"], height=26)
        status_bar.pack(side="bottom", fill="x")
        status_bar.pack_propagate(False)
        tk.Frame(self, bg=self.colors["border"], height=1).pack(side="bottom", fill="x")

        self.status_label = tk.Label(
            status_bar, text="Bereit",
            bg=self.colors["bg_panel"], fg=self.colors["text_muted"],
            anchor="w", padx=12, font=("Segoe UI", 8)
        )
        self.status_label.pack(side="left", fill="both", expand=True)

        # Hauptcontainer mit vertikaler Tab-Leiste + größenverstellbarem PanedWindow
        body = tk.Frame(self, bg=self.colors["bg_main"])
        body.pack(side="top", fill="both", expand=True)

        # 1. Vertikale Navigationsleiste ganz links (90° gedrehte Beschriftung)
        nav_rail = tk.Frame(body, width=36, bg="#18181B")
        nav_rail.pack(side="left", fill="y")
        nav_rail.pack_propagate(False)
        tk.Frame(body, bg=self.colors["border"], width=1).pack(side="left", fill="y")

        self.tab_buttons = {}
        tab_heights = {"Original": 96, "Import": 82, "Mod": 68}

        for tab_name in ("Original", "Import", "Mod"):
            h = tab_heights[tab_name]
            cv = tk.Canvas(
                nav_rail, width=36, height=h,
                bg="#18181B", highlightthickness=0, cursor="hand2"
            )
            cv.pack(side="top", fill="x")

            # Linker farbiger Aktiv-Balken (wird in switch_tree_tab ein-/ausgeblendet)
            bar_id = cv.create_rectangle(0, 4, 3, h - 4, fill="#18181B", outline="")
            txt_id = cv.create_text(
                19, h // 2,
                text=tab_name.upper(),
                angle=90,
                fill=self.colors["text_muted"],
                font=("Segoe UI", 8, "bold")
            )

            cv.bind("<Button-1>", lambda _e, t=tab_name: self.switch_tree_tab(t))
            cv.bind("<Enter>", lambda _e, t=tab_name: self._on_tab_hover(t, True))
            cv.bind("<Leave>", lambda _e, t=tab_name: self._on_tab_hover(t, False))
            self.tab_buttons[tab_name] = (cv, bar_id, txt_id)

        # 2. Größenverstellbarer Split-Bereich (Explorer links | Konsole/Inspektor rechts)
        paned = tk.PanedWindow(
            body, orient="horizontal",
            bg=self.colors["border"], sashwidth=4, sashrelief="flat", bd=0
        )
        paned.pack(side="left", fill="both", expand=True)

        # Linker Explorer-Container
        explorer_box = tk.Frame(paned, bg=self.colors["bg_panel"], width=300)
        explorer_header = tk.Frame(explorer_box, bg=self.colors["bg_panel"], height=34)
        explorer_header.pack(side="top", fill="x")
        explorer_header.pack_propagate(False)

        self.explorer_title = tk.Label(
            explorer_header, text="EXPLORER · ORIGINAL",
            bg=self.colors["bg_panel"], fg=self.colors["text_muted"],
            anchor="w", padx=12, font=("Segoe UI", 8, "bold")
        )
        self.explorer_title.pack(side="left", fill="both", expand=True)
        tk.Frame(explorer_box, bg=self.colors["border"], height=1).pack(side="top", fill="x")
        
        # Suchleiste oberhalb des Dateibaums
        search_bar = tk.Frame(explorer_box, bg=self.colors["bg_panel"], height=32)
        search_bar.pack(side="top", fill="x", padx=6, pady=(6, 2))
        search_bar.pack_propagate(False)

        self.search_var = tk.StringVar()
        self.search_entry = tk.Entry(
            search_bar,
            textvariable=self.search_var,
            bg=self.colors["bg_elevated"],
            fg=self.colors["text"],
            insertbackground="#FFFFFF",
            relief="flat",
            font=("Segoe UI", 9)
        )
        self.search_entry.pack(side="left", fill="both", expand=True, ipady=2, padx=(0, 4))

        clear_search_btn = tk.Button(
            search_bar,
            text="✕",
            command=self._clear_explorer_search,
            bg=self.colors["bg_elevated"],
            fg=self.colors["text_muted"],
            activebackground=self.colors["bg_hover"],
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            width=3,
            cursor="hand2",
            font=("Segoe UI", 8)
        )
        clear_search_btn.pack(side="right", fill="y")

        self._search_after_id = None
        self.search_var.trace_add("write", self._on_search_changed)

        tree_wrap = tk.Frame(explorer_box, bg=self.colors["bg_panel"])
        tree_wrap.pack(side="top", fill="both", expand=True, padx=4, pady=4)

        self.tree = ttk.Treeview(tree_wrap, show="tree", style="Studio.Treeview")
        vsb = ttk.Scrollbar(tree_wrap, orient="vertical", command=self.tree.yview, style="Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewOpen>>", self._on_tree_expand)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self._build_tree_context_menu()


        # Rechter Arbeitsbereich mit umschaltbaren Reitern (Konsole vs. JSON/TXT-Editor)
        workspace = tk.Frame(paned, bg=self.colors["bg_main"])

        # Obere Reiter-Leiste
        ws_tabbar = tk.Frame(workspace, bg=self.colors["bg_panel"], height=36)
        ws_tabbar.pack(side="top", fill="x")
        ws_tabbar.pack_propagate(False)

        self.ws_tab_buttons = {}
        for tab_id, key in (
            ("console", "tab_console"),
            ("editor", "tab_editor"),
        ):
            btn = tk.Button(
                ws_tabbar,
                text=self.t(key),
                command=lambda tid=tab_id: self.switch_workspace_tab(tid),
                bg=self.colors["bg_panel"],
                fg=self.colors["text_muted"],
                activebackground=self.colors["bg_elevated"],
                activeforeground="#FFFFFF",
                relief="flat",
                bd=0,
                padx=16,
                pady=8,
                cursor="hand2",
                font=("Segoe UI", 9, "bold")
            )
            btn.pack(side="left", fill="y")
            self.ws_tab_buttons[tab_id] = btn

        self.info_label = tk.Label(
            ws_tabbar,
            text="Bereit · Wähle links eine Datei aus",
            bg=self.colors["bg_panel"],
            fg=self.colors["text_muted"],
            anchor="e",
            padx=14,
            font=("Segoe UI", 8)
        )
        self.info_label.pack(side="right", fill="both", expand=True)

        tk.Frame(workspace, bg=self.colors["border"], height=1).pack(side="top", fill="x")

        # Container für die wechselbaren Ansichten
        ws_stack = tk.Frame(workspace, bg=self.colors["bg_main"])
        ws_stack.pack(side="top", fill="both", expand=True)

        # --- Ansicht 1: Konsole / Debugging ---
        self.console_frame = tk.Frame(ws_stack, bg=self.colors["bg_main"])
        console_sb = ttk.Scrollbar(self.console_frame, orient="vertical", style="Vertical.TScrollbar")
        self.workspace_text = tk.Text(
            self.console_frame,
            bg=self.colors["bg_main"],
            fg=self.colors["text"],
            insertbackground="#FFFFFF",
            selectbackground=self.colors["accent"],
            font=("Cascadia Code", 10),
            bd=0,
            padx=16,
            pady=12,
            yscrollcommand=console_sb.set
        )
        console_sb.configure(command=self.workspace_text.yview)
        console_sb.pack(side="right", fill="y")
        self.workspace_text.pack(side="left", fill="both", expand=True)

        # --- Ansicht 2: JSON / TXT Editor ---
        self.editor_frame = tk.Frame(ws_stack, bg=self.colors["bg_main"])
        self.current_editor_file = ""

        editor_toolbar = tk.Frame(self.editor_frame, bg=self.colors["bg_elevated"], height=38)
        editor_toolbar.pack(side="top", fill="x")
        editor_toolbar.pack_propagate(False)

        self.editor_file_label = tk.Label(
            editor_toolbar,
            text="Keine Datei geöffnet (klicke links auf eine .json oder .txt Datei)",
            bg=self.colors["bg_elevated"],
            fg=self.colors["text"],
            anchor="w",
            padx=12,
            font=("Segoe UI", 9)
        )
        self.editor_file_label.pack(side="left", fill="both", expand=True)

        self.btn_editor_format = self._make_flat_button(
            editor_toolbar, self.t("btn_format_json"), self._format_editor_json
        )
        self.btn_editor_format.pack(side="right", padx=(4, 10), pady=4)

        self.btn_editor_save = self._make_flat_button(
            editor_toolbar, self.t("btn_save"), self._save_editor_file, primary=True
        )
        self.btn_editor_save.pack(side="right", padx=4, pady=4)

        tk.Frame(self.editor_frame, bg=self.colors["border"], height=1).pack(side="top", fill="x")

        editor_sb = ttk.Scrollbar(self.editor_frame, orient="vertical", style="Vertical.TScrollbar")
        self.editor_text = tk.Text(
            self.editor_frame,
            bg=self.colors["bg_main"],
            fg=self.colors["text"],
            insertbackground="#FFFFFF",
            selectbackground=self.colors["accent"],
            font=("Cascadia Code", 10),
            undo=True,
            bd=0,
            padx=16,
            pady=12,
            yscrollcommand=editor_sb.set
        )
        editor_sb.configure(command=self.editor_text.yview)
        editor_sb.pack(side="right", fill="y")
        self.editor_text.pack(side="left", fill="both", expand=True)
        self.editor_text.bind("<Control-s>", lambda _e: self._save_editor_file())

        self.switch_workspace_tab("console")

        paned.add(explorer_box, minsize=220)
        paned.add(workspace, minsize=400)

    def _on_tab_hover(self, tab_name, entering):
        if self.active_tab.get() == tab_name:
            return
        cv, _bar_id, txt_id = self.tab_buttons[tab_name]
        cv.configure(bg=self.colors["bg_elevated"] if entering else "#18181B")
        cv.itemconfigure(txt_id, fill="#FFFFFF" if entering else self.colors["text_muted"])

    def switch_tree_tab(self, tab_name):
        if hasattr(self, "search_var"): self.search_var.set("")
        self.active_tab.set(tab_name)
        for name, (cv, bar_id, txt_id) in self.tab_buttons.items():
            if name == tab_name:
                cv.configure(bg=self.colors["bg_panel"])
                cv.itemconfigure(bar_id, fill=self.colors["accent"])
                cv.itemconfigure(txt_id, fill="#FFFFFF")
            else:
                cv.configure(bg="#18181B")
                cv.itemconfigure(bar_id, fill="#18181B")
                cv.itemconfigure(txt_id, fill=self.colors["text_muted"])

        if hasattr(self, "explorer_title"):
            self.explorer_title.configure(text=f"EXPLORER · {tab_name.upper()}")

        root_dir = self.paths.get(tab_name, "")
        self.populate_tree(root_dir)

        if hasattr(self, "status_label"):
            target_txt = "Lokal (./mods)" if self.paths.get("ModTarget", "local") == "local" else "Global (%APPDATA%)"
            self.status_label.configure(
                text=f"Aktiver Tab: {tab_name} ({root_dir or 'nicht gesetzt'})   |   Mod-Ziel: {target_txt}"
            )
        self._update_status_bar()
        
    def populate_tree(self, root_path):
        self.tree.delete(*self.tree.get_children())
        if not root_path or not os.path.exists(root_path):
            self.tree.insert("", "end", text=f"[Pfad nicht gefunden: {root_path}]")
            return
        root_node = self.tree.insert(
            "", "end",
            text=os.path.basename(root_path) or root_path,
            open=True,
            values=[root_path]
        )
        self._insert_children(root_node, root_path)
    def _clear_explorer_search(self):
        if hasattr(self, "search_var"):
            self.search_var.set("")

    def _on_search_changed(self, *_args):
        if self._search_after_id:
            self.after_cancel(self._search_after_id)
        # Kurzes Debouncing (180 ms), damit schnelles Tippen flüssig bleibt
        self._search_after_id = self.after(180, self._apply_explorer_filter)

    def _apply_explorer_filter(self):
        self._search_after_id = None
        query = self.search_var.get().strip().lower()
        root_dir = self.paths.get(self.active_tab.get(), "")

        if not query:
            self.populate_tree(root_dir)
            return

        self.tree.delete(*self.tree.get_children())
        if not root_dir or not os.path.exists(root_dir):
            self.tree.insert("", "end", text="[Kein gültiger Ordner]")
            return

        skip_dirs = {".git", ".github", "__pycache__", "node_modules"}
        matches = []
        max_results = 200

        for root, dirs, files in os.walk(root_dir):
            dirs[:] = [d for d in dirs if d not in skip_dirs]

            for d in sorted(dirs, key=str.lower):
                if query in d.lower():
                    full_dir = os.path.join(root, d)
                    rel_dir = os.path.relpath(full_dir, root_dir)
                    matches.append((f"📁 {rel_dir}", full_dir, True))
                    if len(matches) >= max_results:
                        break
            if len(matches) >= max_results:
                break

            for fn in sorted(files, key=str.lower):
                if query in fn.lower():
                    full_path = os.path.join(root, fn)
                    rel_path = os.path.relpath(full_path, root_dir)
                    matches.append((rel_path, full_path, False))
                    if len(matches) >= max_results:
                        break
            if len(matches) >= max_results:
                break

        if not matches:
            self.tree.insert("", "end", text=f"Keine Treffer für '{query}'")
            return

        for label, full_path, is_dir in matches:
            node = self.tree.insert("", "end", text=label, values=[full_path])
            if is_dir:
                self.tree.insert(node, "end", text="...")

        if len(matches) >= max_results:
            self.tree.insert("", "end", text=f"... (erste {max_results} Treffer angezeigt)")

    def _insert_children(self, parent, path):
        try:
            items = sorted(os.listdir(path), key=lambda s: (not os.path.isdir(os.path.join(path, s)), s.lower()))
            for name in items:
                full = os.path.join(path, name)
                node = self.tree.insert(parent, "end", text=name, values=[full])
                if os.path.isdir(full):
                    self.tree.insert(node, "end", text="...")
        except PermissionError:
            pass

    def _on_tree_expand(self, _event):
        node = self.tree.focus()
        vals = self.tree.item(node, "values")
        if not vals:
            return
        children = self.tree.get_children(node)
        if len(children) == 1:
            first_child = next(iter(children))
            if self.tree.item(first_child, "text") == "...":
                self.tree.delete(first_child)
                self._insert_children(node, next(iter(vals)))


    def switch_workspace_tab(self, tab_id):
        for tid, btn in self.ws_tab_buttons.items():
            if tid == tab_id:
                btn.configure(bg=self.colors["bg_main"], fg="#FFFFFF")
            else:
                btn.configure(bg=self.colors["bg_panel"], fg=self.colors["text_muted"])

        if tab_id == "editor":
            self.console_frame.pack_forget()
            self.editor_frame.pack(fill="both", expand=True)
        else:
            self.editor_frame.pack_forget()
            self.console_frame.pack(fill="both", expand=True)

    def _open_file_in_editor(self, filepath):
        try:
            with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            self.current_editor_file = filepath
            self.editor_file_label.configure(text=f"Datei: {filepath}")
            self.editor_text.delete("1.0", "end")
            self.editor_text.insert("1.0", content)
            self.switch_workspace_tab("editor")
        except Exception as exc:
            messagebox.showerror("Fehler beim Öffnen", f"Datei konnte nicht geladen werden:\n{exc}")

    def _format_editor_json(self):
        raw = self.editor_text.get("1.0", "end-1c").strip()
        if not raw:
            return
        try:
            parsed = json.loads(raw)
            formatted = json.dumps(parsed, indent=4, ensure_ascii=False)
            self.editor_text.delete("1.0", "end")
            self.editor_text.insert("1.0", formatted + "\n")
        except json.JSONDecodeError as exc:
            messagebox.showerror(
                "Ungültiges JSON",
                f"JSON-Syntaxfehler in Zeile {exc.lineno}, Spalte {exc.colno}:\n{exc.msg}"
            )

    def _save_editor_file(self):
        if not self.current_editor_file:
            chosen = filedialog.asksaveasfilename(
                title="Datei speichern unter",
                defaultextension=".json",
                filetypes=[("JSON-Dateien", "*.json"), ("Textdateien", "*.txt"), ("Alle Dateien", "*.*")]
            )
            if not chosen:
                return
            self.current_editor_file = chosen

        content = self.editor_text.get("1.0", "end-1c")
        if self.current_editor_file.lower().endswith((".json", ".json.in")):
            try:
                json.loads(content)
            except json.JSONDecodeError as exc:
                if not messagebox.askyesno(
                    "JSON-Warnung",
                    f"Die Datei enthält einen JSON-Fehler (Zeile {exc.lineno}):\n{exc.msg}\n\nTrotzdem speichern?"
                ):
                    return

        try:
            with open(self.current_editor_file, "w", encoding="utf-8") as f:
                f.write(content)
            self.editor_file_label.configure(text=f"Datei: {self.current_editor_file}  [Gespeichert]")
            self.log("log_file_saved", path=self.current_editor_file)
        except Exception as exc:
            messagebox.showerror("Speichern fehlgeschlagen", f"Konnte Datei nicht speichern:\n{exc}")

    def _on_tree_select(self, _event):
        node = self.tree.focus()
        vals = self.tree.item(node, "values")
        if not vals:
            return

        sel_path = next(iter(vals))
        tp_info = describe_tp_stage_or_room(sel_path, self.tp_db)

        if os.path.isfile(sel_path):
            size_kb = os.path.getsize(sel_path) / 1024
            header = f"{os.path.basename(sel_path)} ({size_kb:.1f} KB)"
            if tp_info:
                header = f"{tp_info}  |  {header}"
            self.info_label.configure(text=header)

            text_exts = {".json", ".in", ".txt", ".cpp", ".hpp", ".h", ".c", ".py", ".md", ".log", ".cmake"}
            _, ext = os.path.splitext(sel_path)
            if ext.lower() in text_exts or os.path.basename(sel_path).lower() == "cmakelists.txt":
                self._open_file_in_editor(sel_path)
            elif tp_info:
                self.workspace_text.insert("end", f"\n[INFO] {tp_info}\n")
        else:
            header = f"Ordner: {os.path.basename(sel_path)}"
            if tp_info:
                header = tp_info
                self.workspace_text.insert("end", f"\n[INFO] {tp_info}\n")
            self.info_label.configure(text=header)

    def get_selected_path(self):
        node = self.tree.focus()
        vals = self.tree.item(node, "values")
        return next(iter(vals)) if vals else ""

        
    def _build_tree_context_menu(self):
        self.tree_menu = tk.Menu(
            self, tearoff=0,
            bg=self.colors["bg_elevated"], fg=self.colors["text"],
            activebackground=self.colors["accent"], activeforeground="#FFFFFF",
            font=("Segoe UI", 9)
        )
        self.tree_menu.add_command(
            label=self.t("ctx_open_explorer"),
            command=self._ctx_open_in_explorer
        )
        self.tree_menu.add_command(
            label=self.t("ctx_copy_overlay"),
            command=self._ctx_copy_to_mod_overlay
        )
        self.tree_menu.add_separator()
        self.tree_menu.add_command(
            label=self.t("ctx_delete"),
            command=self._ctx_delete_item
        )

        self.tree.bind("<Button-3>", self._on_tree_right_click)

    def _on_tree_right_click(self, event):
        row_id = self.tree.identify_row(event.y)
        if not row_id:
            return
        self.tree.selection_set(row_id)
        self.tree.focus(row_id)
        self._on_tree_select(None)
        try:
            self.tree_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.tree_menu.grab_release()

    def _ctx_open_in_explorer(self):
        sel = self.get_selected_path()
        if not sel or not os.path.exists(sel):
            return
        norm = os.path.normpath(sel)
        subprocess.Popen(["explorer", "/select,", norm])

    def _ctx_copy_to_mod_overlay(self):
        sel = self.get_selected_path()
        if not sel or not os.path.exists(sel):
            return

        mod_dir = self.paths.get("Mod", "").strip()
        if not mod_dir or not os.path.exists(mod_dir):
            messagebox.showwarning("Mod-Ordner fehlt", "Bitte lege zuerst unter 'Einstellungen' einen gültigen Mod-Ordner fest.")
            return

        # Spiegelt automatisch den Spielpfad ab 'res/...' (z. B. res/Stage/R_SP01/R01_00.arc)
        norm = os.path.normpath(sel)
        parts = norm.split(os.sep)
        lower_parts = [p.lower() for p in parts]

        if "res" in lower_parts:
            res_idx = lower_parts.index("res")
            rel_overlay = os.path.join("overlay", *parts[res_idx:])
        else:
            rel_overlay = os.path.join("overlay", os.path.basename(norm))

        dst_path = os.path.join(mod_dir, rel_overlay)

        try:
            if os.path.isdir(norm):
                shutil.copytree(norm, dst_path, dirs_exist_ok=True)
            else:
                os.makedirs(os.path.dirname(dst_path), exist_ok=True)
                shutil.copy2(norm, dst_path)

            self.log("log_copied_overlay", path=dst_path)
            if self.active_tab.get() == "Mod":
                self.switch_tree_tab("Mod")
        except Exception as exc:
            messagebox.showerror("Kopieren fehlgeschlagen", f"Konnte nicht ins Mod-Overlay kopieren:\n{exc}")

    def _ctx_delete_item(self):
        sel = self.get_selected_path()
        if not sel or not os.path.exists(sel):
            return

        active_root = self.paths.get(self.active_tab.get(), "").strip()
        if active_root and os.path.abspath(sel) == os.path.abspath(active_root):
            messagebox.showwarning("Nicht erlaubt", "Der Hauptordner des Tabs selbst kann nicht gelöscht werden.")
            return

        kind = self.t("kind_folder") if os.path.isdir(sel) else self.t("kind_file")
        if not messagebox.askyesno("Löschen bestätigen", f"Möchtest du diese {kind} wirklich endgültig löschen?\n\n{sel}"):
            return

        try:
            if os.path.isdir(sel):
                shutil.rmtree(sel)
            else:
                os.remove(sel)
            self.log("log_deleted", kind=kind, path=sel)
            self.switch_tree_tab(self.active_tab.get())
        except Exception as exc:
            messagebox.showerror("Löschen fehlgeschlagen", f"Konnte {kind} nicht löschen:\n{exc}")

    def launch_blender(self):
        sel = self.get_selected_path()
        blender_exe = self.paths.get("Blender", "").strip()
        if not blender_exe or not os.path.exists(blender_exe):
            messagebox.showwarning("Blender fehlt", f"Blender nicht gefunden unter:\n{blender_exe}")
            return

        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        addon_script = os.path.join(repo_root, "blender_addon", "Dusk2Moon_RoomSuite.py")

        if not os.path.exists(addon_script):
            messagebox.showwarning(
                "RoomSuite-Skript fehlt",
                f"Dusk2Moon_RoomSuite.py wurde nicht gefunden unter:\n{addon_script}"
            )
            return

        cmd = [blender_exe, "--python", addon_script]
        if sel and os.path.exists(sel):
            cmd.extend(["--", "--arc", sel])

        self.workspace_text.insert("end", f"\n[START] {' '.join(cmd)}\n")

        def run_blender():
            proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace"
            )
            for line in proc.stdout:
                self.after(0, lambda l=line: self.workspace_text.insert("end", f"[Blender] {l}"))

        threading.Thread(target=run_blender, daemon=True).start()

    def _get_dusklight_mods_dir(self):
        target_mode = self.paths.get("ModTarget", "local")

        if target_mode == "appdata":
            appdata = os.environ.get("APPDATA", "")
            if appdata:
                std_mods = os.path.join(appdata, "TwilitRealm", "Dusklight", "mods")
                os.makedirs(std_mods, exist_ok=True)
                return std_mods
            return ""

        dusk_exe = self.paths.get("Dusklight", "").strip()
        if not dusk_exe:
            return ""
        base_dir = dusk_exe if os.path.isdir(dusk_exe) else os.path.dirname(dusk_exe)
        if os.path.exists(base_dir):
            local_mods = os.path.join(base_dir, "mods")
            os.makedirs(local_mods, exist_ok=True)
            return local_mods
        return ""
    def launch_dusklight(self):
        mod_dir = self.paths.get("Mod", "").strip()
        dusk_exe = self.paths.get("Dusklight", "").strip()

        if not mod_dir or not os.path.exists(mod_dir):
            messagebox.showwarning("Mod-Ordner fehlt", "Bitte wähle zuerst unter 'Einstellungen' oder 'Neu ▾' einen gültigen Mod-Ordner.")
            return

        has_manifest = os.path.exists(os.path.join(mod_dir, "mod.json")) or os.path.exists(os.path.join(mod_dir, "mod.json.in"))
        has_overlay = os.path.exists(os.path.join(mod_dir, "overlay"))
        if not has_manifest and not has_overlay:
            messagebox.showwarning(
                "Kein gültiger Mod-Projektordner",
                f"Im gewählten Mod-Ordner wurden weder 'mod.json' noch ein 'overlay'-Ordner gefunden:\n{mod_dir}\n\n"
                "Bitte wähle unter 'Einstellungen' direkt deinen einzelnen Mod-Projektordner aus."
            )
            return

        if not dusk_exe or not os.path.exists(dusk_exe):
            messagebox.showwarning("Dusklight fehlt", f"Dusklight nicht gefunden unter:\n{dusk_exe}")
            return

        target_mods_dir = self._get_dusklight_mods_dir()
        if not target_mods_dir:
            messagebox.showerror("Zielordner fehlt", "Konnte den Dusklight-Mods-Ordner nicht ermitteln.")
            return

        pkg_name = os.path.basename(os.path.normpath(mod_dir))
        mod_json_path = os.path.join(mod_dir, "mod.json")
        if os.path.exists(mod_json_path):
            try:
                with open(mod_json_path, "r", encoding="utf-8") as jf:
                    meta = json.load(jf)
                raw_name = meta.get("name", "").strip()
                if raw_name:
                    pkg_name = "".join(c if (c.isalnum() or c in "_-") else "_" for c in raw_name)
            except Exception:
                pass

        dusk_out_path = os.path.join(target_mods_dir, f"{pkg_name}.dusk")
        self.log("log_pack_dusk", out=dusk_out_path)

        def worker():
            try:
                exclude_dirs = {".git", ".github", "build", "cmake", "dusklight", "__pycache__"}
                exclude_exts = {".blend", ".blend1", ".fbx", ".dae", ".tmp", ".dusk", ".iso", ".wbfs"}
                file_count = 0

                with zipfile.ZipFile(dusk_out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for root, dirs, files in os.walk(mod_dir):
                        dirs[:] = [d for d in dirs if d not in exclude_dirs]
                        for fn in files:
                            _, ext = os.path.splitext(fn)
                            if ext.lower() in exclude_exts:
                                continue
                            full_path = os.path.join(root, fn)
                            if os.path.abspath(full_path) == os.path.abspath(dusk_out_path):
                                continue
                            rel_path = os.path.relpath(full_path, mod_dir).replace("\\", "/")
                            zf.write(full_path, rel_path)
                            file_count += 1

                def on_done():
                    self.workspace_text.insert(
                        "end",
                        f"[OK] {file_count} Datei(en) gepackt nach:\n     {dusk_out_path}\n"
                    )
                    if os.path.isdir(dusk_exe):
                        messagebox.showwarning(
                            "Falscher Pfad",
                            f"Unter 'Dusklight' ist ein Ordner statt einer .exe eingetragen:\n{dusk_exe}"
                        )
                        return
                    os.startfile(dusk_exe)
                    self.log("log_dusklight_started", exe=dusk_exe)

                self.after(0, on_done)
            except Exception as exc:
                err_msg = str(exc)
                self.after(0, lambda msg=err_msg: messagebox.showerror("Fehler beim Packen / Starten", f"Vorgang fehlgeschlagen:\n{msg}"))

        threading.Thread(target=worker, daemon=True).start()

    def launch_sound_tool(self):
        sel = self.get_selected_path()
        sound_exe = self.paths.get("SoundTool", "").strip()
        if sound_exe and os.path.exists(sound_exe):
            args = [sound_exe, sel] if sel else [sound_exe]
            subprocess.Popen(args)
            self.workspace_text.insert("end", f"\n[START] Sound-Tool gestartet (Auswahl: {sel})\n")
        else:
            self.workspace_text.insert("end", f"\n[INFO] Kein Sound-Tool hinterlegt. Auswahl: {sel}\n")

    def _find_git_exe(self):
        git_exe = shutil.which("git")
        if git_exe:
            return git_exe
        candidates = [
            r"C:\Program Files\Git\cmd\git.exe",
            r"C:\Program Files (x86)\Git\cmd\git.exe",
        ]
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            gh_desktop = os.path.join(local_app, "GitHubDesktop")
            if os.path.exists(gh_desktop):
                for entry in os.listdir(gh_desktop):
                    if entry.startswith("app-"):
                        candidates.append(os.path.join(gh_desktop, entry, "resources", "app", "git", "cmd", "git.exe"))
        for c in candidates:
            if os.path.exists(c):
                return c
        return None

    def on_download_mod_template(self):
        target_base = filedialog.askdirectory(title="Zielordner für das Dusklight Mod-Template wählen")
        if not target_base:
            return
        target_base = os.path.normpath(target_base)

        mod_name = simpledialog.askstring("Projektname", "Name des neuen Mod-Ordners:", initialvalue="my_dusklight_mod")
        if not mod_name:
            return

        dest_dir = os.path.join(target_base, mod_name.strip())
        if os.path.exists(dest_dir):
            messagebox.showwarning("Ordner existiert", f"Der Ordner existiert bereits:\n{dest_dir}")
            return

        repo_url = "https://github.com"

        try:
            self.workspace_text.insert("end", f"\n[TEMPLATE] Erstelle mod-template unter {dest_dir} ...\n")
            self.update_idletasks()

            git_exe = self._find_git_exe()
            if git_exe:
                res = subprocess.run(
                    [git_exe, "clone", "--depth", "1", repo_url, dest_dir],
                    capture_output=True, text=True
                )
                if res.returncode == 0 and os.path.exists(dest_dir):
                    git_dir = os.path.join(dest_dir, ".git")
                    if os.path.exists(git_dir):
                        shutil.rmtree(git_dir, ignore_errors=True)
                    self.paths["Mod"] = dest_dir
                    self.save_config()
                    self.switch_tree_tab("Mod")
                    self.workspace_text.insert("end", f"[OK] Dusklight Mod-Template per Git geklont:\n{dest_dir}\n")
                    return

            os.makedirs(os.path.join(dest_dir, "src"), exist_ok=True)
            os.makedirs(os.path.join(dest_dir, "overlay", "res", "Stage"), exist_ok=True)
            os.makedirs(os.path.join(dest_dir, "res"), exist_ok=True)
            os.makedirs(os.path.join(dest_dir, "textures"), exist_ok=True)
            os.makedirs(os.path.join(dest_dir, "tools"), exist_ok=True)

            clean_id = "".join(c if c.isalnum() or c == "_" else "_" for c in mod_name.strip().lower())
            with open(os.path.join(dest_dir, "mod.json.in"), "w", encoding="utf-8") as f:
                json.dump({
                    "id": f"com.example.{clean_id}",
                    "name": mod_name.strip(),
                    "version": "1.0.0",
                    "author": "Dusk2Moon User",
                    "description": "Dusklight Mod erstellt mit Dusk2Moon Studio."
                }, f, indent=4, ensure_ascii=False)

            with open(os.path.join(dest_dir, "CMakeLists.txt"), "w", encoding="utf-8") as f:
                f.write(
                    f"cmake_minimum_required(VERSION 3.20)\n"
                    f"project({clean_id})\n\n"
                    f"set(DUSKLIGHT_VERSION \"main\" CACHE STRING \"Dusklight version\")\n"
                )

            with open(os.path.join(dest_dir, "src", "mod.cpp"), "w", encoding="utf-8") as f:
                f.write(
                    "#include <dusk/mod.hpp>\n\n"
                    "extern \"C\" void mod_init() {\n"
                    "    // Dein Mod-Code hier\n"
                    "}\n"
                )

            self.paths["Mod"] = dest_dir
            self.save_config()
            self.switch_tree_tab("Mod")
            self.workspace_text.insert("end", f"[OK] Dusklight Mod-Template lokal erstellt:\n{dest_dir}\n")
        except Exception as exc:
            messagebox.showerror("Fehler", f"Template konnte nicht erstellt werden:\n{exc}")
    def on_create_overlay_mod(self):
        target_base = filedialog.askdirectory(title="Zielordner für neuen Overlay-Mod wählen")
        if not target_base:
            return

        mod_name = simpledialog.askstring("Mod-Name", "Name des Overlay-Mods:", initialvalue="MyOverlayMod")
        if not mod_name:
            return

        clean_folder = "".join(c if (c.isalnum() or c in "_-") else "_" for c in mod_name.strip())
        mod_dir = os.path.join(target_base, clean_folder)
        if os.path.exists(mod_dir):
            messagebox.showwarning("Ordner existiert", f"Der Ordner existiert bereits:\n{mod_dir}")
            return

        try:
            os.makedirs(os.path.join(mod_dir, "overlay", "res", "Stage"), exist_ok=True)
            os.makedirs(os.path.join(mod_dir, "res"), exist_ok=True)

            mod_manifest = {
                "id": f"com.user.{clean_folder.lower()}",
                "name": mod_name.strip(),
                "version": "1.0.0",
                "author": "Dusk2Moon User",
                "description": "Overlay-Mod erstellt mit Dusk2Moon Studio."
            }
            with open(os.path.join(mod_dir, "mod.json"), "w", encoding="utf-8") as jf:
                json.dump(mod_manifest, jf, indent=4, ensure_ascii=False)

            self.paths["Mod"] = mod_dir
            self.save_config()
            self.switch_tree_tab("Mod")
            self.workspace_text.insert(
                "end",
                f"\n[OK] Overlay-Mod erstellt unter: {mod_dir}\n"
                f"     Struktur: overlay/res/Stage/, res/ und mod.json\n"
            )
        except Exception as exc:
            messagebox.showerror("Fehler", f"Overlay-Mod konnte nicht erstellt werden:\n{exc}")

    def on_edit(self):
        self.workspace_text.insert("end", "\n[INFO] Bearbeiten-Modus aktiv.\n")


    def _change_language(self, lang_code):
        self.paths["Language"] = lang_code
        self.tp_db = load_tp_database(lang_code)
        self.ui_strings = load_ui_strings(lang_code)
        self.save_config()

        if hasattr(self, "lang_mb"):
            self.lang_mb.configure(text=f"🌐 {lang_code.upper()} ▾")

        self._apply_ui_language()
        self._on_tree_select(None)
        self.log("log_lang_changed", lang=lang_code.upper())

    def _apply_ui_language(self):
        if hasattr(self, "new_mb"):
            self.new_mb.configure(text=self.t("menu_new", "Neu ▾"))
        if hasattr(self, "new_menu"):
            self.new_menu.entryconfigure(0, label=self.t("new_template"))
            self.new_menu.entryconfigure(1, label=self.t("new_overlay"))
        if hasattr(self, "top_menu_btns"):
            for key, btn in self.top_menu_btns.items():
                btn.configure(text=self.t(key))
        if hasattr(self, "btn_dusklight"):
            self.btn_dusklight.configure(text=self.t("btn_test_dusklight"))
        if hasattr(self, "btn_blender"):
            self.btn_blender.configure(text=self.t("btn_load_blender"))
        if hasattr(self, "btn_sound"):
            self.btn_sound.configure(text=self.t("btn_open_sound"))
        if hasattr(self, "help_btn"):
            self.help_btn.configure(text=self.t("menu_help"))
        if hasattr(self, "ws_tab_buttons"):
            self.ws_tab_buttons["console"].configure(text=self.t("tab_console"))
            self.ws_tab_buttons["editor"].configure(text=self.t("tab_editor"))
        if hasattr(self, "btn_editor_format"):
            self.btn_editor_format.configure(text=self.t("btn_format_json"))
        if hasattr(self, "btn_editor_save"):
            self.btn_editor_save.configure(text=self.t("btn_save"))
        if hasattr(self, "tree_menu"):
            self.tree_menu.entryconfigure(0, label=self.t("ctx_open_explorer"))
            self.tree_menu.entryconfigure(1, label=self.t("ctx_copy_overlay"))
            self.tree_menu.entryconfigure(3, label=self.t("ctx_delete"))
        if hasattr(self, "info_label") and not self.get_selected_path():
            self.info_label.configure(text=self.t("status_ready"))
        self._update_status_bar()
            
    def _get_blender_python_exe(self):
        blender_exe = self.paths.get("Blender", "").strip()
        if not blender_exe or not os.path.exists(blender_exe):
            return ""
        base_dir = os.path.dirname(blender_exe)
        # Suche nach <version>/python/bin/python.exe neben blender.exe
        for entry in sorted(os.listdir(base_dir), reverse=True):
            cand = os.path.join(base_dir, entry, "python", "bin", "python.exe")
            if os.path.exists(cand):
                return cand
        return ""

    def _get_blender_addon_config_path(self):
        appdata = os.environ.get("APPDATA", "")
        if not appdata:
            return ""
        blender_root = os.path.join(appdata, "Blender Foundation", "Blender")
        ver_folder = ""

        # Passende Blender-Version aus dem konfigurierten Pfad ableiten (z. B. "5.3")
        blender_exe = self.paths.get("Blender", "").strip()
        if blender_exe:
            parent_name = os.path.basename(os.path.dirname(blender_exe))
            if parent_name and parent_name.isdigit():
                ver_folder = parent_name

        # Fallback: höchste installierte Blender-Version in %APPDATA% verwenden
        if not ver_folder and os.path.exists(blender_root):
            versions = sorted(
                [d for d in os.listdir(blender_root) if os.path.isdir(os.path.join(blender_root, d))],
                reverse=True
            )
            if versions:
                ver_folder = next(iter(versions))

        if not ver_folder:
            return ""

        cfg_dir = os.path.join(blender_root, ver_folder, "config")
        os.makedirs(cfg_dir, exist_ok=True)
        return os.path.join(cfg_dir, "dusk2moon_addon_config.json")

    def on_blender_setup(self):
        cfg_path = self._get_blender_addon_config_path()
        addon_cfg = {"wszst": "", "superbmd": ""}
        if cfg_path and os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    addon_cfg.update(loaded)
            except Exception:
                pass

        win = tk.Toplevel(self)
        win.title(self.t("setup_title"))
        win.geometry("760x390")
        win.configure(bg=self.colors["bg_panel"])
        win.transient(self)
        win.grab_set()

        tk.Label(
            win,
            text=self.t("setup_sec1"),
            bg=self.colors["bg_panel"], fg=self.colors["text"],
            font=("Segoe UI", 9, "bold"), anchor="w"
        ).grid(row=0, column=0, columnspan=3, padx=14, pady=(12, 8), sticky="w")

        entries = {}

        def browse_exe(key, ent_widget):
            chosen = filedialog.askopenfilename(
                title=f"{key} auswählen",
                filetypes=[("Ausführbare Dateien", "*.exe"), ("Alle Dateien", "*.*")]
            )
            if chosen:
                ent_widget.delete(0, "end")
                ent_widget.insert(0, os.path.normpath(chosen))

        tool_rows = [
            ("wszst", "wszst.exe"),
            ("superbmd", "SuperBMD.exe"),
        ]
        for idx, (key, label_txt) in enumerate(tool_rows, start=1):
            tk.Label(
                win, text=label_txt, width=14, anchor="w",
                bg=self.colors["bg_panel"], fg=self.colors["text"], font=("Segoe UI", 9)
            ).grid(row=idx, column=0, padx=14, pady=6)
            ent = tk.Entry(
                win, width=60,
                bg=self.colors["bg_elevated"], fg=self.colors["text"],
                insertbackground="#FFFFFF", relief="flat", font=("Segoe UI", 9)
            )
            ent.insert(0, addon_cfg.get(key, ""))
            ent.grid(row=idx, column=1, padx=4, pady=6, ipady=3)
            self._make_flat_button(
                win, self.t("btn_browse"),
                command=lambda k=label_txt, e=ent: browse_exe(k, e)
            ).grid(row=idx, column=2, padx=10, pady=6)
            entries[key] = ent

        def save_addon_cfg():
            target_cfg = self._get_blender_addon_config_path()
            if not target_cfg:
                messagebox.showwarning(
                    "Blender-Pfad fehlt",
                    "Bitte trage zuerst unter 'Einstellungen' den Pfad zur blender.exe ein."
                )
                return
            data = {
                "wszst": entries["wszst"].get().strip(),
                "superbmd": entries["superbmd"].get().strip(),
            }
            try:
                with open(target_cfg, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=4, ensure_ascii=False)
                self.workspace_text.insert("end", f"\n[OK] Blender-Addon-Config gespeichert:\n     {target_cfg}\n")
                win.destroy()
            except Exception as exc:
                messagebox.showerror("Fehler", f"Addon-Config konnte nicht gespeichert werden:\n{exc}")

        self._make_flat_button(
            win, "Addon-Pfade speichern", command=save_addon_cfg, primary=True
        ).grid(row=3, column=1, sticky="e", pady=(6, 14))

        # Abschnitt 2: Setup & Download-Buttons
        tk.Frame(win, bg=self.colors["border"], height=1).grid(
            row=4, column=0, columnspan=3, sticky="ew", padx=14, pady=6
        )
        tk.Label(
            win,
            text=self.t("setup_sec2"),
            bg=self.colors["bg_panel"], fg=self.colors["text"],
            font=("Segoe UI", 9, "bold"), anchor="w"
        ).grid(row=5, column=0, columnspan=3, padx=14, pady=(8, 8), sticky="w")

        btn_bar = tk.Frame(win, bg=self.colors["bg_panel"])
        btn_bar.grid(row=6, column=0, columnspan=3, padx=14, pady=4, sticky="w")

        def install_gclib_in_blender():
            py_exe = self._get_blender_python_exe()
            if not py_exe:
                messagebox.showwarning(
                    "Blender-Python nicht gefunden",
                    "Bitte prüfe unter 'Einstellungen', ob der Pfad zur blender.exe korrekt gesetzt ist."
                )
                return
            self.workspace_text.insert("end", f"\n[SETUP] Installiere gclib in Blender ({py_exe})...\n")

            def worker():
                try:
                    res = subprocess.run(
                        [py_exe, "-m", "pip", "install", "--upgrade", "gclib @ git+https://github.com"],
                        capture_output=True, text=True
                    )
                    if res.returncode == 0:
                        self.after(0, lambda: self.workspace_text.insert("end", "[OK] gclib erfolgreich in Blender installiert!\n"))
                    else:
                        err = res.stderr.strip() or res.stdout.strip()
                        self.after(0, lambda m=err: messagebox.showerror("Installation fehlgeschlagen", f"pip Fehler:\n{m}"))
                except Exception as exc:
                    err = str(exc)
                    self.after(0, lambda m=err: messagebox.showerror("Fehler", f"Installation fehlgeschlagen:\n{m}"))

            threading.Thread(target=worker, daemon=True).start()

        self._make_flat_button(
            btn_bar, self.t("btn_install_gclib"), install_gclib_in_blender, primary=True
        ).pack(side="left", padx=(0, 8))


        self._make_flat_button(
            btn_bar, "🌐 Wiimm's SZS Tools (wszst)",
            lambda: webbrowser.open("https://wiimm.de")
        ).pack(side="left", padx=8)

        self._make_flat_button(
            btn_bar, "🌐 SuperBMD Releases",
            lambda: webbrowser.open("https://github.com/RenolY2/SuperBMD")
        ).pack(side="left", padx=8)

    def on_debugging(self):
        dusk_exe = self.paths.get("Dusklight", "").strip()
        base_dir = dusk_exe if os.path.isdir(dusk_exe) else os.path.dirname(dusk_exe)
        log_dir = os.path.join(base_dir, "logs") if base_dir else ""
        if log_dir and os.path.exists(log_dir):
            logs = sorted([os.path.join(log_dir, f) for f in os.listdir(log_dir) if f.endswith(".log")], key=os.path.getmtime)
            if logs:
                with open(logs[-1], "r", encoding="utf-8", errors="replace") as lf:
                    content = lf.read()
                self.workspace_text.delete("1.0", "end")
                self.workspace_text.insert("end", f"=== Letztes Dusklight-Log: {logs[-1]} ===\n\n{content}")
                return
        self.workspace_text.insert("end", "\n[DEBUG] Kein Dusklight-Log-Ordner gefunden.\n")
        self.switch_workspace_tab("console")
        
    def on_help(self):
        messagebox.showinfo(self.t("help_title"), self.t("help_body"))

    def on_settings(self, first_setup=False):
        win = tk.Toplevel(self)
        win.title(self.t("settings_first_setup") if first_setup else self.t("settings_title"))
        win.geometry("760x450" if first_setup else "760x420")
        win.configure(bg=self.colors["bg_panel"])
        win.transient(self)
        win.grab_set()

        start_row = 0
        if first_setup:
            tk.Label(
                win,
                text=self.t("settings_first_hint"),
                bg=self.colors["bg_panel"], fg=self.colors["warning"],
                font=("Segoe UI", 9, "bold"), anchor="w"
            ).grid(row=0, column=0, columnspan=3, padx=12, pady=(12, 6), sticky="w")
            start_row = 1

        entries = {}

        def browse(k, ent_widget):
            if k in ("Original", "Import", "Mod"):
                chosen = filedialog.askdirectory(title=f"{k} auswählen")
            else:
                chosen = filedialog.askopenfilename(
                    title=f"{k} auswählen",
                    filetypes=[("Ausführbare Dateien", "*.exe"), ("Alle Dateien", "*.*")]
                )
            if chosen:
                ent_widget.delete(0, "end")
                ent_widget.insert(0, os.path.normpath(chosen))

        path_keys = ["Original", "Import", "Mod", "Dusklight", "Blender", "SoundTool"]
        for idx, key in enumerate(path_keys, start=start_row):
            tk.Label(
                win, text=key, width=14, anchor="w",
                bg=self.colors["bg_panel"], fg=self.colors["text"], font=("Segoe UI", 9)
            ).grid(row=idx, column=0, padx=12, pady=6)

            ent = tk.Entry(
                win, width=60,
                bg=self.colors["bg_elevated"], fg=self.colors["text"],
                insertbackground="#FFFFFF", relief="flat", font=("Segoe UI", 9)
            )
            ent.insert(0, self.paths.get(key, ""))
            ent.grid(row=idx, column=1, padx=4, pady=6, ipady=3)

            self._make_flat_button(
                win, self.t("btn_browse"),
                command=lambda k=key, e=ent: browse(k, e)
            ).grid(row=idx, column=2, padx=10, pady=6)
            entries[key] = ent

        # Mod-Zielordner (Lokal vs. %APPDATA%)
        target_row = start_row + len(path_keys)
        tk.Label(
            win, text=self.t("lbl_mod_target"), width=14, anchor="w",
            bg=self.colors["bg_panel"], fg=self.colors["text"], font=("Segoe UI", 9)
        ).grid(row=target_row, column=0, padx=12, pady=6)

        target_labels = {
            "local": self.t("target_local"),
            "appdata": self.t("target_appdata")
        }
        reverse_labels = {v: k for k, v in target_labels.items()}
        current_label = target_labels.get(self.paths.get("ModTarget", "local"), target_labels["local"])
        target_var = tk.StringVar(value=current_label)
        target_combo = ttk.Combobox(
            win, textvariable=target_var,
            values=list(target_labels.values()), state="readonly", width=57
        )
        target_combo.grid(row=target_row, column=1, padx=4, pady=6, sticky="w")

        # Sprachauswahl (erkennt automatisch alle Ordner in studio/locales/)
        lang_row = target_row + 1
        tk.Label(
            win, text=self.t("lbl_language"), width=14, anchor="w",
            bg=self.colors["bg_panel"], fg=self.colors["text"], font=("Segoe UI", 9)
        ).grid(row=lang_row, column=0, padx=12, pady=6)

        avail_langs = get_available_languages()
        current_lang = self.paths.get("Language", "de")
        if current_lang not in avail_langs:
            current_lang = next(iter(avail_langs))
        lang_var = tk.StringVar(value=current_lang)
        lang_combo = ttk.Combobox(
            win, textvariable=lang_var,
            values=avail_langs, state="readonly", width=18
        )
        lang_combo.grid(row=lang_row, column=1, padx=4, pady=6, sticky="w")

        def save():
            for k, e in entries.items():
                self.paths[k] = e.get().strip()
            self.paths["ModTarget"] = reverse_labels.get(target_var.get(), "local")
            new_lang = lang_var.get().strip() or "de"
            self.paths["Language"] = new_lang
            self.tp_db = load_tp_database(new_lang)
            self.ui_strings = load_ui_strings(new_lang)
            self.save_config()

            if hasattr(self, "lang_mb"):
                self.lang_mb.configure(text=f"🌐 {new_lang.upper()} ▾")
            self._apply_ui_language()
            self.switch_tree_tab(self.active_tab.get())
            self._update_status_bar()
            self.log("log_settings_saved", lang=new_lang.upper())
            win.destroy()

        self._make_flat_button(
            win, self.t("btn_save_simple"), command=save, primary=True
        ).grid(row=lang_row + 1, column=1, sticky="e", pady=14)

if __name__ == "__main__":
    app = Dusk2MoonStudio()
    app.mainloop()
