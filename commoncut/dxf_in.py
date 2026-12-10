"""Read a nested-sheet DXF into closed contours + marking entities."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

import ezdxf
from ezdxf import path as ezpath
from shapely.geometry import Polygon
from shapely.strtree import STRtree

from .geometry import Contour, Seg, arc_to_seg, circle_to_segs, dist

TEXT_TYPES = {"TEXT", "MTEXT", "ATTRIB"}


@dataclass
class SheetGeometry:
    contours: List[Contour] = field(default_factory=list)
    marking: list = field(default_factory=list)       # (kind, data) tuples
    marking_offsets: list = field(default_factory=list)  # (dx, dy) per text item (auto-pull)
    warnings: List[str] = field(default_factory=list)
    sheet: Contour | None = None

    @property
    def outers(self):
        return [c for c in self.contours if c.kind == "OUTER"]

    @property
    def inners(self):
        return [c for c in self.contours if c.kind == "INNER"]

    @property
    def opens(self):
        return [c for c in self.contours if c.kind == "OPEN"]


def _is_marking_layer(layer: str, patterns: List[str]) -> bool:
    lay = layer.upper()
    return any(re.search(p, lay, re.IGNORECASE) for p in patterns)


def _flip(e) -> bool:
    try:
        return e.dxf.extrusion.z < 0
    except Exception:
        return False


def _entity_to_segs(e, flat_err: float) -> Tuple[List[Seg], bool]:
    """Return (segments in WCS, closed?) for one entity. Empty list if unsupported."""
    t = e.dxftype()
    if t == "LINE":
        s, en = e.dxf.start, e.dxf.end
        return [Seg(s.x, s.y, en.x, en.y)], False
    if t == "ARC":
        ocs = e.ocs()
        if abs((e.dxf.end_angle - e.dxf.start_angle) % 360.0) < 1e-9:
            c = ocs.to_wcs(e.dxf.center)
            return circle_to_segs(c.x, c.y, e.dxf.radius), True
        sg = arc_to_seg(e.dxf.center.x, e.dxf.center.y, e.dxf.radius,
                        e.dxf.start_angle, e.dxf.end_angle)
        p1 = ocs.to_wcs((sg.x1, sg.y1, 0))
        p2 = ocs.to_wcs((sg.x2, sg.y2, 0))
        return [Seg(p1.x, p1.y, p2.x, p2.y, -sg.bulge if _flip(e) else sg.bulge)], False
    if t == "CIRCLE":
        c = e.ocs().to_wcs(e.dxf.center)
        return circle_to_segs(c.x, c.y, e.dxf.radius), True
    if t == "LWPOLYLINE":
        ocs = e.ocs()
        elev = e.dxf.elevation
        pts = []
        for x, y, b in e.get_points("xyb"):
            w = ocs.to_wcs((x, y, elev))
            pts.append((w.x, w.y, -b if _flip(e) else b))
        return _pts_to_segs(pts, e.closed)
    if t == "POLYLINE" and e.is_2d_polyline:
        ocs = e.ocs()
        pts = []
        for v in e.vertices:
            w = ocs.to_wcs(v.dxf.location)
            b = v.dxf.bulge
            pts.append((w.x, w.y, -b if _flip(e) else b))
        return _pts_to_segs(pts, e.is_closed)
    # Fallback: SPLINE, ELLIPSE, 3D polylines ... -> flattened straight pieces
    try:
        p = ezpath.make_path(e)
    except Exception:
        return [], False
    v = [(q.x, q.y) for q in p.flattening(flat_err)]
    if len(v) < 2:
        return [], False
    segs = [Seg(a[0], a[1], b[0], b[1]) for a, b in zip(v, v[1:]) if dist(a, b) > 1e-9]
    closed = dist(v[0], v[-1]) < 1e-6
    return segs, closed


def _pts_to_segs(pts, closed):
    segs = []
    n = len(pts)
    if n < 2:
        return [], False
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        x1, y1, b = pts[i]
        x2, y2, _ = pts[(i + 1) % n]
        if math.hypot(x2 - x1, y2 - y1) > 1e-9:
            segs.append(Seg(x1, y1, x2, y2, b))
    if not closed and segs and dist(segs[0].p1, segs[-1].p2) < 1e-6:
        closed = True
    return segs, closed


def _iter_entities(layout, depth=0):
    for e in layout:
        if e.dxftype() == "INSERT" and depth < 8:
            try:
                for ve in e.virtual_entities():
                    if ve.dxftype() == "INSERT":
                        yield from _iter_entities([ve], depth + 1)
                    else:
                        yield ve
                for a in e.attribs:
                    yield a
            except Exception:
                continue
        else:
            yield e


def _chain(loose: List[Tuple[Seg, str]], tol: float):
    """Chain loose segments into contours by matching endpoints within tol."""
    cell = max(tol, 1e-6) * 4
    grid: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}

    def key(p):
        return (int(math.floor(p[0] / cell)), int(math.floor(p[1] / cell)))

    for i, (s, _) in enumerate(loose):
        for end, p in ((0, s.p1), (1, s.p2)):
            grid.setdefault(key(p), []).append((i, end))

    used = [False] * len(loose)

    def find(p, exclude):
        kx, ky = key(p)
        best, bd = None, tol
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i, end in grid.get((kx + dx, ky + dy), ()):
                    if used[i] or i == exclude:
                        continue
                    s = loose[i][0]
                    q = s.p1 if end == 0 else s.p2
                    d = dist(p, q)
                    if d <= bd:
                        best, bd = (i, end), d
        return best

    chains = []
    for i in range(len(loose)):
        if used[i]:
            continue
        used[i] = True
        seq = [loose[i][0]]
        layer = loose[i][1]
        # grow forward
        while True:
            if dist(seq[-1].p2, seq[0].p1) <= tol and len(seq) > 1:
                break
            nxt = find(seq[-1].p2, -1)
            if nxt is None:
                break
            j, end = nxt
            used[j] = True
            s = loose[j][0]
            seq.append(s if end == 0 else s.reversed())
        closed = len(seq) > 1 and dist(seq[-1].p2, seq[0].p1) <= tol
        if not closed:
            # grow backward
            while True:
                prv = find(seq[0].p1, -1)
                if prv is None:
                    break
                j, end = prv
                used[j] = True
                s = loose[j][0]
                seq.insert(0, s if end == 1 else s.reversed())
                if dist(seq[-1].p2, seq[0].p1) <= tol:
                    break
            closed = len(seq) > 1 and dist(seq[-1].p2, seq[0].p1) <= tol
        if closed:
            # snap tiny gaps so the contour is exactly closed
            for a, b in zip(seq, seq[1:] + seq[:1]):
                b.x1, b.y1 = a.x2, a.y2
        chains.append((seq, closed, layer))
    return chains


def read_sheet(path: str, cfg) -> SheetGeometry:
    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    g = SheetGeometry()
    loose: List[Tuple[Seg, str]] = []
    raw_closed: List[Contour] = []
    ignore = [p.upper() for p in cfg.ignore_layers]

    for e in _iter_entities(msp):
        layer = e.dxf.get("layer", "0")
        if layer.upper() in ignore:
            continue
        t = e.dxftype()
        if t in TEXT_TYPES:
            g.marking.append(("text", e))
            continue
        if t in ("DIMENSION", "HATCH", "POINT", "VIEWPORT", "IMAGE", "SOLID", "LEADER"):
            continue
        segs, closed = _entity_to_segs(e, cfg.flatten_error)
        if not segs:
            continue
        if _is_marking_layer(layer, cfg.marking_layers):
            g.marking.append(("geom", (segs, closed)))
            continue
        if closed:
            raw_closed.append(Contour(segs, True, layer))
        else:
            loose.extend((s, layer) for s in segs)

    for seq, closed, layer in _chain(loose, cfg.chain_tolerance):
        raw_closed.append(Contour(seq, closed, layer)) if closed else \
            g.contours.append(Contour(seq, False, layer, kind="OPEN"))

    if g.opens:
        g.warnings.append(f"{len(g.opens)} open contour(s) found (not closed within "
                          f"{cfg.chain_tolerance} mm). They are copied to layer OPEN untouched.")

    _classify(raw_closed, g, cfg)
    g.marking_offsets = [(0.0, 0.0)] * len(g.marking)
    for i, c in enumerate(g.contours):
        c.id = i
    # map inner contours to the part that owns them (for reporting)
    return g


def _classify(closed: List[Contour], g: SheetGeometry, cfg):
    closed = [c for c in closed if abs(c.signed_area()) > 1e-6]
    for c in closed:
        c.make_ccw()
    polys = []
    for c in closed:
        p = Polygon(c.points(cfg.flatten_error))
        if not p.is_valid:
            p = p.buffer(0)
        polys.append(p)
    tree = STRtree(polys)
    areas = [p.area for p in polys]
    depth = [0] * len(closed)
    parent = [-1] * len(closed)
    for i, p in enumerate(polys):
        rp = p.representative_point()
        cands = tree.query(rp)
        best_area = None
        for j in cands:
            j = int(j)
            if j == i or areas[j] <= areas[i]:
                continue
            if polys[j].contains(rp):
                depth[i] += 1
                if best_area is None or areas[j] < best_area:
                    best_area, parent[i] = areas[j], j

    # Sheet boundary detection: a rectangle that contains every other contour
    sheet_idx = -1
    if cfg.detect_sheet and len(closed) > 2:
        top = [i for i in range(len(closed)) if depth[i] == 0]
        if len(top) == 1 and closed[top[0]].is_rectangle():
            sheet_idx = top[0]
    for i, c in enumerate(closed):
        if i == sheet_idx:
            c.kind = "SHEET"
            g.sheet = c
            continue
        d = depth[i] - (1 if sheet_idx >= 0 else 0)
        c.depth = d
        c.kind = "OUTER" if d % 2 == 0 else "INNER"
        if c.kind == "INNER":
            c.make_ccw()
            c.segs = [s.reversed() for s in reversed(c.segs)]  # holes clockwise
            c._poly_pts = None
        g.contours.append(c)
