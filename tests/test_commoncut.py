import math
import os

import ezdxf
import pytest
from shapely.geometry import LineString, MultiLineString, Point

from commoncut.config import Config, thickness_from_name
from commoncut.dxf_in import read_sheet
from commoncut.engine import find_common_lines, remaining_runs
from commoncut.geometry import Seg, arc_to_seg
from commoncut.process import process_sheet
from commoncut.samples import make_all


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    d = tmp_path_factory.mktemp("s")
    return {os.path.basename(p): p for p in make_all(str(d))}, d


def test_arc_bulge_roundtrip():
    s = arc_to_seg(10, 20, 5, 30, 200)
    cx, cy, r, a0, sweep = s.arc_center_radius()
    assert abs(cx - 10) < 1e-9 and abs(cy - 20) < 1e-9 and abs(r - 5) < 1e-9
    assert abs(math.degrees(sweep) - 170) < 1e-9
    rs = s.reversed()
    cx2, cy2, *_ = rs.arc_center_radius()
    assert abs(cx2 - 10) < 1e-9 and abs(cy2 - 20) < 1e-9


@pytest.mark.parametrize("name,exp", [("S355_10mm_01", 10), ("PL12-sheet3", 12),
                                      ("job_t8_a", 8), ("S355_PL10_sheet 1", 10), ("2.5 mm plate", 2.5), ("nothing", None)])
def test_thickness_from_name(name, exp):
    assert thickness_from_name(name) == exp


def _check_coverage(path, kerf):
    """Every point of every original part outline must still be cut: either by its own
    remaining outline or by a common line within gap/2."""
    cfg = Config()
    g = read_sheet(path, cfg)
    res = find_common_lines(g, kerf, cfg)
    rem = {c.id: remaining_runs(c, res.removed, cfg.min_piece_length) for c in g.outers}
    common = MultiLineString([[(l.x1, l.y1), (l.x2, l.y2)] for l in res.common_lines]) \
        if res.common_lines else None
    for c in g.outers:
        own = [LineString([p for s in r for p in s.flatten(0.01)]) for r in rem[c.id][1]]
        L = c.length()
        for k in range(400):
            # walk the perimeter
            t, acc = L * k / 400, 0.0
            for s in c.segs:
                sl = s.length()
                if acc + sl >= t:
                    f = (t - acc) / sl if sl else 0
                    pts = s.flatten(0.01)
                    ls = LineString(pts)
                    p = ls.interpolate(f, normalized=True)
                    break
                acc += sl
            d_own = min((o.distance(p) for o in own), default=1e9)
            d_com = common.distance(p) if common else 1e9
            assert min(d_own, d_com) <= kerf / 2 + 0.35, (path, c.id, p.wkt)
    return g, res


def test_kerf_sheet(samples):
    files, _ = samples
    g, res = _check_coverage(files["sheet_10mm_kerf.dxf"], 2.2)
    assert len(g.outers) == 12 and len(g.inners) == 4 and g.sheet is not None
    assert len(res.common_lines) == 6
    assert abs(sum(l.length for l in res.common_lines) - 3963.2) < 0.5
    # common line sits on the mid-line of the 2.2 gap
    xs = sorted(round(l.x1, 2) for l in res.common_lines if abs(l.x1 - l.x2) < 1e-6)
    assert 411.1 in xs and 813.3 in xs


def test_touching_and_blocks(samples):
    files, _ = samples
    _check_coverage(files["sheet_6mm_touching.dxf"], 1.8)
    g, res = _check_coverage(files["blocks_6mm.dxf"], 1.8)
    assert len(g.outers) == 3 and len(g.inners) == 3
    assert abs(sum(l.length for l in res.common_lines) - 700) < 0.5


def test_spacing_report_and_disabled(samples, tmp_path):
    files, _ = samples
    cfg = Config()
    cfg.auto_pull = False
    r = process_sheet(files["sheet_10mm_spacing8.dxf"], cfg, str(tmp_path), preview=False)
    assert r["common_lines"] == 0 and r["potential_extra_mm"] > 3000
    assert "NestFab" in r["warnings"]
    r = process_sheet(files["sheet_20mm_kerf.dxf"], cfg, str(tmp_path), preview=False)
    assert r["common_cut"] == "OFF" and r["common_lines"] == 0
    r = process_sheet(files["sheet_20mm_kerf.dxf"], cfg, str(tmp_path), preview=False, force=True)
    assert r["common_lines"] == 6


