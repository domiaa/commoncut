"""Command line:  python -m commoncut <command> ...

  cut       DXF file(s) or folder(s) -> *_CC.dxf + preview PNG + savings report (xlsx)
  partlist  Excel/CSV part list -> grouped by plate thickness / section (xlsx)
  config    write the default settings file so you can edit kerf/speeds per thickness
  samples   write synthetic test sheets
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

from .config import Config


def _collect(inputs):
    out = []
    for p in inputs:
        if os.path.isdir(p):
            out += sorted(glob.glob(os.path.join(p, "*.dxf")) + glob.glob(os.path.join(p, "*.DXF")))
        else:
            out += sorted(glob.glob(p)) or [p]
    seen, res = set(), []
    for p in out:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen and not os.path.splitext(p)[0].upper().endswith(("_CC", "COMMON CUT")):
            seen.add(k)
            res.append(p)
    return res


def cmd_cut(a):
    from .process import process_many, write_report
    cfg = Config.load(a.config)
    if a.tolerance is not None:
        cfg.tolerance = a.tolerance
    if a.min_length is not None:
        cfg.min_common_length = a.min_length
    if a.ignore_layer:
        cfg.ignore_layers += a.ignore_layer
    if a.no_pull:
        cfg.auto_pull = False
    if a.max_pull is not None:
        cfg.max_pull = a.max_pull
    if a.trim is not None:
        cfg.common_trim = a.trim
    if a.no_sheet_detect:
        cfg.detect_sheet = False
    files = _collect(a.inputs)
    if not files:
        sys.exit("No DXF files found.")
    rows = process_many(files, cfg, a.out, a.thickness, a.kerf, a.force, not a.no_preview)
    for r in rows:
        if "cut_length_saved_mm" not in r:
            print(f"{r['sheet']}: {r['warnings']}")
            continue
        print(f"{r['sheet']}: {r['thickness_mm']} mm, kerf {r['kerf_mm']}, common cut {r['common_cut']}"
              f" | {r['parts']} parts, {r['common_lines']} common lines ({r['common_length_mm']} mm)"
              f" | cut length {r['cut_length_before_mm']} -> {r['cut_length_after_mm']} mm"
              f" (-{r['cut_saved_pct']}%) | pierces {r['pierces_before']} -> {r['pierces_after_est']}")
        if r["warnings"]:
            for w in r["warnings"].split(" | "):
                print("   ! " + w)
    rep = os.path.join(a.out, "common_cut_report.xlsx")
    write_report(rows, rep)
    print(f"\nReport: {rep}")


def cmd_partlist(a):
    from .partlist import read_partlist, write_grouped
    df = read_partlist(a.file, a.sheet)
    out = a.out or os.path.splitext(a.file)[0] + "_grouped.xlsx"
    summary = write_grouped(df, out)
    print("Columns found:", df.attrs.get("column_map"))
    print(summary.to_string(index=False))
    print(f"\nWritten: {out}")


def cmd_config(a):
    Config().save(a.file)
    print(f"Default settings written to {a.file}. Edit kerf / common_cut / speeds per thickness.")


def cmd_samples(a):
    from .samples import make_all
    for p in make_all(a.out):
        print(p)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="commoncut", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("cut", help="find and merge common lines in nested sheet DXFs")
    c.add_argument("inputs", nargs="+", help="DXF files, wildcards or folders")
    c.add_argument("-o", "--out", default="output", help="output folder (default: output)")
    c.add_argument("-t", "--thickness", type=float, help="plate thickness in mm "
                   "(default: read from file name, e.g. 'S355_10mm_01.dxf')")
    c.add_argument("-k", "--kerf", type=float, help="override the kerf from the settings table")
    c.add_argument("-c", "--config", help="settings JSON (see: commoncut config)")
    c.add_argument("--tolerance", type=float, help="gap/alignment tolerance mm (default 0.3)")
    c.add_argument("--min-length", type=float, help="shortest common stretch mm (default 20)")
    c.add_argument("--ignore-layer", action="append", help="layer to skip (repeatable)")
    c.add_argument("--no-sheet-detect", action="store_true",
                   help="do not treat an enclosing rectangle as the plate outline")
    c.add_argument("--force", action="store_true",
                   help="common cut even where the table switches it off (thick plate)")
    c.add_argument("--no-pull", action="store_true",
                   help="do not move parts; only join edges already one kerf apart")
    c.add_argument("--max-pull", type=float, help="largest gap auto-pull closes, mm (default 30)")
    c.add_argument("--trim", type=float,
                   help="shorten every common line by this much at both ends, mm (default 10)")
    c.add_argument("--no-preview", action="store_true", help="skip PNG previews")
    c.set_defaults(func=cmd_cut)

    p = sub.add_parser("partlist", help="group a part list by thickness / section")
    p.add_argument("file")
    p.add_argument("-o", "--out")
    p.add_argument("--sheet", help="Excel sheet name (default: first)")
    p.set_defaults(func=cmd_partlist)

    g = sub.add_parser("config", help="write the default settings file")
    g.add_argument("file", nargs="?", default="commoncut_config.json")
    g.set_defaults(func=cmd_config)

    s = sub.add_parser("samples", help="write synthetic test sheets")
    s.add_argument("-o", "--out", default="samples")
    s.set_defaults(func=cmd_samples)

    a = ap.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
