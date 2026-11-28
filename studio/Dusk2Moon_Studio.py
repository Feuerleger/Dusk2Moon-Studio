import os
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox


class Dusk2MoonStudio(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Dusk2Moon Modding Studio")
        self.geometry("1280x760")
        self.configure(bg="#F2F2F2")

        # Standardpfade (über Einstellungen anpassbar)
        self.paths = {
            "Original": r"G:\mod_creation\dusk\original_GCfiles",
            "Import": r"G:\mod_creation\Test_Blender_Export_TP",
            "Mod": r"G:\dusk\mods",
            "Blender": r"F:\Spiele von Steam\steamapps\common\Blender\5.3\blender.exe",
            "Dusklight": r"G:\dusk\dusklight.exe",
            "SoundTool": "",
        }
        self.active_tab = tk.StringVar(value="Original")

        self._build_topbar()
        self._build_main_area()
        self.switch_tree_tab("Original")

    def _build_topbar(self):
        topbar = tk.Frame(self, bg="#E6E6E6", height=42, bd=1, relief="raised")
        topbar.pack(side="top", fill="x")

        # Linke Menüs: Neu, Bearbeiten, Einstellungen, Debugging
        menus = [
            ("Neu", self.on_new_project),
            ("Bearbeiten", self.on_edit),
            ("Einstellungen", self.on_settings),
            ("Debugging", self.on_debugging),
        ]
        for label, cmd in menus:
            tk.Button(
                topbar, text=label, command=cmd,
                bg="#E6E6E6", relief="flat", padx=10, pady=6, font=("Segoe UI", 9, "bold")
            ).pack(side="left", padx=2)

        ttk.Separator(topbar, orient="vertical").pack(side="left", fill="y", padx=6, pady=4)

        # Tool-Buttons wie in der Skizze
        actions = [
            ("Mod in Dusklight importieren und testen", self.launch_dusklight),
            ("Arc/Model in Blender laden", self.launch_blender),
            ("Sound arc in Soundprogramm laden", self.launch_sound_tool),
        ]
        for label, cmd in actions:
            tk.Button(
                topbar, text=label, command=cmd,
                bg="#D9E2F3", activebackground="#B4C6E7",
                relief="groove", padx=10, pady=5, font=("Segoe UI", 9)
            ).pack(side="left", padx=4, pady=3)

        # Rechts: Schließen (X) & Hilfedatei
        tk.Button(
            topbar, text="X", command=self.destroy,
            bg="#E81123", fg="white", relief="flat", width=3, font=("Segoe UI", 9, "bold")
        ).pack(side="right", padx=4, pady=4)

        tk.Button(
            topbar, text="Hilfedatei", command=self.on_help,
            bg="#E6E6E6", relief="flat", padx=10, pady=6, font=("Segoe UI", 9)
        ).pack(side="right", padx=4)

    def _build_main_area(self):
        container = tk.Frame(self, bg="white")
        container.pack(side="top", fill="both", expand=True)

        # 1. Linker Explorer-Bereich (lila Akzent-Header wie in der Skizze)
        left_panel = tk.Frame(container, width=280, bg="#6C5CE7")
        left_panel.pack(side="left", fill="y")
        left_panel.pack_propagate(False)

        header = tk.Label(
            left_panel, text="Ordnerstruktur\nWie Windows Explorer",
            bg="#6C5CE7", fg="white", justify="left", anchor="w",
            padx=10, pady=8, font=("Segoe UI", 10, "bold")
        )
        header.pack(side="top", fill="x")

        tree_frame = tk.Frame(left_panel, bg="white")
        tree_frame.pack(side="top", fill="both", expand=True, padx=4, pady=(0, 4))

        self.tree = ttk.Treeview(tree_frame, show="tree")
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewOpen>>", self._on_tree_expand)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)

        # 2. Vertikale Tab-Leiste (Original | Import | Mod) wie in der Skizze
        tab_strip = tk.Frame(container, width=28, bg="#F8A5A5")
        tab_strip.pack(side="left", fill="y")
        tab_strip.pack_propagate(False)

        self.tab_buttons = {}
        for tab_name in ("Original", "Import", "Mod"):
            vert_text = "\n".join(tab_name)
            btn = tk.Button(
                tab_strip, text=vert_text,
                command=lambda t=tab_name: self.switch_tree_tab(t),
                bg="#F8A5A5", fg="#1E1E1E", relief="groove",
                font=("Segoe UI", 8, "bold"), pady=6
            )
            btn.pack(side="top", fill="x", pady=2)
            self.tab_buttons[tab_name] = btn

        # 3. Rechter Haupt-Arbeitsbereich (Workspace + Log-Konsole)
        workspace = tk.Frame(container, bg="white")
        workspace.pack(side="left", fill="both", expand=True)

        self.info_label = tk.Label(
            workspace, text="Bereit. Wähle links eine Datei aus oder starte ein Tool.",
            bg="#F9F9F9", anchor="w", padx=12, pady=8, font=("Segoe UI", 10)
        )
        self.info_label.pack(side="top", fill="x")

        self.workspace_text = tk.Text(
            workspace, bg="white", fg="#1E1E1E", font=("Consolas", 10), bd=0, padx=12, pady=10
        )
        self.workspace_text.pack(side="top", fill="both", expand=True)
    def switch_tree_tab(self, tab_name):
        self.active_tab.set(tab_name)
        for name, btn in self.tab_buttons.items():
            btn.configure(bg="#E17055" if name == tab_name else "#F8A5A5",
                          fg="white" if name == tab_name else "#1E1E1E")
        self.populate_tree(self.paths.get(tab_name, ""))

    def populate_tree(self, root_path):
        self.tree.delete(*self.tree.get_children())
        if not root_path or not os.path.exists(root_path):
            self.tree.insert("", "end", text=f"[Pfad nicht gefunden: {root_path}]")
            return
        root_node = self.tree.insert("", "end", text=os.path.basename(root_path) or root_path, open=True, values=[root_path])
        self._insert_children(root_node, root_path)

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
        if len(children) == 1 and self.tree.item(children[0], "text") == "...":
            self.tree.delete(children[0])
            self._insert_children(node, vals[0])

    def _on_tree_select(self, _event):
        node = self.tree.focus()
        vals = self.tree.item(node, "values")
        if vals:
            sel_path = vals[0]
            self.info_label.configure(text=f"Ausgewählt [{self.active_tab.get()}]: {sel_path}")
            if os.path.isfile(sel_path):
                size_kb = os.path.getsize(sel_path) / 1024
                self.workspace_text.delete("1.0", "end")
                self.workspace_text.insert("end", f"Datei: {sel_path}\nGröße: {size_kb:.2f} KB\n")

    def get_selected_path(self):
        node = self.tree.focus()
        vals = self.tree.item(node, "values")
        return vals[0] if vals else ""

    def launch_blender(self):
        sel = self.get_selected_path()
        blender_exe = self.paths["Blender"]
        if not os.path.exists(blender_exe):
            messagebox.showwarning("Blender fehlt", f"Blender nicht gefunden unter:\n{blender_exe}")
            return
        subprocess.Popen([blender_exe])
        self.workspace_text.insert("end", f"\n[START] Blender gestartet (Auswahl: {sel})\n")

    def launch_dusklight(self):
        dusk_exe = self.paths["Dusklight"]
        if not os.path.exists(dusk_exe):
            messagebox.showwarning("Dusklight fehlt", f"Dusklight nicht gefunden unter:\n{dusk_exe}")
            return
        subprocess.Popen([dusk_exe], cwd=os.path.dirname(dusk_exe))
        self.workspace_text.insert("end", "\n[START] Dusklight zum Testen gestartet.\n")

    def launch_sound_tool(self):
        sel = self.get_selected_path()
        self.workspace_text.insert("end", f"\n[INFO] Sound-Tool Aufruf für: {sel}\n")

    def on_new_project(self):
        folder = filedialog.askdirectory(title="Neuen Mod-Projektordner wählen")
        if folder:
            self.paths["Mod"] = folder
            self.switch_tree_tab("Mod")

    def on_edit(self):
        self.workspace_text.insert("end", "\n[INFO] Bearbeiten-Modus aktiv.\n")

    def on_settings(self):
        win = tk.Toplevel(self)
        win.title("Einstellungen – Tool- & Ordnerpfade")
        win.geometry("620x280")
        entries = {}
        for row, (key, val) in enumerate(self.paths.items()):
            tk.Label(win, text=key, width=14, anchor="w").grid(row=row, column=0, padx=10, pady=6)
            ent = tk.Entry(win, width=55)
            ent.insert(0, val)
            ent.grid(row=row, column=1, padx=4, pady=6)
            entries[key] = ent

        def save():
            for k, e in entries.items():
                self.paths[k] = e.get().strip()
            self.switch_tree_tab(self.active_tab.get())
            win.destroy()

        tk.Button(win, text="Speichern", command=save, bg="#6C5CE7", fg="white", padx=16).grid(row=len(self.paths), column=1, sticky="e", pady=12)

    def on_debugging(self):
        log_dir = os.path.join(os.path.dirname(self.paths["Dusklight"]), "logs")
        if os.path.exists(log_dir):
            logs = sorted([os.path.join(log_dir, f) for f in os.listdir(log_dir) if f.endswith(".log")], key=os.path.getmtime)
            if logs:
                with open(logs[-1], "r", encoding="utf-8", errors="replace") as lf:
                    content = lf.read()
                self.workspace_text.delete("1.0", "end")
                self.workspace_text.insert("end", f"=== Letztes Dusklight-Log: {logs[-1]} ===\n\n{content}")
                return
        self.workspace_text.insert("end", "\n[DEBUG] Kein Dusklight-Log-Ordner gefunden.\n")

    def on_help(self):
        messagebox.showinfo("Hilfedatei", "Dusk2Moon Modding Studio\n\n1. Links zwischen Original, Import und Mod wechseln.\n2. Datei auswählen und direkt in Blender, Dusklight oder dem Sound-Tool öffnen.")


if __name__ == "__main__":
    app = Dusk2MoonStudio()
    app.mainloop()
