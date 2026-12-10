"""Process one sheet DXF or a whole folder, and write the savings report."""
from __future__ import annotations

import os
from typing import List, Optional

from .config import Config, thickness_from_name
from .dxf_in import read_sheet
from .dxf_out import write_preview, write_sheet
from .engine import find_common_lines, remaining_runs
from .nest_pull import pull_parts
from .outline import finalize


def process_sheet(path: str, cfg: Config, out_dir: str, thickness: Optional[float] = None,
                  kerf: Optional[float] = None, force: bool = False, preview: bool = True,
                  suffix: str = "_CC") -> dict:
    name = os.path.splitext(os.path.basename(path))[0]
    thk = thickness if thickness is not None else thickness_from_name(name)
    warnings: List[str] = []
    if thk is None:
        raise ValueError(f"{name}: thickness not found in the file name (e.g. 10mm, PL10, t10). Type the thickness and run again.")
    row = cfg.row(thk)
    k = kerf if kerf is not None else row["kerf"]
    enabled = bool(row["common_cut"]) or force
    if not enabled:
        warnings.append(f"Common cut is switched off for {thk} mm in the config "
                        f"(plasma bevel on thick plate). Use --force to run it anyway.")

    g = read_sheet(path, cfg)
    warnings += g.warnings
    before_outer = sum(c.length() for c in g.outers)
    inner_len = sum(c.length() for c in g.inners)
    pull = {"moved_parts": 0, "moves": 0, "max_move": 0.0}
    if enabled and cfg.auto_pull:
        pull = pull_parts(g, k, cfg)
        if pull["moved_parts"]:
            warnings.append(f"Auto-pull moved {pull['moved_parts']} part(s) (largest move "
                            f"{pull['max_move']} mm) to sit one kerf apart. Part positions now "
                            f"differ from the NestFab nest: check the preview.")
    res = find_common_lines(g, k, cfg, enabled=enabled)
    warnings += res.warnings

    remaining = {c.id: remaining_runs(c, res.removed, cfg.min_piece_length,
                                    k + cfg.tolerance if enabled else 0.0) for c in g.outers}

    chains, fw = finalize(g, res, remaining, k, cfg)
    warnings += fw
    after_outer = sum(s.length() for segs, _ in chains for s in segs)
    common_len = sum(ln.length for ln in res.common_lines)
    before = before_outer + inner_len
    after = after_outer + inner_len + common_len

    n_out, n_in = len(g.outers), len(g.inners)
    clusters = res.clusters if res.clusters else [[c.id] for c in g.outers]
    pierce_before = n_out + n_in
    pierce_after = len(clusters) + n_in

    speed = float(row.get("speed_mm_min") or 0)
    pierce_s = float(row.get("pierce_s") or 0)

    def minutes(length, pierces):
        if speed <= 0:
            return None
        return length / speed + pierces * pierce_s / 60.0

    t_before, t_after = minutes(before, pierce_before), minutes(after, pierce_after)

    near = [m for m in res.near_misses if not m.get("disabled")]
    near_len = sum(m["length"] for m in near)
    if near and enabled and cfg.auto_pull:
        warnings.append(f"{len(near)} more edge pair(s) ({near_len:.0f} mm) are close but could not "
                        f"be pulled together (another part or the plate edge is in the way).")
    elif near and not res.common_lines and enabled:
        gaps = sorted({m["gap"] for m in near})
        warnings.append(
            f"No common lines at kerf spacing, but {len(near)} edge pair(s) "
            f"({near_len:.0f} mm) face each other at gaps of {gaps[0]}-{gaps[-1]} mm. "
            f"Set the part-to-part distance in NestFab to the kerf ({k} mm) for these sheets.")
    elif near and enabled:
        warnings.append(f"{len(near)} more edge pair(s) ({near_len:.0f} mm) are close but wider "
                        f"than the kerf; nesting them at {k} mm would add more common cut.")

    os.makedirs(out_dir, exist_ok=True)
    out_dxf = os.path.join(out_dir, f"{name}{suffix}.dxf")
    write_sheet(out_dxf, g, res, chains)
    out_png = None
    if preview:
        out_png = os.path.join(out_dir, f"{name}{suffix}.png")
        write_preview(out_png, g, res, chains, title=f"{name}  |  {thk} mm  |  kerf {k} mm")

    return {
        "sheet": name,
        "thickness_mm": thk,
        "kerf_mm": k,
        "common_cut": "ON" if enabled else "OFF",
        "parts": n_out,
        "holes": n_in,
        "parts_moved": pull["moved_parts"],
        "max_move_mm": pull["max_move"],
        "common_lines": len(res.common_lines),
        "common_length_mm": round(common_len, 1),
        "cut_length_before_mm": round(before, 1),
        "cut_length_after_mm": round(after, 1),
        "cut_length_saved_mm": round(before - after, 1),
        "cut_saved_pct": round(100 * (before - after) / before, 1) if before else 0.0,
        "pierces_before": pierce_before,
        "pierces_after_est": pierce_after,
        "pierces_saved_est": pierce_before - pierce_after,
        "time_before_min": round(t_before, 2) if t_before is not None else None,
        "time_after_min_est": round(t_after, 2) if t_after is not None else None,
        "time_saved_min_est": round(t_before - t_after, 2) if t_before is not None else None,
        "potential_extra_mm": round(near_len, 1) if enabled else 0.0,
        "output_dxf": out_dxf,
        "preview_png": out_png,
        "warnings": " | ".join(warnings),
    }


