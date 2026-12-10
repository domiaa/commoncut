"""Synthetic nested sheets for testing (NestFab-like: plain geometry in model space)."""
from __future__ import annotations

import os

import ezdxf


def _rect(msp, x, y, w, h, layer="0", loose=False, r=0.0):
    if loose:
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            msp.add_line(a, b, dxfattribs={"layer": layer})
        return
    if r > 0:
        import math
        b = math.tan(math.pi / 8)  # 90 deg fillet
        pts = [(x + r, y, 0), (x + w - r, y, b), (x + w, y + r, 0), (x + w, y + h - r, b),
               (x + w - r, y + h, 0), (x + r, y + h, b), (x, y + h - r, 0), (x, y + r, b)]
        msp.add_lwpolyline(pts, format="xyb", close=True, dxfattribs={"layer": layer})
        return
    msp.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True,
                       dxfattribs={"layer": layer})


def _label(msp, txt, x, y):
    msp.add_text(txt, dxfattribs={"layer": "MARK", "height": 12}).set_placement((x, y))


def make_sheet(path, gap, sheet=(3000, 1500)):
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    _rect(msp, 0, 0, sheet[0], sheet[1], layer="SHEET")
    m = 10
    # 3 x 2 grid of 400 x 300 plates, one drawn with loose LINEs, holes in two
    for i in range(3):
        for j in range(2):
            x = m + i * (400 + gap)
            y = m + j * (300 + gap)
            _rect(msp, x, y, 400, 300, loose=(i == 1 and j == 0))
            _label(msp, f"P{i}{j}", x + 20, y + 20)
            if j == 1:
                msp.add_circle((x + 200, y + 150), 22)
    # rounded-corner part next to the grid (straight middle part of edge is common)
    x0 = m + 3 * (400 + gap)
    _rect(msp, x0, m, 250, 300 * 2 + gap, r=25)
    # L-shaped part above the grid sharing two edges
    y1 = m + 2 * (300 + gap)
    msp.add_lwpolyline([(m, y1), (m + 800 + gap, y1), (m + 800 + gap, y1 + 150),
                        (m + 300, y1 + 150), (m + 300, y1 + 400), (m, y1 + 400)], close=True)
    # big part with a large hole, small part nested inside the hole
    bx, by = 1800, 100
    _rect(msp, bx, by, 900, 700)
    _rect(msp, bx + 100, by + 100, 700, 500)  # hole
    _rect(msp, bx + 150, by + 150, 300, 200)  # part inside hole
    _rect(msp, bx + 150 + 300 + gap, by + 150, 300, 200)  # its neighbour inside the hole
    # isolated part, nothing to share
    _rect(msp, 2200, 1100, 300, 250)
    _label(msp, "ISOLATED", 2220, 1120)
    doc.saveas(path)


def make_blocks_sheet(path, gap):
    doc = ezdxf.new("R2010")
    blk = doc.blocks.new("PART_A")
    blk.add_lwpolyline([(0, 0), (500, 0), (500, 200), (0, 200)], close=True)
    blk.add_arc((100, 100), 30, 0, 360)  # full-circle arc as a hole
    msp = doc.modelspace()
    msp.add_blockref("PART_A", (10, 10))
    msp.add_blockref("PART_A", (10, 10 + 200 + gap))
    # mirrored copy (x scale -1): its left edge ends up touching the first one's right edge
    msp.add_blockref("PART_A", (10 + 500 + gap + 500, 10), dxfattribs={"xscale": -1})
    doc.saveas(path)


def make_four_plates(path, gap=8.0):
    """Four plates side by side (like the user's example) nested at a normal gap."""
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    for i in range(4):
        _rect(msp, 100 + i * (400 + gap), 100, 400, 950)
    doc.saveas(path)


def make_all(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    files = {
        "sheet_10mm_kerf.dxf": lambda p: make_sheet(p, 2.2),
        "sheet_6mm_touching.dxf": lambda p: make_sheet(p, 0.0),
        "sheet_10mm_spacing8.dxf": lambda p: make_sheet(p, 8.0),
        "blocks_6mm.dxf": lambda p: make_blocks_sheet(p, 1.8),
        "sheet_20mm_kerf.dxf": lambda p: make_sheet(p, 3.2),
        "four_plates_10mm.dxf": lambda p: make_four_plates(p, 8.0),
    }
    for name, fn in files.items():
        fn(os.path.join(out_dir, name))
    return [os.path.join(out_dir, n) for n in files]
