"""Windows desktop window for common-cut.

Pick DXF files (or drop them on the .exe icon), press RUN.
Each sheet is saved next to the original as "<name> COMMON CUT.dxf".
"""
from __future__ import annotations

import os
import sys
import threading
import traceback

SUFFIX = " COMMON CUT"


def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.getcwd()


def load_config():
    from .config import Config
    p = os.path.join(app_dir(), "commoncut_config.json")
    return Config.load(p if os.path.exists(p) else None), (p if os.path.exists(p) else None)


def run_files(files, thickness=None, kerf=None, force=False, preview=False, out_dir=None, log=print):
    """Process files; each output goes next to its input unless out_dir is set."""
    from .process import process_sheet, write_report
    cfg, cfg_path = load_config()
    log(f"Settings: {cfg_path or 'built-in defaults (put commoncut_config.json next to the exe to change)'}")
    rows = []
    for f in files:
        name = os.path.basename(f)
        target = out_dir or os.path.dirname(os.path.abspath(f))
        try:
            r = process_sheet(f, cfg, target, thickness, kerf, force, preview, SUFFIX)
            rows.append(r)
            log(f"\n{name}\n  {r['thickness_mm']} mm, kerf {r['kerf_mm']} mm, common cut {r['common_cut']}"
                f"\n  {r['parts']} parts, {r['common_lines']} common lines ({r['common_length_mm']:.0f} mm)"
                f"\n  cut length {r['cut_length_before_mm']:.0f} -> {r['cut_length_after_mm']:.0f} mm"
                f" (saved {r['cut_saved_pct']}%), pierces {r['pierces_before']} -> {r['pierces_after_est']}"
                f"\n  saved: {r['output_dxf']}")
            for w in filter(None, r["warnings"].split(" | ")):
                log("  ! " + w)
        except Exception as ex:
            rows.append({"sheet": name, "warnings": f"FAILED: {ex}"})
            log(f"\n{name}\n  FAILED: {ex}")
    if rows:
        rep_dir = out_dir or os.path.dirname(os.path.abspath(files[0]))
        rep = os.path.join(rep_dir, "COMMON CUT report.xlsx")
        try:
            write_report(rows, rep)
            log(f"\nReport: {rep}")
        except PermissionError:
            log(f"\nReport not saved: close '{rep}' in Excel and run again.")
    return rows


def main():
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext

    root = tk.Tk()
    root.title("Common Cut - plasma DXF")
    root.geometry("760x560")
    files: list = [a for a in sys.argv[1:] if a.lower().endswith(".dxf")]

    top = tk.Frame(root, padx=8, pady=6)
    top.pack(fill="x")
    lb = tk.Listbox(top, height=7, selectmode="extended")
    lb.pack(side="left", fill="both", expand=True)
    btns = tk.Frame(top, padx=6)
    btns.pack(side="right", fill="y")

    def refresh():
        lb.delete(0, "end")
        for f in files:
            lb.insert("end", f)

    def add():
        for f in filedialog.askopenfilenames(title="Select nested sheet DXF files",
                                             filetypes=[("DXF files", "*.dxf"), ("All files", "*.*")]):
            if f not in files:
                files.append(f)
        refresh()

    def remove():
        for i in reversed(lb.curselection()):
            files.pop(i)
        refresh()

    tk.Button(btns, text="Import DXF...", width=16, command=add).pack(pady=2)
    tk.Button(btns, text="Remove selected", width=16, command=remove).pack(pady=2)
    tk.Button(btns, text="Clear", width=16, command=lambda: (files.clear(), refresh())).pack(pady=2)

    opt = tk.Frame(root, padx=8)
    opt.pack(fill="x")
    tk.Label(opt, text="Thickness mm (empty = read from file name):").grid(row=0, column=0, sticky="w")
    thk = tk.Entry(opt, width=8)
    thk.grid(row=0, column=1, sticky="w")
    tk.Label(opt, text="   Kerf mm (empty = from settings):").grid(row=0, column=2, sticky="w")
    krf = tk.Entry(opt, width=8)
    krf.grid(row=0, column=3, sticky="w")
    force = tk.BooleanVar(value=False)
    prev = tk.BooleanVar(value=True)
    tk.Checkbutton(opt, text="Common cut also on thick plate (15-20 mm)", variable=force).grid(
        row=1, column=0, columnspan=2, sticky="w")
    tk.Checkbutton(opt, text="Save PNG preview", variable=prev).grid(row=1, column=2, columnspan=2, sticky="w")

    log = scrolledtext.ScrolledText(root, height=18, font=("Consolas", 9))
    log.pack(fill="both", expand=True, padx=8, pady=6)

    def write(msg):
        root.after(0, lambda: (log.insert("end", msg + "\n"), log.see("end")))

    run_btn = tk.Button(root, text="RUN COMMON CUT", bg="#c62828", fg="white",
                        font=("Segoe UI", 11, "bold"), height=1)
    run_btn.pack(fill="x", padx=8, pady=(0, 8))

    def num(e):
        s = e.get().strip().replace(",", ".")
        return float(s) if s else None

    def run():
        if not files:
            messagebox.showinfo("Common Cut", "Import one or more DXF files first.")
            return
        try:
            t, k = num(thk), num(krf)
        except ValueError:
            messagebox.showerror("Common Cut", "Thickness and kerf must be numbers.")
            return
        run_btn.config(state="disabled")
        log.delete("1.0", "end")

        def work():
            try:
                run_files(list(files), t, k, force.get(), prev.get(), log=write)
                write("\nDone.")
            except Exception:
                write(traceback.format_exc())
            finally:
                root.after(0, lambda: run_btn.config(state="normal"))
        threading.Thread(target=work, daemon=True).start()

    run_btn.config(command=run)
    refresh()
    write("1. Import DXF  2. Check thickness  3. RUN.  Output: '<name> COMMON CUT.dxf' next to each file.\n"
          "Nest in NestFab with part spacing = kerf, or there is nothing to join.")
    root.mainloop()


if __name__ == "__main__":
    main()