def process_many(paths: List[str], cfg: Config, out_dir: str, thickness=None, kerf=None,
                 force=False, preview=True, suffix="_CC") -> List[dict]:
    rows = []
    for p in paths:
        try:
            rows.append(process_sheet(p, cfg, out_dir, thickness, kerf, force, preview, suffix))
        except Exception as ex:  # keep going on a bad file
            rows.append({"sheet": os.path.basename(p), "warnings": f"FAILED: {ex}"})
    return rows


def write_report(rows: List[dict], path: str):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    cols = ["sheet", "thickness_mm", "kerf_mm", "common_cut", "parts", "holes", "parts_moved",
            "max_move_mm", "common_lines",
            "common_length_mm", "cut_length_before_mm", "cut_length_after_mm",
            "cut_length_saved_mm", "cut_saved_pct", "pierces_before", "pierces_after_est",
            "pierces_saved_est", "time_before_min", "time_after_min_est", "time_saved_min_est",
            "potential_extra_mm", "warnings", "output_dxf"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheets"
    ws.append(cols)
    for r in rows:
        ws.append([r.get(c) for c in cols])
    # totals
    n = len(rows) + 1
    tot = ["TOTAL"] + [None] * (len(cols) - 1)
    for c in ("parts", "holes", "common_lines", "common_length_mm", "cut_length_before_mm",
              "cut_length_after_mm", "cut_length_saved_mm", "pierces_before",
              "pierces_after_est", "pierces_saved_est", "time_before_min",
              "time_after_min_est", "time_saved_min_est", "potential_extra_mm"):
        L = get_column_letter(cols.index(c) + 1)
        tot[cols.index(c)] = f"=SUM({L}2:{L}{n})"

    Lb = get_column_letter(cols.index("cut_length_before_mm") + 1)
    Ls = get_column_letter(cols.index("cut_length_saved_mm") + 1)
    tot[cols.index("cut_saved_pct")] = f"=IF({Lb}{n + 1}=0,0,ROUND(100*{Ls}{n + 1}/{Lb}{n + 1},1))"
    ws.append(tot)
    head = PatternFill("solid", fgColor="1F3864")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for cell in ws[n + 1]:
        cell.font = Font(bold=True)
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = 60 if c == "warnings" else (
            40 if c == "output_dxf" else 13)
    ws.freeze_panes = "B2"
    wb.save(path)
