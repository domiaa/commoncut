"""Final shaping of the cut geometry after common lines are found.

1. Join outline: collinear outer edges of neighbouring parts that stop at the mouth of a
   kerf channel are joined across it, so a group of parts gets ONE outer outline
   (e.g. four plates side by side -> one rectangle with three common lines inside).
2. Trim: every common line is shortened by `common_trim` mm at both ends. That length is
   left uncut, so the parts stay held together by small bridges until broken apart.
"""
from __future__ import annotations

import math
from typing import List, Tuple

from .dxf_in import _chain
from .geometry import Seg


def _join_collinear(pieces: List[Tuple[Seg, int]], max_gap: float, tol: float, ang_tol: float):
    """pieces: (straight seg, part id). Join segments of DIFFERENT parts lying on the same
    line with an end-to-end gap <= max_gap. Returns list of segs."""
    items = []
    for s, pid in pieces:
        L = s.chord()
        ang = math.atan2(s.y2 - s.y1, s.x2 - s.x1) % math.pi
        ux, uy = math.cos(ang), math.sin(ang)
        off = -s.x1 * uy + s.y1 * ux
        t1, t2 = s.x1 * ux + s.y1 * uy, s.x2 * ux + s.y2 * uy
        items.append({"ang": ang, "off": off, "t0": min(t1, t2), "t1": max(t1, t2),
                      "pid": pid, "seg": s, "L": L})
    used = [False] * len(items)
    out = []
    order = sorted(range(len(items)), key=lambda i: (round(items[i]["ang"] / ang_tol), items[i]["off"]))
    for oi, i in enumerate(order):
        if used[i]:
            continue
        group = [items[i]]
        used[i] = True
        for j in order[oi + 1:]:
            if used[j]:
                continue
            o = items[j]
            da = abs(o["ang"] - items[i]["ang"])
            da = min(da, math.pi - da)
            if da <= ang_tol and abs(o["off"] - items[i]["off"]) <= tol:
                group.append(o)
                used[j] = True
        if len(group) == 1:
            out.append(group[0]["seg"])
            continue
        group.sort(key=lambda r: r["t0"])
        runs = [[group[0]]]
        for r in group[1:]:
            last = runs[-1]
            end = max(x["t1"] for x in last)
            pids = {x["pid"] for x in last}
            gap = r["t0"] - end
            if -tol <= gap <= max_gap and (r["pid"] not in pids or gap <= tol):
                last.append(r)
            else:
                runs.append([r])
        for run in runs:
            if len(run) == 1:
                out.append(run[0]["seg"])
                continue
            ref = run[0]
            ux, uy = math.cos(ref["ang"]), math.sin(ref["ang"])
            nx, ny = -uy, ux
            off = ref["off"]
            t0 = min(x["t0"] for x in run)
            t1 = max(x["t1"] for x in run)
            # keep the endpoints exactly where the original corner points were
            first = min(run, key=lambda x: x["t0"])["seg"]
            lastp = max(run, key=lambda x: x["t1"])["seg"]
            p0 = min((first.p1, first.p2), key=lambda p: p[0] * ux + p[1] * uy)
            p1 = max((lastp.p1, lastp.p2), key=lambda p: p[0] * ux + p[1] * uy)
            out.append(Seg(p0[0], p0[1], p1[0], p1[1]))
    return out


def finalize(g, res, remaining, kerf: float, cfg):
    """Returns (outer_chains [(segs, closed)], trim_warnings). Trims res.common_lines in place."""
    warnings = []
    pieces_straight: List[Tuple[Seg, int]] = []
    others: List[Seg] = []
    chains_closed = []
    for c in g.outers:
        closed, runs = remaining[c.id]
        if closed or not cfg.join_outline:
            for r in runs:
                chains_closed.append((r, closed))
            continue
        for r in runs:
            for s in r:
                if s.is_straight():
                    pieces_straight.append((s, c.id))
                else:
                    others.append(s)
    if pieces_straight or others:
        joined = _join_collinear(pieces_straight, kerf + cfg.tolerance, cfg.tolerance,
                                 math.radians(cfg.angle_tolerance_deg) + 1e-9)
        loose = [(s, "OUTER") for s in joined + others]
        ctol = max(cfg.chain_tolerance, cfg.tolerance)
        chains = _chain(loose, ctol)
        # bridge channel mouths that do not line up (parts offset sideways): connect open
        # ends lying within one kerf of each other with a short straight line
        opens = [c for c in chains if not c[1]]
        if opens:
            ends = []
            for ci, (seq, _, _) in enumerate(opens):
                ends.append((seq[0].p1, ci))
                ends.append((seq[-1].p2, ci))
            used = [False] * len(ends)
            pairs = sorted(((math.dist(ends[i][0], ends[j][0]), i, j)
                            for i in range(len(ends)) for j in range(i + 1, len(ends))
                            if not (ends[i][1] == ends[j][1] and len(opens[ends[i][1]][0]) == 1)),
                           key=lambda x: x[0])
            connectors = []
            for d, i, j in pairs:
                if d > kerf * 1.5 + 2 * cfg.tolerance:
                    break
                if used[i] or used[j] or d <= ctol:
                    continue
                used[i] = used[j] = True
                (x1, y1), (x2, y2) = ends[i][0], ends[j][0]
                connectors.append(Seg(x1, y1, x2, y2))
            if connectors:
                loose = [(s, "OUTER") for c in chains if not c[1] for s in c[0]]
                loose += [(s, "OUTER") for s in connectors]
                chains = [c for c in chains if c[1]] + _chain(loose, ctol)
        open_left = sum(1 for c in chains if not c[1])
        if open_left:
            warnings.append(f"{open_left} outer outline(s) could not be closed after joining; "
                            f"check them in the preview.")
        for seq, closed, _ in chains:
            chains_closed.append((seq, closed))

    trim = cfg.common_trim
    if trim > 0:
        short = 0
        for ln in res.common_lines:
            L = ln.length
            if L <= 2 * trim + cfg.min_piece_length:
                short += 1
                continue
            ux, uy = (ln.x2 - ln.x1) / L, (ln.y2 - ln.y1) / L
            ln.x1 += ux * trim
            ln.y1 += uy * trim
            ln.x2 -= ux * trim
            ln.y2 -= uy * trim
        if short:
            warnings.append(f"{short} common line(s) shorter than {2 * trim:g} mm were left "
                            f"full length (too short to trim {trim:g} mm at both ends).")
    return chains_closed, warnings
