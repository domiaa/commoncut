"""Settings, including the per-thickness table (kerf, common-cut on/off, speed, pierce time).

The default numbers are TYPICAL plasma values only. Replace them with the cut chart of
your own machine / torch / amperage (edit commoncut_config.json).
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import List, Optional

DEFAULT_TABLE = [
    # thickness mm, kerf mm, common cut allowed, cut speed mm/min, pierce time s
    {"thickness": 2,  "kerf": 1.4, "common_cut": True,  "speed_mm_min": 6000, "pierce_s": 0.3},
    {"thickness": 3,  "kerf": 1.5, "common_cut": True,  "speed_mm_min": 5000, "pierce_s": 0.4},
    {"thickness": 4,  "kerf": 1.6, "common_cut": True,  "speed_mm_min": 4300, "pierce_s": 0.5},
    {"thickness": 5,  "kerf": 1.7, "common_cut": True,  "speed_mm_min": 3800, "pierce_s": 0.5},
    {"thickness": 6,  "kerf": 1.8, "common_cut": True,  "speed_mm_min": 3300, "pierce_s": 0.6},
    {"thickness": 8,  "kerf": 2.0, "common_cut": True,  "speed_mm_min": 2600, "pierce_s": 0.8},
    {"thickness": 10, "kerf": 2.2, "common_cut": True,  "speed_mm_min": 2100, "pierce_s": 1.0},
    {"thickness": 12, "kerf": 2.5, "common_cut": True,  "speed_mm_min": 1700, "pierce_s": 1.2},
    {"thickness": 15, "kerf": 2.8, "common_cut": False, "speed_mm_min": 1300, "pierce_s": 1.5},
    {"thickness": 20, "kerf": 3.2, "common_cut": False, "speed_mm_min": 900,  "pierce_s": 2.0},
]


@dataclass
class Config:
    table: List[dict] = field(default_factory=lambda: [dict(r) for r in DEFAULT_TABLE])
    tolerance: float = 0.3          # mm, slack on the gap and on alignment
    angle_tolerance_deg: float = 0.2
    min_common_length: float = 20.0  # mm, ignore shorter shared stretches
    min_piece_length: float = 0.5    # mm, drop leftover slivers shorter than this
    chain_tolerance: float = 0.05    # mm, joining loose LINE/ARC ends into contours
    flatten_error: float = 0.02      # mm, for splines/ellipses and containment tests
    near_gap: float = 30.0           # mm, report "almost common" edges up to this gap
    join_outline: bool = True        # one outer outline around parts joined by common lines
    common_trim: float = 10.0        # mm left uncut at both ends of every common line
    auto_pull: bool = True           # move parts together so facing edges sit one kerf apart
    max_pull: float = 30.0           # mm, largest gap auto-pull will close
    detect_sheet: bool = True
    ignore_layers: List[str] = field(default_factory=list)
    marking_layers: List[str] = field(default_factory=lambda: [r"MARK", r"TEXT", r"ENGRAV", r"ETCH", r"PUNCH"])

    # ---- per-thickness lookup -------------------------------------------------
    def row(self, thickness: float) -> dict:
        rows = sorted(self.table, key=lambda r: r["thickness"])
        best = min(rows, key=lambda r: (abs(r["thickness"] - thickness), -r["thickness"]))
        return best

    @classmethod
    def load(cls, path: Optional[str]) -> "Config":
        cfg = cls()
        if path:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for k, v in data.items():
                if hasattr(cfg, k):
                    setattr(cfg, k, v)
        return cfg

    def save(self, path: str):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2)


_THK_PATTERNS = [
    r"(?<![\d.])(\d+(?:[.,]\d+)?)\s*mm",      # 10mm, 10 mm, 2.5mm
    r"(?:^|[^A-Za-z])PL\s*(\d+(?:[.,]\d+)?)",   # PL10, S355_PL10
    r"(?:^|[_\-\s])[Tt](\d+(?:[.,]\d+)?)(?=$|[_\-\s.])",  # t10 / T10
    r"(?:THK|thk|Thk)\s*[_\-=]?\s*(\d+(?:[.,]\d+)?)",
]


def thickness_from_name(name: str) -> Optional[float]:
    for pat in _THK_PATTERNS:
        m = re.search(pat, name, re.IGNORECASE)
        if m:
            return float(m.group(1).replace(",", "."))
    return None
