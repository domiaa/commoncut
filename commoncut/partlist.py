"""Read a part list (Excel or CSV) and group it by plate thickness / section profile."""
from __future__ import annotations

import re
from typing import Dict, Optional

import pandas as pd

SYNONYMS: Dict[str, list] = {
    "part": ["part", "part no", "part mark", "mark", "pos", "position", "item", "part name", "name"],
    "qty": ["qty", "quantity", "no", "nos", "count", "pcs", "q'ty", "number"],
    "profile": ["profile", "section", "size", "description", "desc"],
    "thickness": ["thickness", "thk", "t", "plate thickness", "th"],
    "grade": ["grade", "material", "mat", "steel grade", "quality"],
    "length": ["length", "len", "l"],
    "width": ["width", "w", "b"],
    "weight": ["weight", "wt", "unit weight", "net weight", "mass"],
    "total_weight": ["total weight", "tot weight", "total wt", "total mass"],
    "assembly": ["assembly", "assy", "assembly mark", "main part"],
}

PLATE_RX = re.compile(r"^\s*(?:PL|PLT|PLATE|FL|FLT|FB|BPL|CHPL)\s*[-_ ]?\s*(\d+(?:[.,]\d+)?)", re.I)


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9']+", " ", str(s).lower()).strip()


def _find_header(raw: pd.DataFrame) -> int:
    """Pick the first of the top 30 rows that looks like a header."""
    words = {w for v in SYNONYMS.values() for w in v}
    best, best_hits = 0, -1
    for i in range(min(30, len(raw))):
        hits = sum(1 for v in raw.iloc[i].tolist() if _norm(v) in words)
        if hits > best_hits:
            best, best_hits = i, hits
    return best


def _map_columns(cols) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    normed = {c: _norm(c) for c in cols}
    for key, syns in SYNONYMS.items():
        for c, n in normed.items():
            if c in mapping.values():
                continue
            if n in syns:
                mapping[key] = c
                break
    # looser pass: header contains the word
    for key, syns in SYNONYMS.items():
        if key in mapping:
            continue
        for c, n in normed.items():
            if c in mapping.values():
                continue
            if any(len(s) > 2 and s in n for s in syns):
                mapping[key] = c
                break
    return mapping


def read_partlist(path: str, sheet: Optional[str] = None) -> pd.DataFrame:
    if path.lower().endswith((".csv", ".txt")):
        raw = None
        for enc in ("utf-8-sig", "cp1252", "cp1256"):
            try:
                raw = pd.read_csv(path, header=None, dtype=str, sep=None, engine="python",
                                  encoding=enc)
                break
            except UnicodeDecodeError:
                continue
    else:
        raw = pd.read_excel(path, header=None, dtype=str, sheet_name=sheet or 0)
    h = _find_header(raw)
    df = raw.iloc[h + 1:].copy()
    df.columns = [str(c).strip() for c in raw.iloc[h].tolist()]
    df = df.dropna(how="all")
    m = _map_columns(df.columns)
    out = pd.DataFrame()
    for key in SYNONYMS:
        out[key] = df[m[key]].values if key in m else None
    out["qty"] = pd.to_numeric(out["qty"], errors="coerce").fillna(1)
    for c in ("thickness", "length", "width", "weight", "total_weight"):
        out[c] = pd.to_numeric(out[c].astype(str).str.replace(",", "."), errors="coerce")
    # derive plate thickness from a profile like PL10*200
    prof = out["profile"].fillna("").astype(str)
    from_prof = prof.str.extract(PLATE_RX)[0].str.replace(",", ".").astype(float)
    out["thickness"] = out["thickness"].fillna(from_prof)
    out["type"] = ["PLATE" if pd.notna(t) else "SECTION" for t in out["thickness"]]
    out = out[(out["part"].notna()) | (out["profile"].notna())]
    out.attrs["column_map"] = m
    return out


def group_partlist(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["grade"] = df["grade"].fillna("-")
    if df["total_weight"].isna().all() and not df["weight"].isna().all():
        df["total_weight"] = df["weight"] * df["qty"]
    df["group"] = [f"PL {t:g} mm" if ty == "PLATE" else str(p).strip()
                   for ty, t, p in zip(df["type"], df["thickness"], df["profile"])]
    agg = df.groupby(["type", "group", "grade"], dropna=False).agg(
        thickness_mm=("thickness", "first"),
        part_marks=("part", "nunique"),
        total_qty=("qty", "sum"),
        total_length_mm=("length", lambda s: (s * df.loc[s.index, "qty"]).sum(min_count=1)),
        total_weight=("total_weight", "sum"),
    ).reset_index()
    return agg.sort_values(["type", "thickness_mm", "group"]).reset_index(drop=True)


def write_grouped(df: pd.DataFrame, path: str):
    summary = group_partlist(df)
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        summary.to_excel(xw, sheet_name="Summary", index=False)
        df2 = df.copy()
        df2["group"] = [f"PL {t:g} mm" if ty == "PLATE" else str(p).strip()
                        for ty, t, p in zip(df2["type"], df2["thickness"], df2["profile"])]
        for grp, sub in df2.groupby("group"):
            name = re.sub(r"[\[\]\*\?/\\:]", "_", str(grp))[:31] or "blank"
            sub.drop(columns=["group"]).dropna(axis=1, how="all").to_excel(
                xw, sheet_name=name, index=False)
    return summary
