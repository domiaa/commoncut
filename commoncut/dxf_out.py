"""Write the processed sheet to a new DXF with clean layers."""
from __future__ import annotations

from typing import List

import ezdxf

from .geometry import Seg

LAYERS = {
    "COMMON_CUT": 1,   # red
    "OUTER": 7,        # white/black
    "INNER": 5,        # blue
    "MARKING": 3,      # green
    "SHEET": 8,        # grey
    "OPEN": 6,         # magenta: unclosed geometry, check it
}


def _add_run(msp, segs: List[Seg], layer: str, closed: bool):
    if not segs:
        return
    pts = [(s.x1, s.y1, s.bulge) for s in segs]
    if not closed:
        pts.append((segs[-1].x2, segs[-1].y2, 0.0))
    msp.add_lwpolyline(pts, format="xyb", close=closed, dxfattribs={"layer": layer})


def write_sheet(path, g, result, remaining, keep_sheet=True):
    """remaining: dict contour_id -> (closed, runs)."""
    doc = ezdxf.new("R2010", setup=False)
    doc.units = ezdxf.units.MM
    for name, color in LAYERS.items():
        doc.layers.add(name, color=color)
    msp = doc.modelspace()

    if keep_sheet and g.sheet is not None:
        _add_run(msp, g.sheet.segs, "SHEET", True)
    for c in g.contours:
        if c.kind == "OUTER":
            closed, runs = remaining[c.id]
            for r in runs:
                _add_run(msp, r, "OUTER", closed)
        elif c.kind == "INNER":
            _add_run(msp, c.segs, "INNER", True)
        elif c.kind == "OPEN":
            _add_run(msp, c.segs, "OPEN", False)
    for ln in result.common_lines:
        msp.add_line((ln.x1, ln.y1), (ln.x2, ln.y2), dxfattribs={"layer": "COMMON_CUT"})
    offs = getattr(g, "marking_offsets", None) or [(0.0, 0.0)] * len(g.marking)
    for (kind, data), off in zip(g.marking, offs):
        if kind == "geom":
            segs, closed = data
            _add_run(msp, segs, "MARKING", closed)
        else:
            _copy_text(msp, data, off)
    doc.saveas(path)


def _copy_text(msp, e, off=(0.0, 0.0)):
    t = e.dxftype()
    dx, dy = off
    try:
        if t == "MTEXT":
            m = msp.add_mtext(e.text, dxfattribs={"layer": "MARKING"})
            for k in ("insert", "char_height", "rotation", "attachment_point", "width", "style"):
                if e.dxf.hasattr(k):
                    m.dxf.set(k, e.dxf.get(k))
            m.dxf.insert = m.dxf.insert + (dx, dy, 0)
        else:
            txt = e.dxf.text
            a = {"layer": "MARKING", "height": e.dxf.get("height", 2.5),
                 "rotation": e.dxf.get("rotation", 0.0)}
            x = msp.add_text(txt, dxfattribs=a)
            x.dxf.insert = e.dxf.insert + (dx, dy, 0)
            for k in ("halign", "valign", "width", "style"):
                if e.dxf.hasattr(k):
                    x.dxf.set(k, e.dxf.get(k))
            if e.dxf.hasattr("align_point"):
                x.dxf.align_point = e.dxf.align_point + (dx, dy, 0)
    except Exception:
        pass


def write_preview(path, g, result, remaining, title=""):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(14, 8), dpi=110)

    def draw(segs, color, lw):
        pts = []
        for s in segs:
            f = s.flatten(0.2)
            pts.extend(f if not pts else f[1:])
        if pts:
            xs, ys = zip(*pts)
            ax.plot(xs, ys, color=color, linewidth=lw)

    if g.sheet is not None:
        draw(g.sheet.segs, "#9a9a9a", 0.8)
    for c in g.contours:
        if c.kind == "OUTER":
            closed, runs = remaining[c.id]
            for r in runs:
                draw(r, "#222222", 0.9)
        elif c.kind == "INNER":
            draw(c.segs, "#1f5fbf", 0.8)
        elif c.kind == "OPEN":
            draw(c.segs, "#c000c0", 1.0)
    for ln in result.common_lines:
        ax.plot([ln.x1, ln.x2], [ln.y1, ln.y2], color="#e0201b", linewidth=2.2)
    for kind, data in g.marking:
        if kind == "geom":
            draw(data[0], "#2a9d3a", 0.6)
    ax.set_aspect("equal")
    ax.set_title(title + "   (red = common cut, black = outer, blue = holes)", fontsize=10)
    ax.tick_params(labelsize=7)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
