"""Positive control (roadmap Phase 3 gate): can our chain see a slow landslide speed up where others have published it?

Rules: experiments/registered/pc-palos-verdes-v1.json, locked 20 Dec 2026 01:39 UTC before any radar at the points was
read, after review by Claude Fable (handoff D55). Radar: watchtower.loaders.opera_disp_control. Runs once; the stored
result is never replaced.

Implementation choices fixed in code before the radar was read (not in the registration's words; recorded in the result):
- pixel spacing 30 m (NASA DISP-S1 posting), used for the 3 km control distance; cell centres are block-relative;
- speeds are least squares with one free offset per segment; standard error = 1.4826 x MAD of residuals divided by
  sqrt(sum of within-segment squared time deviations), in mm/yr;
- a placebo year with fewer than the minimum usable dates in its window is not computable; criterion D needs at least
  3 of the 5 years computable and the 2023 change larger in size than every computable year.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.experiments import registry as experiments
from watchtower.radar.disp import rebase_segments
from watchtower.radar.tiles import CELL, GRID, site_and_background
from watchtower.suites.tiles import MIN_BACKGROUND_CELLS

REG_DIR = Path(__file__).resolve().parents[3] / "experiments" / "registered"
IDEA = "positive-control-published-case"
PIXEL_M = 30.0
MIN_PLACEBO_YEARS = 3
INTERPRETATIONS = [
    "pixel spacing 30 m for the control distance",
    "speed: least squares with one free offset per segment; SE = 1.4826 x MAD(residuals) / sqrt(within-segment sum of squared time deviations)",
    "placebo year not computable if its window has fewer than the minimum usable dates; D needs at least 3 computable years",
]


def _load(base: Path, frame: int):
    meta = pd.read_csv(base / f"F{frame}.csv.gz", dtype={k: str for k in ("sta", "reference", "secondary", "generated", "version")})
    with np.load(base / f"F{frame}.npz") as z:
        return meta, z["displacement"]


def series_at(meta: pd.DataFrame, grids: np.ndarray, rows: np.ndarray, row: int, col: int) -> pd.DataFrame:
    """Cell (row, col) minus its block background on the given product rows, segment-chained. Columns: date, mm, segment."""
    m = meta.iloc[rows]
    order = np.argsort((m.reference + "|" + m.secondary).to_numpy(), kind="stable")
    m, rows = m.iloc[order], rows[order]
    v = []
    for i, br, bc in zip(rows, m.block_row, m.block_col):
        s, b, n = site_and_background(grids[i], row, col, br, bc, inner=0)
        v.append(s - b if n >= MIN_BACKGROUND_CELLS else math.nan)
    val, seg = rebase_segments(m.reference.to_list(), v, m.secondary.to_list())
    d = pd.to_datetime(m.secondary, format="%Y%m%dT%H%M%SZ").dt.normalize()
    return pd.DataFrame({"date": d.to_numpy(), "mm": val, "segment": seg})


def speed(s: pd.DataFrame, lo: str, hi: str, need: int, exclude: tuple[str, str] | None = None) -> dict | None:
    """Speed (mm/yr) over [lo, hi] with one free offset per segment, its standard error and the dates used."""
    m = (s.date >= lo) & (s.date <= hi) & np.isfinite(s.mm)
    if exclude:
        m &= ~((s.date >= exclude[0]) & (s.date <= exclude[1]))
    g = s[m]
    if len(g) < need:
        return None
    t = (g.date - pd.Timestamp("2000-01-01")).dt.days.to_numpy(float) / 365.25
    segs = sorted(set(g.segment))
    X = np.column_stack([t] + [(g.segment == k).to_numpy(float) for k in segs])
    coef, *_ = np.linalg.lstsq(X, g.mm.to_numpy(float), rcond=None)
    resid = g.mm.to_numpy(float) - X @ coef
    sigma = 1.4826 * float(np.median(np.abs(resid - np.median(resid))))
    ss = sum(float(np.sum((t[(g.segment == k).to_numpy()] - t[(g.segment == k).to_numpy()].mean()) ** 2)) for k in segs)
    se = sigma / math.sqrt(ss) if ss > 0 else math.inf
    return {"v": float(coef[0]), "se": se, "n": int(len(g)), "segments": len(segs)}


def change(s: pd.DataFrame, th: dict) -> dict | None:
    need = th["min_usable_dates_each_period"]
    b, a = speed(s, *th["before_period"], need), speed(s, *th["after_period"], need)
    if not b or not a:
        return None
    return {"before": b, "after": a, "delta": a["v"] - b["v"], "se": math.hypot(a["se"], b["se"])}


def placebo(s: pd.DataFrame, th: dict) -> list[dict]:
    out, need = [], th["min_usable_dates_each_period"]
    lo, hi = th["before_period"]
    for y in th["placebo_years"]:
        w = (f"{y}-{th['placebo_window'][0]}", f"{y}-{th['placebo_window'][1]}")
        a, b = speed(s, *w, need), speed(s, lo, hi, need, exclude=w)
        out.append({"year": y, "delta": (a["v"] - b["v"]) if a and b else None, "n_window": a["n"] if a else 0})
    return out


def run(data_dir: Path, spec: dict) -> dict:
    th = spec["thresholds"]
    frame, z = int(th["frame"]), th["z"]
    base = data_dir / "radar" / "control" / spec["id"]
    meta, grids = _load(base, frame)
    points = [f"pt{i + 1}" for i in range(len(th["points"]))]
    pix = {p: (int(meta[meta.sta == p].row.iloc[0]), int(meta[meta.sta == p].col.iloc[0])) for p in points if (meta.sta == p).any()}
    per, series_rows, plac_rows = [], [], []
    for p in points:
        if p not in pix:
            per.append({"point": p, "lon": th["points"][points.index(p)][0], "lat": th["points"][points.index(p)][1], "read": False})
            continue
        rows = np.flatnonzero((meta.sta == p).to_numpy())
        s = series_at(meta, grids, rows, *pix[p])
        series_rows += [{"point": p, "date": d.date(), "mm": None if not np.isfinite(v) else round(float(v), 2), "segment": int(k)}
                        for d, v, k in zip(s.date, s.mm, s.segment)]
        c = change(s, th)
        pl = placebo(s, th)
        plac_rows += [{"point": p, **r} for r in pl]
        late = s.date >= th["blindness_reported_from"]
        pre = (s.date < th["blindness_reported_from"]) & (s.date >= th["before_period"][0])
        span = s[(s.date < "2023-07-01") & np.isfinite(s.mm)]
        per.append({"point": p, "lon": th["points"][points.index(p)][0], "lat": th["points"][points.index(p)][1], "read": True,
                    "block": [int(meta[meta.sta == p].block_row.iloc[0]), int(meta[meta.sta == p].block_col.iloc[0])],
                    "products": int(len(s)), "change": c, "placebo": pl,
                    "usable_share_before_blindness_date": round(float(np.isfinite(s.mm[pre]).mean()), 3) if pre.any() else None,
                    "usable_share_after_blindness_date": round(float(np.isfinite(s.mm[late]).mean()), 3) if late.any() else None,
                    "total_los_mm_2016_to_mid_2023": round(float(span.mm.iloc[-1] - span.mm.iloc[0]), 1)
                    if len(span) and span.segment.nunique() == 1 else None,
                    "segments_2016_to_mid_2023": int(span.segment.nunique()) if len(span) else 0})

    # negative control: every cell of the points' blocks at least control_min_km from all four points
    controls = []
    for (br, bc) in sorted({tuple(r["block"]) for r in per if r.get("read")}):
        rows = np.flatnonzero(((meta.block_row == br) & (meta.block_col == bc)).to_numpy())
        rows = rows[~meta.iloc[rows].duplicated(["reference", "secondary"]).to_numpy()]   # one row per product for this block
        for i in range(GRID):
            for j in range(GRID):
                rc = (br + i * CELL + CELL / 2, bc + j * CELL + CELL / 2)
                if min(math.hypot(rc[0] - r, rc[1] - c) for r, c in pix.values()) * PIXEL_M < th["control_min_km"] * 1000:
                    continue
                cc = change(series_at(meta, grids, rows, br + i * CELL, bc + j * CELL), th)
                if cc:
                    controls.append({"block_row": br, "block_col": bc, "cell_i": i, "cell_j": j, "before_mm_yr": round(cc["before"]["v"], 2),
                                     "delta_mm_yr": round(cc["delta"], 2)})
    cut = float(np.percentile([abs(c["delta_mm_yr"]) for c in controls], th["control_percentile"])) if controls else math.nan

    enough = [r for r in per if r.get("change")]
    for r in per:
        c = r.get("change")
        if not c:
            r["passes"] = False
            continue
        b = c["before"]
        r["A_moving_away"] = bool(b["v"] < 0 and abs(b["v"]) >= z * b["se"])
        r["B_sped_up"] = bool(c["delta"] < 0 and abs(c["delta"]) >= z * c["se"])
        r["C_beats_control"] = bool(np.isfinite(cut) and abs(c["delta"]) > cut)
        comp = [x["delta"] for x in r["placebo"] if x["delta"] is not None]
        r["D_beats_placebo_years"] = bool(len(comp) >= MIN_PLACEBO_YEARS and all(abs(c["delta"]) > abs(x) for x in comp))
        r["passes"] = r["A_moving_away"] and r["B_sped_up"] and r["C_beats_control"] and r["D_beats_placebo_years"]
    if len(enough) < th["min_points_passing"] or len(controls) < th["min_control_cells"]:
        verdict = "INSUFFICIENT"
    else:
        verdict = "PASS" if sum(r["passes"] for r in per) >= th["min_points_passing"] else "FAIL"
    return {"verdict": verdict, "points_passing": int(sum(r["passes"] for r in per)), "points_with_enough_data": len(enough),
            "control_cells": len(controls), "control_abs_delta_p95_mm_yr": round(cut, 2) if np.isfinite(cut) else None,
            "control_before_speed_mm_yr": {"median": _q(controls, 50), "p5": _q(controls, 5), "p95": _q(controls, 95)},
            "points": per, "interpretations": INTERPRETATIONS, "series": series_rows, "placebo_rows": plac_rows, "controls": controls}


def _q(controls, p):
    return round(float(np.percentile([c["before_mm_yr"] for c in controls], p)), 2) if controls else None


def ready(data_dir: Path, spec: dict) -> str | None:
    p = data_dir / "radar" / "control" / spec["id"] / "progress.json"
    if not p.exists():
        return "no radar read yet"
    prog = json.loads(p.read_text())
    if not prog.get("products_listed"):
        return "NASA lists no product yet"
    return None if prog.get("reads_left") == 0 else f"radar reads left: {prog.get('reads_left')}"


def run_registered(data_dir: Path, reg_dir: Path = REG_DIR, code_commit: str | None = None) -> list[dict]:
    out = []
    for p in sorted(reg_dir.glob("*.json")):
        reg = experiments.load(reg_dir, p.stem)
        spec = reg["spec"]
        if spec["idea"] != IDEA:
            continue
        res = data_dir / "results" / f"{spec['id']}.json"
        if res.exists():
            out.append({"id": spec["id"], "status": "done earlier"})
            continue
        wait = ready(data_dir, spec)
        if wait:
            out.append({"id": spec["id"], "status": "waiting", "detail": wait})
            continue
        r = run(data_dir, spec)
        doc = {"id": spec["id"], "spec_hash": reg["spec_hash"], "locked_at": reg["locked_at"], "code_commit": code_commit,
               "pass_bar": spec["pass_bar"], "variants_registered_for_idea": experiments.variant_count(reg_dir, IDEA),
               **{k: v for k, v in r.items() if k not in ("series", "placebo_rows", "controls")}}
        res.parent.mkdir(parents=True, exist_ok=True)
        res.write_text(json.dumps(doc, indent=1, sort_keys=True, default=str) + "\n")
        pd.DataFrame(r["series"]).to_csv(res.with_suffix(".points.csv"), index=False)
        pd.DataFrame(r["placebo_rows"]).to_csv(res.with_suffix(".placebo.csv"), index=False)
        pd.DataFrame(r["controls"]).to_csv(res.with_suffix(".controls.csv"), index=False)
        out.append({"id": spec["id"], "status": "result recorded", "verdict": r["verdict"]})
    return out
