"""Auto-pull: move parts that face each other at a normal nesting gap so the gap becomes
exactly one kerf, then the common-line step can merge their edges into one cut.

Rules:
* Only straight, parallel, facing outer edges count (same test as the common-line step,
  but with gaps up to `max_pull` mm).
* A part moves straight toward its neighbour (perpendicular to the shared edge), together
  with its holes and marking text. Parts already pulled together move as one group.
* A move is refused if the moved part would come closer than one kerf to any other part,
  or leave the plate (keeps at least the smallest edge margin the original nest had).
* Longest shared edges are pulled first. It repeats until nothing more can be pulled.
"""
from __future__ import annotations

import math
from typing import Dict, List, Tuple

from shapely.affinity import translate
from shapely.geometry import Point, Polygon
from shapely.strtree import STRtree

from .engine import _match, _outer_edges


def _poly(c, cfg):
    p = Polygon(c.points(cfg.flatten_error))
    return p if p.is_valid else p.buffer(0)


def _shift_contour(c, dx, dy):
    for s in c.segs:
        s.x1 += dx
        s.y1 += dy
        s.x2 += dx
        s.y2 += dy
    c._poly_pts = None


def _marking_point(kind, data):
    if kind == "geom":
        segs = data[0]
        return (segs[0].x1, segs[0].y1) if segs else None
    try:
        p = data.dxf.insert
        return (p.x, p.y)
    except Exception:
        return None


