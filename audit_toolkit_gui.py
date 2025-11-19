import os, sys, io, json, importlib
import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox
from pathlib import Path

SETTINGS_FILE = "settings.json"

# ---------- Settings Helpers ----------
def load_settings():
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"recipe": "", "transcript": "", "audits": ""}

def save_settings(settings):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)

# ---------- GUI ----------
class AuditToolkitGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Audit Toolkit GUI")
        self.geometry("820x680")
        self.settings = load_settings()
        self._build_ui()
        self._redirect_stdout()

    # redirect print() output to text widget
    def _redirect_stdout(self):
        class StdoutRedirect(io.StringIO):
            def write(inner, s):
                if s.strip():
                    self.console.insert(tk.END, s)
                    self.console.see(tk.END)
        sys.stdout = StdoutRedirect()

    def _build_ui(self):
        frame = tk.Frame(self)
        frame.pack(padx=10, pady=10, fill=tk.BOTH, expand=True)

        # --- File Inputs ---
        tk.Label(frame, text="Recipe JSON:").grid(row=0, column=0, sticky="w")
        self.recipe_var = tk.StringVar(value=self.settings.get("recipe", ""))
        tk.Entry(frame, textvariable=self.recipe_var, width=60).grid(row=0, column=1, padx=5)
        tk.Button(frame, text="Browse", command=self._browse_recipe).grid(row=0, column=2, padx=5)

        tk.Label(frame, text="Transcript JSON:").grid(row=1, column=0, sticky="w")
        self.transcript_var = tk.StringVar(value=self.settings.get("transcript", ""))
        tk.Entry(frame, textvariable=self.transcript_var, width=60).grid(row=1, column=1, padx=5)
        tk.Button(frame, text="Browse", command=self._browse_transcript).grid(row=1, column=2, padx=5)

        tk.Label(frame, text="Audits Folder:").grid(row=2, column=0, sticky="w")
        self.audits_var = tk.StringVar(value=self.settings.get("audits", ""))
        tk.Entry(frame, textvariable=self.audits_var, width=60).grid(row=2, column=1, padx=5)
        tk.Button(frame, text="Browse", command=self._browse_audits).grid(row=2, column=2, padx=5)

        # --- Buttons Row ---
        self.btn_gen = tk.Button(frame, text="🧾 Generate Audits", width=25, command=self.run_generate_audits)
        self.btn_gen.grid(row=3, column=0, pady=(15, 2))
        self.status_gen = tk.Label(frame, text="", fg="gray")
        self.status_gen.grid(row=4, column=0, pady=(0, 10))

        self.btn_collect = tk.Button(frame, text="🧩 Collect Labels", width=25, command=self.run_collect_labels)
        self.btn_collect.grid(row=3, column=1, pady=(15, 2))
        self.status_collect = tk.Label(frame, text="", fg="gray")
        self.status_collect.grid(row=4, column=1, pady=(0, 10))

        self.btn_score = tk.Button(frame, text="📊 Score Clips", width=25, command=self.run_score_clips)
        self.btn_score.grid(row=3, column=2, pady=(15, 2))
        self.status_score = tk.Label(frame, text="", fg="gray")
        self.status_score.grid(row=4, column=2, pady=(0, 10))

        # --- Console Output ---
        tk.Label(frame, text="Console Output:").grid(row=5, column=0, sticky="w", pady=(10, 0))
        self.console = scrolledtext.ScrolledText(frame, wrap=tk.WORD, height=22, font=("Consolas", 10))
        self.console.grid(row=6, column=0, columnspan=3, sticky="nsew", pady=5)
        frame.rowconfigure(6, weight=1)
        frame.columnconfigure(1, weight=1)

        # --- Save settings on close ---
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _browse_recipe(self):
        f = filedialog.askopenfilename(filetypes=[("JSON files", "*.json")])
        if f:
            self.recipe_var.set(f)

    def _browse_transcript(self):
        f = filedialog.askopenfilename(filetypes=[("JSON files", "*.json")])
        if f:
            self.transcript_var.set(f)

    def _browse_audits(self):
        d = filedialog.askdirectory()
        if d:
            self.audits_var.set(d)

    def _on_close(self):
        self.settings["recipe"] = self.recipe_var.get()
        self.settings["transcript"] = self.transcript_var.get()
        self.settings["audits"] = self.audits_var.get()
        save_settings(self.settings)
        self.destroy()

    # ---------- ACTIONS ----------
    def run_generate_audits(self):
        recipe = self.recipe_var.get().strip()
        transcript = self.transcript_var.get().strip()
        if not (os.path.exists(recipe) and os.path.exists(transcript)):
            messagebox.showerror("Missing files", "Please select valid Recipe and Transcript JSONs.")
            return
        self.status_gen.config(text="⚙️ Running...", fg="orange")
        self.update()
        try:
            mod = importlib.import_module("generate_audit_files")
            if hasattr(mod, "make_audit"):
                mod.make_audit(recipe, transcript)
                self.status_gen.config(text="✅ Done", fg="green")
            else:
                raise ImportError("Function make_audit() not found.")
        except Exception as e:
            print(f"❌ Error: {e}")
            self.status_gen.config(text="❌ Error", fg="red")

    def run_collect_labels(self):
        audits_dir = self.audits_var.get().strip()
        if not os.path.isdir(audits_dir):
            messagebox.showerror("Invalid folder", "Please select a valid audits folder.")
            return
        self.status_collect.config(text="⚙️ Running...", fg="orange")
        self.update()
        try:
            mod = importlib.import_module("collect_labels")
            # Dynamically set audit folder before running
            setattr(mod, "AUDIT_DIR", Path(audits_dir))
            if hasattr(mod, "collect_labels"):
                mod.collect_labels()
                self.status_collect.config(text="✅ Done", fg="green")
            else:
                raise ImportError("Function collect_labels() not found.")
        except Exception as e:
            print(f"❌ Error: {e}")
            self.status_collect.config(text="❌ Error", fg="red")

    def run_score_clips(self):
        audits_dir = self.audits_var.get().strip()
        if not os.path.isdir(audits_dir):
            messagebox.showerror("Invalid folder", "Please select a valid audits folder.")
            return
        self.status_score.config(text="⚙️ Running...", fg="orange")
        self.update()
        try:
            mod = importlib.import_module("score_new_clips")
            # Dynamically set audit folder before running
            setattr(mod, "AUDIT_DIR", Path(audits_dir))
            if hasattr(mod, "collect_labels"):
                mod.collect_labels()
                self.status_score.config(text="✅ Done", fg="green")
            else:
                raise ImportError("Function collect_labels() not found in score_new_clips.")
        except Exception as e:
            print(f"❌ Error: {e}")
            self.status_score.config(text="❌ Error", fg="red")

# ---------- MAIN ----------
if __name__ == "__main__":
    app = AuditToolkitGUI()
    app.mainloop()
