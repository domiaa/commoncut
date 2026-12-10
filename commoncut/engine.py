"""Common-line detection and merging.

Rule used: two OUTER part edges are a common line when they are straight, anti-parallel
(the parts face each other), and the gap between them is between 0 and kerf + tolerance.
Over the stretch where they overlap, both edges are removed and replaced by ONE line on
the mid-line between them. With parts nested exactly one kerf apart, that mid-line is the
torch centre path that cuts both parts to size (it must be cut WITHOUT kerf compensation).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from shapely.geometry import LineString
from shapely.strtree import STRtree

from .dxf_in import SheetGeometry
from .geometry import Seg


@dataclass
class Edge:
    contour: int
    seg: int
    x0: float
    y0: float
    ux: float
    uy: float
    L: float

    def at(self, t):
        return (self.x0 + self.ux * t, self.y0 + self.uy * t)

    @property
    def nx(self):           # outward normal for a CCW outer contour (right-hand side)
        return self.uy

    @property
    def ny(self):
        return -self.ux


@dataclass
class CommonLine:
    x1: float
    y1: float
    x2: float
    y2: float
    contours: Tuple[int, ...]
    gap: float

    @property
    def length(self):
        return math.hypot(self.x2 - self.x1, self.y2 - self.y1)


@dataclass
class Result:
    common_lines: List[CommonLine] = field(default_factory=list)
    removed: Dict[Tuple[int, int], List[Tuple[float, float]]] = field(default_factory=dict)
    pairs: int = 0
    clusters: List[List[int]] = field(default_factory=list)
    near_misses: List[dict] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def _outer_edges(g: SheetGeometry, min_len: float) -> List[Edge]:
    edges = []
    for c in g.outers:
        for k, s in enumerate(c.segs):
            if not s.is_straight():
                continue
            L = s.chord()
            if L < min_len:
                continue
            edges.append(Edge(c.id, k, s.x1, s.y1, (s.x2 - s.x1) / L, (s.y2 - s.y1) / L, L))
    return edges


def _match(a: Edge, b: Edge, max_gap: float, cfg) -> Tuple[float, float, float, float] | None:
    """Return (t0, t1, s0, s1): overlap on edge a and gap at each end, or None."""
    cos_tol = math.cos(math.radians(cfg.angle_tolerance_deg))
    if a.ux * b.ux + a.uy * b.uy > -cos_tol:
        return None
    # b's ends in a's frame
    def frame(p):
        dx, dy = p[0] - a.x0, p[1] - a.y0
        return dx * a.ux + dy * a.uy, dx * a.nx + dy * a.ny
    tb0, sb0 = frame((b.x0, b.y0))
    tb1, sb1 = frame(b.at(b.L))
    lo, hi = min(tb0, tb1), max(tb0, tb1)
    t0, t1 = max(0.0, lo), min(a.L, hi)
    if t1 - t0 < cfg.min_common_length:
        return None

    def s_at(t):  # gap at parameter t (linear along b)
        if abs(tb1 - tb0) < 1e-12:
            return sb0
        return sb0 + (sb1 - sb0) * (t - tb0) / (tb1 - tb0)
    s0, s1 = s_at(t0), s_at(t1)
    tol = cfg.tolerance
    if not (-tol <= s0 <= max_gap and -tol <= s1 <= max_gap):
        return None
    return t0, t1, s0, s1


def _param_on(e: Edge, p) -> float:
    return (p[0] - e.x0) * e.ux + (p[1] - e.y0) * e.uy


def find_common_lines(g: SheetGeometry, kerf: float, cfg, enabled: bool = True) -> Result:
    res = Result()
    edges = _outer_edges(g, cfg.min_common_length)
    if not edges:
        return res
    lines = [LineString([(e.x0, e.y0), e.at(e.L)]) for e in edges]
    tree = STRtree(lines)
    max_gap = kerf + cfg.tolerance
    search = max(max_gap, cfg.near_gap) + cfg.tolerance

    raw: List[CommonLine] = []
    parent = {c.id: c.id for c in g.outers}

    def root(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    tight_gaps = 0
    for i, a in enumerate(edges):
        for j in tree.query(lines[i].buffer(search, cap_style=2)):
            j = int(j)
            if j <= i:
                continue
            b = edges[j]
            if a.contour == b.contour:
                continue
            m = _match(a, b, search, cfg)
            if m is None:
                continue
            t0, t1, s0, s1 = m
            gap = (s0 + s1) / 2.0
            if gap > max_gap:
                res.near_misses.append({"contours": (a.contour, b.contour), "gap": round(gap, 2),
                                        "length": round(t1 - t0, 1)})
                continue
            if not enabled:
                res.near_misses.append({"contours": (a.contour, b.contour), "gap": round(gap, 2),
                                        "length": round(t1 - t0, 1), "disabled": True})
                continue
            if gap < kerf - cfg.tolerance:
                tight_gaps += 1
            pa0, pa1 = a.at(t0), a.at(t1)
            m0 = (pa0[0] + a.nx * s0 / 2, pa0[1] + a.ny * s0 / 2)
            m1 = (pa1[0] + a.nx * s1 / 2, pa1[1] + a.ny * s1 / 2)
            raw.append(CommonLine(m0[0], m0[1], m1[0], m1[1], (a.contour, b.contour), gap))
            res.removed.setdefault((a.contour, a.seg), []).append((t0, t1))
            q0 = (pa0[0] + a.nx * s0, pa0[1] + a.ny * s0)
            q1 = (pa1[0] + a.nx * s1, pa1[1] + a.ny * s1)
            u0, u1 = sorted((_param_on(b, q0), _param_on(b, q1)))
            res.removed.setdefault((b.contour, b.seg), []).append((max(0.0, u0), min(b.L, u1)))
            parent[root(a.contour)] = root(b.contour)
            res.pairs += 1

    if tight_gaps:
        res.warnings.append(
            f"{tight_gaps} common edge(s) have a gap smaller than the kerf ({kerf} mm). "
            f"Those parts will lose material (about (kerf - gap)/2 per side). "
            f"Nest at part spacing = kerf for exact size.")

    res.common_lines = merge_collinear(raw, cfg, join_gap=max_gap)
    groups: Dict[int, List[int]] = {}
    for c in g.outers:
        groups.setdefault(root(c.id), []).append(c.id)
    res.clusters = list(groups.values())
    return res


def merge_collinear(lines: List[CommonLine], cfg, join_gap: float = 0.0) -> List[CommonLine]:
    """Join common lines on the same straight line that touch, overlap, or are separated
    only by a kerf channel (so a grid is cut with long through-lines)."""
    tol = cfg.tolerance
    ang_tol = math.radians(cfg.angle_tolerance_deg) + 1e-9
    items = []
    for ln in lines:
        ang = math.atan2(ln.y2 - ln.y1, ln.x2 - ln.x1) % math.pi
        ux, uy = math.cos(ang), math.sin(ang)
        off = -ln.x1 * uy + ln.y1 * ux                      # distance of the line from origin
        t1 = ln.x1 * ux + ln.y1 * uy
        t2 = ln.x2 * ux + ln.y2 * uy
        items.append([ang, off, min(t1, t2), max(t1, t2), ln])
    items.sort(key=lambda r: (round(r[0] / ang_tol), r[1]))
    used = [False] * len(items)
    out: List[CommonLine] = []
    for i, it in enumerate(items):
        if used[i]:
            continue
        group = [it]
        used[i] = True
        for j in range(i + 1, len(items)):
            if used[j]:
                continue
            o = items[j]
            da = abs(o[0] - it[0])
            da = min(da, math.pi - da)
            if da <= ang_tol and abs(o[1] - it[1]) <= tol:
                group.append(o)
                used[j] = True
        ang = it[0]
        ux, uy = math.cos(ang), math.sin(ang)
        off = sum(g[1] for g in group) / len(group)
        group.sort(key=lambda r: r[2])
        cur = None
        for g in group:
            if cur and g[2] <= cur[1] + max(tol, join_gap):
                cur[1] = max(cur[1], g[3])
                cur[2].update(g[4].contours)
                cur[3].append(g[4].gap)
            else:
                if cur:
                    out.append(_mk(cur, ux, uy, off))
                cur = [g[2], g[3], set(g[4].contours), [g[4].gap]]
        if cur:
            out.append(_mk(cur, ux, uy, off))
    return out


def _mk(cur, ux, uy, off) -> CommonLine:
    t0, t1, conts, gaps = cur
    nx, ny = -uy, ux
    return CommonLine(ux * t0 + nx * off, uy * t0 + ny * off,
                      ux * t1 + nx * off, uy * t1 + ny * off,
                      tuple(sorted(conts)), sum(gaps) / len(gaps))


def remaining_runs(contour, removed: Dict[Tuple[int, int], List[Tuple[float, float]]],
                   min_piece: float, bridge: float = 0.0) -> Tuple[bool, List[List[Seg]]]:
    """bridge: removed stretches closer than this are joined (the stub between them sits
    over a kerf channel that the merged common line cuts anyway)."""
    """Cut the removed stretches out of a contour. Returns (still_closed, runs)."""
    pieces: List[Tuple[Seg, bool]] = []   # (segment, gap_after)
    gap_at_start = False
    for k, s in enumerate(contour.segs):
        iv = removed.get((contour.id, k))
        if not iv:
            pieces.append((s, False))
            continue
        L = s.chord()
        ux, uy = (s.x2 - s.x1) / L, (s.y2 - s.y1) / L
        iv = sorted(iv)
        merged = []
        for a, b in iv:
            if merged and a <= merged[-1][1] + max(min_piece, bridge):
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        pos = 0.0
        if merged[0][0] < min_piece:
            merged[0][0] = 0.0
        if L - merged[-1][1] < min_piece:
            merged[-1][1] = L
        if merged[0][0] == 0.0 and pieces:
            pieces[-1] = (pieces[-1][0], True)
        elif merged[0][0] == 0.0 and not pieces:
            gap_at_start = True
        for a, b in merged:
            if a - pos > 0:
                pieces.append((Seg(s.x1 + ux * pos, s.y1 + uy * pos,
                                   s.x1 + ux * a, s.y1 + uy * a), True))
            pos = b
        if L - pos > 0:
            pieces.append((Seg(s.x1 + ux * pos, s.y1 + uy * pos, s.x2, s.y2), False))
    if not pieces:
        return False, []
    if gap_at_start:
        pieces[-1] = (pieces[-1][0], True)
    if not any(gap for _, gap in pieces):
        return True, [contour.segs]
    # rotate so the list starts right after a gap
    idx = [i for i, (_, gap) in enumerate(pieces) if gap]
    start = (idx[-1] + 1) % len(pieces) if idx else 0
    rot = pieces[start:] + pieces[:start]
    runs, cur = [], []
    for s, gap in rot:
        cur.append(s)
        if gap:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return False, [r for r in runs if r]