def pull_parts(g, kerf: float, cfg) -> dict:
    outers = g.outers
    if len(outers) < 2:
        return {"moved_parts": 0, "moves": 0, "max_move": 0.0}
    tol = cfg.tolerance
    max_pull = cfg.max_pull
    by_id = {c.id: c for c in outers}

    # --- ownership: holes and marking belong to the smallest outer that contains them ---
    outer_poly = {c.id: _poly(c, cfg) for c in outers}
    order = sorted(outers, key=lambda c: outer_poly[c.id].area)

    def owner_of(pt):
        if pt is None:
            return None
        P = Point(pt)
        for c in order:
            if outer_poly[c.id].contains(P):
                return c.id
        return None

    holes: Dict[int, list] = {c.id: [] for c in outers}
    for h in g.inners:
        o = owner_of(_poly(h, cfg).representative_point().coords[0])
        if o is not None:
            holes[o].append(h)
    marks: Dict[int, list] = {c.id: [] for c in outers}
    for i, (kind, data) in enumerate(g.marking):
        o = owner_of(_marking_point(kind, data))
        if o is not None:
            marks[o].append(i)

    def part_poly(pid):
        return Polygon(by_id[pid].points(cfg.flatten_error),
                       [list(_poly(h, cfg).exterior.coords) for h in holes[pid]])

    polys = {pid: part_poly(pid) for pid in by_id}
    for pid in polys:
        if not polys[pid].is_valid:
            polys[pid] = polys[pid].buffer(0)

    # --- plate limits ---
    sheet_area = None
    if g.sheet is not None:
        sp = _poly(g.sheet, cfg)
        margin = min(sp.exterior.distance(p) for p in polys.values())
        margin = max(0.0, margin - 0.01)
        sheet_area = sp.buffer(-margin) if margin > 0 else sp

    total = {pid: [0.0, 0.0] for pid in by_id}
    min_gap = kerf - tol
    from shapely.geometry import LineString

    def edges_of(pid, dx=0.0, dy=0.0):
        out = []
        for e in all_edges.get(pid, []):
            e2 = type(e)(e.contour, e.seg, e.x0 + dx, e.y0 + dy, e.ux, e.uy, e.L)
            out.append(e2)
        return out

    def partners(pid, dx=0.0, dy=0.0):
        """Parts that have an edge exactly one kerf (+-tol) from part pid (moved by dx,dy)."""
        res = set()
        P = translate(polys[pid], dx, dy).buffer(kerf + 2 * tol)
        mine = edges_of(pid, dx, dy)
        for j in ptree.query(P):
            q = ids[int(j)]
            if q == pid:
                continue
            for a in mine:
                for b in all_edges.get(q, []):
                    m = _match(a, b, kerf + tol, cfg)
                    if m and abs(m[2] - m[3]) <= tol and (m[2] + m[3]) / 2 >= kerf - tol:
                        res.add(q)
                        break
                if q in res:
                    break
        return res

    def feasible(pid, dx, dy):
        P = translate(polys[pid], dx, dy)
        if sheet_area is not None and not sheet_area.buffer(1e-6).contains(P):
            return False
        for j in ptree.query(P.buffer(min_gap)):
            q = ids[int(j)]
            if q != pid and P.distance(polys[q]) < min_gap - 1e-6:
                return False
        return True

    def feasible_except(pid, dx, dy, grp):
        P = translate(polys[pid], dx, dy)
        if sheet_area is not None and not sheet_area.buffer(1e-6).contains(P):
            return False
        for j in ptree.query(P.buffer(min_gap)):
            q = ids[int(j)]
            if q not in grp and P.distance(polys[q]) < min_gap - 1e-6:
                return False
        return True

    def group_of(pid):
        seen, todo = {pid}, [pid]
        while todo:
            x = todo.pop()
            for q in partners(x):
                if q not in seen:
                    seen.add(q)
                    todo.append(q)
        return seen

    def apply(pid, dx, dy):
        _shift_contour(by_id[pid], dx, dy)
        for h in holes[pid]:
            _shift_contour(h, dx, dy)
        for i in marks[pid]:
            kind, data = g.marking[i]
            if kind == "geom":
                for sg in data[0]:
                    sg.x1 += dx
                    sg.y1 += dy
                    sg.x2 += dx
                    sg.y2 += dy
            else:
                ox, oy = g.marking_offsets[i]
                g.marking_offsets[i] = (ox + dx, oy + dy)
        total[pid][0] += dx
        total[pid][1] += dy

    moves = 0
    for _ in range(6 * len(outers)):
        edges = _outer_edges(g, cfg.min_common_length)
        all_edges: Dict[int, list] = {}
        for e in edges:
            all_edges.setdefault(e.contour, []).append(e)
        polys = {pid: part_poly(pid) for pid in by_id}
        for pid in polys:
            if not polys[pid].is_valid:
                polys[pid] = polys[pid].buffer(0)
        ids = list(polys.keys())
        ptree = STRtree([polys[k] for k in ids])
        lines = [LineString([(e.x0, e.y0), e.at(e.L)]) for e in edges]
        etree = STRtree(lines)
        cands = []
        for i, a in enumerate(edges):
            for j in etree.query(lines[i].buffer(max_pull + tol, cap_style=2)):
                j = int(j)
                if j <= i:
                    continue
                b = edges[j]
                if a.contour == b.contour:
                    continue
                m = _match(a, b, max_pull + tol, cfg)
                if m is None:
                    continue
                t0, t1, s0, s1 = m
                if abs(s0 - s1) > tol:
                    continue
                gap = (s0 + s1) / 2
                if gap <= kerf + tol:
                    continue
                cands.append((t1 - t0, gap, a, b))
        if not cands:
            break
        cands.sort(key=lambda c: (-c[0], c[1]))
        done = False
        for length, gap, a, b in cands:
            d = gap - kerf
            options = [(b.contour, -a.nx * d, -a.ny * d, a.contour),
                       (a.contour, a.nx * d, a.ny * d, b.contour)]
            # move the smaller part first
            if polys[a.contour].area < polys[b.contour].area:
                options.reverse()
            for pid, dx, dy, target in options:
                # 1) move the part alone, if it keeps all its common edges
                if feasible(pid, dx, dy):
                    old = partners(pid)
                    new = partners(pid, dx, dy)
                    if target in new and old <= new:
                        apply(pid, dx, dy)
                        moves += 1
                        done = True
                        break
                # 2) move the part together with every part already joined to it
                grp = group_of(pid)
                if target in grp or len(grp) == 1:
                    continue
                if all(feasible_except(m, dx, dy, grp) for m in grp):
                    for m in grp:
                        apply(m, dx, dy)
                    moves += 1
                    done = True
                    break
            if done:
                break
        if not done:
            break

    dist = [math.hypot(*v) for v in total.values()]
    return {"moved_parts": sum(1 for d in dist if d > 1e-6), "moves": moves,
            "max_move": round(max(dist), 1) if dist else 0.0}
