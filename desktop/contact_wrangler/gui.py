"""The Windows app window (Tkinter, which ships with Python)."""
from __future__ import annotations

import queue
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import core, pipeline

COUNTRIES = ["US", "CA", "GB", "AU", "NZ", "IE", "IN", "DE", "FR", "ES", "IT", "NL", "MX", "BR", "ZA", "SG", "PH"]


def _resource(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / name


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Contact Wrangler")
        self.geometry("760x640")
        self.minsize(640, 560)
        try:
            self.iconbitmap(str(_resource("app.ico")))
        except Exception:
            pass
        self.files: list[str] = []
        self.q: queue.Queue = queue.Queue()
        self.result: dict | None = None
        docs = Path.home() / "Documents"
        default_out = (docs if docs.exists() else Path.home()) / f"Contact Wrangler {datetime.now():%Y-%m-%d %H%M}"
        self.out_var = tk.StringVar(value=str(default_out))
        self.region = tk.StringVar(value="US")
        self.national = tk.BooleanVar(value=False)
        self.download = tk.BooleanVar(value=True)
        self.fix_case = tk.BooleanVar(value=True)
        self.same_name = tk.BooleanVar(value=True)
        self.sep_empty = tk.BooleanVar(value=True)
        self._build()
        self.after(100, self._poll)

    def _build(self):
        pad = {"padx": 14, "pady": (10, 2)}
        style = ttk.Style(self)
        style.configure("H.TLabel", font=("Segoe UI", 12, "bold"))
        style.configure("Big.TButton", font=("Segoe UI", 11, "bold"), padding=8)

        ttk.Label(self, text="1. Add your exported contact files (.vcf)", style="H.TLabel").pack(anchor="w", **pad)
        box = ttk.Frame(self)
        box.pack(fill="x", padx=14)
        self.listbox = tk.Listbox(box, height=5)
        self.listbox.pack(side="left", fill="x", expand=True)
        btns = ttk.Frame(box)
        btns.pack(side="left", padx=(8, 0))
        ttk.Button(btns, text="Add files…", command=self.add_files).pack(fill="x")
        ttk.Button(btns, text="Add folder…", command=self.add_folder).pack(fill="x", pady=4)
        ttk.Button(btns, text="Remove", command=self.remove).pack(fill="x")

        ttk.Label(self, text="2. Options", style="H.TLabel").pack(anchor="w", **pad)
        opt = ttk.Frame(self)
        opt.pack(fill="x", padx=14)
        ttk.Label(opt, text="Your country (for numbers without +code):").grid(row=0, column=0, sticky="w")
        ttk.Combobox(opt, textvariable=self.region, values=COUNTRIES, width=6).grid(row=0, column=1, sticky="w", padx=6)
        checks = [
            (self.download, "Download profile photos that Google only links to (needs internet)"),
            (self.same_name, "Merge contacts with exactly the same full name"),
            (self.fix_case, "Fix names typed in ALL CAPS or all lower case"),
            (self.sep_empty, "Set aside contacts with no phone, email or address (saved to a separate file)"),
            (self.national, "Write phone numbers without the +country code (only if all your contacts are in one country)"),
        ]
        for i, (var, text) in enumerate(checks, start=1):
            ttk.Checkbutton(opt, text=text, variable=var).grid(row=i, column=0, columnspan=3, sticky="w", pady=1)

        ttk.Label(self, text="3. Where to save the results", style="H.TLabel").pack(anchor="w", **pad)
        row = ttk.Frame(self)
        row.pack(fill="x", padx=14)
        ttk.Entry(row, textvariable=self.out_var).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Browse…", command=self.browse).pack(side="left", padx=(8, 0))

        act = ttk.Frame(self)
        act.pack(fill="x", padx=14, pady=(14, 4))
        self.run_btn = ttk.Button(act, text="Clean up my contacts", style="Big.TButton", command=self.start)
        self.run_btn.pack(side="left")
        self.report_btn = ttk.Button(act, text="Open report", command=self.open_report, state="disabled")
        self.report_btn.pack(side="left", padx=8)
        self.folder_btn = ttk.Button(act, text="Open folder", command=self.open_folder, state="disabled")
        self.folder_btn.pack(side="left")
        self.bar = ttk.Progressbar(self, mode="indeterminate")
        self.bar.pack(fill="x", padx=14, pady=4)
        self.log = tk.Text(self, height=8, wrap="word", state="disabled", relief="flat", background="#f4f4f6")
        self.log.pack(fill="both", expand=True, padx=14, pady=(2, 14))
        self._log("Your contacts stay on this computer. Nothing is uploaded, and your original files are never changed.")

    # ---- actions
    def add_files(self):
        for f in filedialog.askopenfilenames(title="Choose exported contact files",
                                             filetypes=[("Contact files", "*.vcf *.vcard"), ("All files", "*.*")]):
            if f not in self.files:
                self.files.append(f)
                self.listbox.insert("end", f)

    def add_folder(self):
        d = filedialog.askdirectory(title="Choose a folder (e.g. an unzipped Google Takeout)")
        if d and d not in self.files:
            self.files.append(d)
            self.listbox.insert("end", d + "  (folder)")

    def remove(self):
        for i in reversed(self.listbox.curselection()):
            self.listbox.delete(i)
            del self.files[i]

    def browse(self):
        d = filedialog.askdirectory(title="Choose where to save the results")
        if d:
            self.out_var.set(d)

    def start(self):
        if not self.files:
            messagebox.showinfo("Contact Wrangler", "Add your exported .vcf files first.")
            return
        opts = core.Options(region=self.region.get().strip().upper() or "US",
                            phone_style="national" if self.national.get() else "international",
                            fix_case=self.fix_case.get(), merge_same_name=self.same_name.get(),
                            separate_empty=self.sep_empty.get())
        self.run_btn.config(state="disabled")
        self.bar.start(12)
        threading.Thread(target=self._work, args=(list(self.files), self.out_var.get(), opts, self.download.get()),
                         daemon=True).start()

    def _work(self, files, out, opts, download):
        try:
            res = pipeline.run(files, out, opts, download, progress=lambda m: self.q.put(("log", m)))
            self.q.put(("done", res))
        except Exception as e:
            self.q.put(("error", f"{e}\n\n{traceback.format_exc(limit=3)}"))

    def _poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self._log(val)
                elif kind == "done":
                    self.result = val
                    self._finish()
                    self._log("Open the report to review everything before importing.")
                    self.open_report()
                else:
                    self._finish()
                    self._log("Something went wrong: " + val)
                    messagebox.showerror("Contact Wrangler", val.split("\n")[0])
        except queue.Empty:
            pass
        self.after(100, self._poll)

    def _finish(self):
        self.bar.stop()
        self.run_btn.config(state="normal")
        if self.result:
            self.report_btn.config(state="normal")
            self.folder_btn.config(state="normal")

    def _log(self, msg: str):
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def open_report(self):
        if self.result:
            pipeline.open_path(self.result["report"])

    def open_folder(self):
        if self.result:
            pipeline.open_path(str(Path(self.result["report"]).parent))


def main():
    App().mainloop()
