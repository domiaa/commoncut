"""Basic 2D geometry: segments (straight or arc via bulge) and closed contours."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

Point = Tuple[float, float]


@dataclass
class Seg:
    """A straight segment (bulge == 0) or a circular arc (bulge = tan(sweep/4))."""
    x1: float
    y1: float
    x2: float
    y2: float
    bulge: float = 0.0

    @property
    def p1(self) -> Point:
        return (self.x1, self.y1)

    @property
    def p2(self) -> Point:
        return (self.x2, self.y2)

    def is_straight(self) -> bool:
        return abs(self.bulge) < 1e-9

    def chord(self) -> float:
        return math.hypot(self.x2 - self.x1, self.y2 - self.y1)

    def length(self) -> float:
        c = self.chord()
        if self.is_straight() or c < 1e-12:
            return c
        theta = 4.0 * math.atan(abs(self.bulge))
        r = c / (2.0 * math.sin(theta / 2.0))
        return r * theta

    def reversed(self) -> "Seg":
        return Seg(self.x2, self.y2, self.x1, self.y1, -self.bulge)

    def arc_center_radius(self):
        """Return (cx, cy, r, start_angle, sweep) for an arc segment (sweep signed, CCW > 0)."""
        b = self.bulge
        theta = 4.0 * math.atan(b)  # signed sweep
        dx, dy = self.x2 - self.x1, self.y2 - self.y1
        k = (1.0 - b * b) / (4.0 * b)
        cx = self.x1 + dx / 2.0 - dy * k
        cy = self.y1 + dy / 2.0 + dx * k
        r = math.hypot(self.x1 - cx, self.y1 - cy)
        a0 = math.atan2(self.y1 - cy, self.x1 - cx)
        return cx, cy, r, a0, theta

    def flatten(self, max_err: float = 0.05) -> List[Point]:
        """Points along the segment including both ends."""
        if self.is_straight() or self.chord() < 1e-9:
            return [self.p1, self.p2]
        cx, cy, r, a0, sweep = self.arc_center_radius()
        if r <= max_err:
            n = 4
        else:
            step = 2.0 * math.acos(max(-1.0, min(1.0, 1.0 - max_err / r)))
            n = max(2, int(math.ceil(abs(sweep) / max(step, 1e-3))))
        pts = [(cx + r * math.cos(a0 + sweep * k / n), cy + r * math.sin(a0 + sweep * k / n))
               for k in range(n + 1)]
        pts[0] = self.p1
        pts[-1] = self.p2
        return pts


def arc_to_seg(cx, cy, r, start_deg, end_deg) -> Seg:
    """DXF ARC (always CCW from start to end angle) -> bulge segment."""
    a0 = math.radians(start_deg)
    a1 = math.radians(end_deg)
    sweep = (a1 - a0) % (2 * math.pi)
    if sweep < 1e-12:
        sweep = 2 * math.pi
    return Seg(cx + r * math.cos(a0), cy + r * math.sin(a0),
               cx + r * math.cos(a1), cy + r * math.sin(a1),
               math.tan(sweep / 4.0))


def circle_to_segs(cx, cy, r) -> List[Seg]:
    return [Seg(cx + r, cy, cx - r, cy, 1.0), Seg(cx - r, cy, cx + r, cy, 1.0)]


@dataclass
class Contour:
    segs: List[Seg]
    closed: bool
    layer: str = "0"
    id: int = -1
    kind: str = ""          # OUTER / INNER / SHEET / OPEN
    depth: int = 0
    part_id: int = -1       # id of the outer contour this belongs to

    _poly_pts: Optional[List[Point]] = field(default=None, repr=False)

    def points(self, max_err: float = 0.05) -> List[Point]:
        if self._poly_pts is None:
            pts: List[Point] = []
            for s in self.segs:
                fp = s.flatten(max_err)
                if pts:
                    fp = fp[1:]
                pts.extend(fp)
            self._poly_pts = pts
        return self._poly_pts

    def signed_area(self) -> float:
        pts = self.points()
        a = 0.0
        for i in range(len(pts) - 1):
            a += pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1]
        if pts and pts[0] != pts[-1]:
            a += pts[-1][0] * pts[0][1] - pts[0][0] * pts[-1][1]
        return a / 2.0

    def make_ccw(self):
        if self.signed_area() < 0:
            self.segs = [s.reversed() for s in reversed(self.segs)]
            self._poly_pts = None

    def length(self) -> float:
        return sum(s.length() for s in self.segs)

    def is_rectangle(self, tol: float = 0.5) -> bool:
        st = [s for s in self.segs if s.chord() > tol]
        if len(st) != 4 or not all(s.is_straight() for s in st):
            return False
        for a, b in zip(st, st[1:] + st[:1]):
            ux, uy = (a.x2 - a.x1) / a.chord(), (a.y2 - a.y1) / a.chord()
            vx, vy = (b.x2 - b.x1) / b.chord(), (b.y2 - b.y1) / b.chord()
            if abs(ux * vx + uy * vy) > 0.01:
                return False
        return True


def dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])