def test_output_dxf_valid(samples, tmp_path):
    files, _ = samples
    r = process_sheet(files["sheet_10mm_kerf.dxf"], Config(), str(tmp_path), preview=False)
    doc = ezdxf.readfile(r["output_dxf"])
    auditor = doc.audit()
    assert not auditor.has_errors
    layers = {e.dxf.layer for e in doc.modelspace()}
    assert {"COMMON_CUT", "OUTER", "INNER", "MARKING", "SHEET"} <= layers
    n_common = len(doc.modelspace().query('LINE[layer=="COMMON_CUT"]'))
    assert n_common == 6
    assert len(doc.modelspace().query('TEXT[layer=="MARKING"]')) == 7


def test_partlist_grouping():
    from commoncut.partlist import group_partlist, read_partlist
    here = os.path.join(os.path.dirname(__file__), "..", "examples")
    for f in ("sample_partlist.xlsx", "sample_partlist.csv"):
        df = read_partlist(os.path.join(here, f))
        s = group_partlist(df)
        plates = s[s["type"] == "PLATE"]
        assert list(plates["thickness_mm"]) == [6, 10, 20]
        assert int(plates[plates["thickness_mm"] == 10]["total_qty"].iloc[0]) == 6
        assert set(s[s["type"] == "SECTION"]["group"]) == {"HEA200", "L50*5"}


def test_auto_pull(samples, tmp_path):
    from itertools import combinations
    from shapely.geometry import Polygon
    from commoncut.nest_pull import pull_parts
    files, _ = samples
    cfg = Config()
    g = read_sheet(files["sheet_10mm_spacing8.dxf"], cfg)
    texts_before = [t for t in g.marking_offsets]
    info = pull_parts(g, 2.2, cfg)
    assert info["moved_parts"] >= 6
    polys = [Polygon(c.points()) for c in g.outers]
    for a, b in combinations(polys, 2):
        if a.contains(b) or b.contains(a):
            continue
        assert a.distance(b) >= 2.2 - cfg.tolerance - 1e-6
    sheet = Polygon(g.sheet.points())
    assert all(sheet.contains(p) for p in polys)
    # holes still inside their parts
    for h in g.inners:
        hp = Polygon(h.points())
        assert any(p.contains(hp) for p in polys)
    assert any(o != (0.0, 0.0) for o in g.marking_offsets)
    res = find_common_lines(g, 2.2, cfg)
    assert len(res.common_lines) >= 6
    # a sheet already at kerf spacing is not touched
    g2 = read_sheet(files["sheet_10mm_kerf.dxf"], cfg)
    assert pull_parts(g2, 2.2, cfg)["moved_parts"] == 0
    r = process_sheet(files["sheet_10mm_spacing8.dxf"], cfg, str(tmp_path), preview=False)
    assert r["common_lines"] >= 6 and r["cut_saved_pct"] > 15


def test_four_plates_like_user_example(samples, tmp_path):
    files, _ = samples
    r = process_sheet(files["four_plates_10mm.dxf"], Config(), str(tmp_path), preview=False)
    doc = ezdxf.readfile(r["output_dxf"])
    msp = doc.modelspace()
    outs = msp.query('LWPOLYLINE[layer=="OUTER"]')
    assert len(outs) == 1 and outs[0].closed           # one rectangle around all four
    pts = list(outs[0].get_points("xy"))
    assert len(pts) == 4
    xs = sorted({round(p[0], 1) for p in pts})
    assert round(xs[1] - xs[0], 1) == round(4 * 400 + 3 * 2.2, 1)
    lines = msp.query('LINE[layer=="COMMON_CUT"]')
    assert len(lines) == 3
    for ln in lines:                                   # 950 high, 10 mm short at both ends
        assert abs(abs(ln.dxf.end.y - ln.dxf.start.y) - 930) < 0.01
        assert min(ln.dxf.start.y, ln.dxf.end.y) - 100 == pytest.approx(10)
    assert r["pierces_after_est"] == 1


def test_all_outlines_closed(samples, tmp_path):
    files, _ = samples
    for name in ("sheet_10mm_kerf.dxf", "sheet_10mm_spacing8.dxf", "blocks_6mm.dxf"):
        r = process_sheet(files[name], Config(), str(tmp_path), preview=False)
        assert "could not be closed" not in r["warnings"], (name, r["warnings"])
