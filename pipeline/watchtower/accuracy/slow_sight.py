"""Registered question slow-sight-v1: of the slow landslides USGS mapped as moving, how many does our chain see moving?

This file holds the frame rule (used before lock, geometry only) and, once locked, the check itself.
The rules are in experiments/drafts/slow-sight-v1.json (then experiments/registered/); this code follows them.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

ID = "slow-sight-v1"
FIRST, LAST = "20160701", "20261130"     # secondary dates read, inclusive (fixed in the registration)
GOOD_GEOMETRY = 0.2                       # share of downslope motion seen; below it the site is reported, not judged


def downslope_los(los_enu: tuple[float, float, float], slope_deg: float, aspect_deg: float) -> float:
    """Signed share of downslope motion along the line of sight (positive = towards the satellite), -1..1."""
    if not all(np.isfinite([*los_enu, slope_deg, aspect_deg])):
        return math.nan
    s, a = math.radians(slope_deg), math.radians(aspect_deg)
    d = (math.sin(a) * math.cos(s), math.cos(a) * math.cos(s), -math.sin(s))
    n = math.sqrt(sum(x * x for x in los_enu)) or math.nan
    return sum(x * y for x, y in zip(d, los_enu)) / n


def choose_frames(static: pd.DataFrame, products: dict[int, int]) -> dict:
    """Per site: the frame that sees the most downslope motion, from NASA's geometry layers only (no movement values).
    Candidates: no layover or shadow at the site, a look vector, slope and aspect, and at least one product in range.
    Ties: more products in range, then the lower frame number."""
    by_site, none = {}, {}
    for sta, g in static.groupby("sta"):
        best = None
        for r in g.itertuples():
            n = int(products.get(int(r.frame), 0))
            if n < 1 or r.layover_shadow != 0 or pd.isna(r.layover_shadow):
                continue
            p = downslope_los((r.los_east, r.los_north, r.los_up), r.slope_deg, r.aspect_deg)
            if not np.isfinite(p):
                continue
            key = (abs(p), n, -int(r.frame))
            if best is None or key > best[0]:
                best = (key, {"frame": int(r.frame), "lon": float(r.lon), "lat": float(r.lat), "downslope_los": round(p, 4),
                              "geometry": "judged" if abs(p) >= GOOD_GEOMETRY else "poor (reported, not judged)",
                              "products": n})
        if best:
            by_site[sta] = best[1]
        else:
            none[sta] = "no frame without layover or shadow, with a look vector, terrain and products in range"
    reads: dict[str, int] = {}
    for c in by_site.values():
        reads[str(c["frame"])] = c["products"]
    return {"rule": "max |downslope share along line of sight|; ties: more products, lower frame", "first": FIRST, "last": LAST,
            "by_site": dict(sorted(by_site.items())), "no_frame": none, "product_reads_by_frame": dict(sorted(reads.items())),
            "geometry_counts": pd.Series([c["geometry"] for c in by_site.values()]).value_counts().to_dict() if by_site else {}}


# ---------------------------------------------------------------- the check (runs once, after lock and full read)

import hashlib  # noqa: E402
import json  # noqa: E402
from math import comb  # noqa: E402
from pathlib import Path  # noqa: E402

from watchtower.experiments import registry as experiments  # noqa: E402
from watchtower.radar.disp import rebase_segments  # noqa: E402
from watchtower.radar.tiles import CELL, GRID, NODATA, SCALE  # noqa: E402

IDEA = "slow-mover-sight"
REG_DIR = Path(__file__).resolve().parents[3] / "experiments" / "registered"
SLOW = Path("radar") / "slow"
CONTEXT = Path("context") / "usgs_slow_landslides.csv"
M_PER_DEG = 111_320.0
# Implementation readings of the registration, written before any movement value was read:
INTERPRETATIONS = [
    "A calendar year counts toward the yearly speeds only if it has at least 10 usable dates AND its fit is defined "
    "(at least one segment inside the year with two or more dates); a year whose segments all hold one date has no speed.",
    "Cell centres are placed from the site's pixel using the block's 30 m pixel and NASA's north-up grid (checked on stored "
    "block corners: y falls 7,680 m per 256 rows); metres are turned into degrees with 111,320 m per degree, scaled by "
    "cos(latitude) east-west. Distance to an outline is to its bounding box.",
    "Wet minus dry (reported, not judged): speed from Nov-Apr dates minus speed from May-Oct dates, each fitted with one "
    "offset per segment and per season, so no offset is carried across a season gap.",
    "The sign test is exact and one-sided: P(at least k positive d_i out of n non-zero d_i) with p = 1/2.",
]


def _fit(t: np.ndarray, y: np.ndarray, groups: np.ndarray) -> float:
    """Least-squares rate (per unit of t) with one free offset per group; NaN if the rate is not defined."""
    ok = np.isfinite(y)
    t, y, groups = t[ok], y[ok], groups[ok]
    if len(t) < 3:
        return math.nan
    u = np.unique(groups)
    X = np.column_stack([t] + [(groups == g).astype(float) for g in u])
    if np.linalg.matrix_rank(X) < X.shape[1]:
        return math.nan
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return float(coef[0])


def series_stats(dates: np.ndarray, mm: np.ndarray, seg: np.ndarray, th: dict) -> dict:
    """Usable rule, speed, yearly speeds and their spread, for one cell's segment-chained series."""
    ok = np.isfinite(mm)
    d, y, s = dates[ok], mm[ok], seg[ok]
    out = {"usable_dates": int(len(d))}
    if not len(d):
        return {**out, "usable": False, "reason": "no usable dates"}
    span = float((d[-1] - d[0]).astype("timedelta64[D]").astype(float) / 365.25)
    years = d.astype("datetime64[Y]").astype(int) + 1970
    t = (d - d[0]).astype("timedelta64[D]").astype(float) / 365.25
    yearly = []
    for yr in np.unique(years):
        m = years == yr
        if m.sum() >= th["min_dates_per_year"]:
            v = _fit(t[m], y[m], s[m])
            if np.isfinite(v):
                yearly.append(v)
    out.update(span_years=round(span, 2), years_with_speed=len(yearly))
    if len(d) < th["min_usable_dates"] or span < th["min_span_years"] or len(yearly) < th["min_years"]:
        why = ("fewer than %d usable dates" % th["min_usable_dates"] if len(d) < th["min_usable_dates"] else
               "spans less than %d years" % th["min_span_years"] if span < th["min_span_years"] else
               "fewer than %d years with a yearly speed" % th["min_years"])
        return {**out, "usable": False, "reason": why}
    v = _fit(t, y, s)
    se = float(np.std(yearly, ddof=1) / math.sqrt(len(yearly)))
    month = (d.astype("datetime64[M]").astype(int) % 12) + 1
    wet = (month >= 11) | (month <= 4)
    season_year = np.where(month >= 11, years + 1, years)            # Nov-Dec belong to the next year's wet season
    g = s * 10000 + season_year * 2 + wet
    vw, vd = _fit(t[wet], y[wet], g[wet]), _fit(t[~wet], y[~wet], g[~wet])
    return {**out, "usable": True, "speed_mm_yr": v, "se_mm_yr": se, "wet_minus_dry_mm_yr": vw - vd}


def seen(st: dict, sign: float, th: dict) -> bool:
    if not st.get("usable") or not np.isfinite(st.get("speed_mm_yr", math.nan)):
        return False
    v, se = st["speed_mm_yr"], st["se_mm_yr"]
    return bool(np.sign(v) == np.sign(sign) and abs(v) >= th["min_speed_mm_yr"] and abs(v) >= th["z"] * se)


def bbox_distance_m(lon: float, lat: float, box: tuple[float, float, float, float]) -> float:
    x0, y0, x1, y1 = box
    dx = max(x0 - lon, 0.0, lon - x1) * M_PER_DEG * math.cos(math.radians(lat))
    dy = max(y0 - lat, 0.0, lat - y1) * M_PER_DEG
    return math.hypot(dx, dy)


def sign_test_p(d: np.ndarray) -> float:
    d = d[d != 0]
    n, k = len(d), int((d > 0).sum())
    return float(sum(comb(n, i) for i in range(k, n + 1)) / 2 ** n) if n else 1.0


def site_series(meta: pd.DataFrame, grids: np.ndarray, th: dict) -> dict:
    """For one site's rows (one frame): segment-chained series for every cell, each minus the block background."""
    meta = meta.sort_values(["reference", "secondary"])
    idx = meta.index.to_numpy()
    r0 = meta.iloc[0]
    si, sj = (int(r0.row) - int(r0.block_row)) // CELL, (int(r0.col) - int(r0.block_col)) // CELL
    ii, jj = np.indices((GRID, GRID))
    far = np.maximum(np.abs(ii - si), np.abs(jj - sj)) > th["background_excludes_within_cells"]
    g = grids[idx].astype(float)
    g[g == NODATA] = np.nan
    g /= SCALE
    nbg = np.isfinite(g[:, far]).sum(axis=1)
    bg = np.where(nbg >= th["min_background_cells"], np.nanmedian(np.where(far, g, np.nan).reshape(len(g), -1), axis=1), np.nan)
    rel = g - bg[:, None, None]
    refs, secs = meta.reference.to_list(), meta.secondary.to_list()
    dates = pd.to_datetime(meta.secondary, format="%Y%m%dT%H%M%SZ").values.astype("datetime64[D]")
    cells = {}
    for i in range(GRID):
        for j in range(GRID):
            sv, sid = rebase_segments(refs, rel[:, i, j].tolist(), secs)
            cells[(i, j)] = (np.array(sv, float), np.array(sid, int))
    return {"dates": dates, "cells": cells, "site_cell": (si, sj), "row": int(r0.row), "col": int(r0.col),
            "block_row": int(r0.block_row), "block_col": int(r0.block_col), "pixel_m": 30.0}


def cell_lonlat(lon: float, lat: float, ss: dict, i: int, j: int, pixel_m: float) -> tuple[float, float]:
    cr = i * CELL + (CELL - 1) / 2 - (ss["row"] - ss["block_row"])
    cc = j * CELL + (CELL - 1) / 2 - (ss["col"] - ss["block_col"])
    return (lon + cc * pixel_m / (M_PER_DEG * math.cos(math.radians(lat))), lat - cr * pixel_m / M_PER_DEG)


def run(data_dir: Path, spec: dict) -> dict:
    th = spec["thresholds"]
    raw = (data_dir / th["frame_choice_file"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != th["frame_choice_sha256"]:
        raise RuntimeError("radar/slow/frames.json changed after the registration was locked")
    choice = json.loads(raw)
    inv = pd.read_csv(data_dir / CONTEXT)
    boxes = [(r.min_lon, r.min_lat, r.max_lon, r.max_lat) for r in inv.itertuples() if pd.notna(r.min_lon)]
    info = inv.set_index("name")
    rows = []
    for f in sorted({c["frame"] for c in choice["by_site"].values()}):
        c = data_dir / SLOW / f"F{f}.csv.gz"
        meta = pd.read_csv(c, dtype={k: str for k in ("sta", "reference", "secondary", "generated", "version")})
        meta = meta[(meta.secondary.str[:8] >= th["first_secondary"]) & (meta.secondary.str[:8] <= th["last_secondary"])]
        with np.load(c.with_name(c.name.replace(".csv.gz", ".npz"))) as z:
            grids = z["displacement"]
        for name, g in meta.groupby("sta"):
            ch = choice["by_site"].get(name)
            if ch is None or ch["frame"] != f:
                continue
            ss = site_series(g, grids, th)
            sign = ch["downslope_los"]
            st = series_stats(ss["dates"], *ss["cells"][ss["site_cell"]], th)
            ctl = []
            for (i, j), (sv, sid) in ss["cells"].items():
                lo, la = cell_lonlat(ch["lon"], ch["lat"], ss, i, j, ss["pixel_m"])
                if min(bbox_distance_m(lo, la, b) for b in boxes) < th["control_min_km_from_outline_bbox"] * 1000:
                    continue
                cs = series_stats(ss["dates"], sv, sid, th)
                if cs["usable"]:
                    ctl.append((seen(cs, sign, th), cs["wet_minus_dry_mm_yr"]))
            rows.append({"site": name, "frame": f, "downslope_los": sign,
                         "geometry": "judged" if abs(sign) >= th["min_geometry_share"] else "poor",
                         "band": "good" if abs(sign) >= 0.5 else ("weak" if abs(sign) >= th["min_geometry_share"] else "poor"),
                         "seen_by": info.loc[name, "seen_by"], "area_m2": info.loc[name, "area_m2"],
                         "block": f"{f}:{ss['block_row']}:{ss['block_col']}", "usable": st["usable"], "reason": st.get("reason", ""),
                         "usable_dates": st["usable_dates"], "speed_mm_yr": st.get("speed_mm_yr"), "se_mm_yr": st.get("se_mm_yr"),
                         "wet_minus_dry_mm_yr": st.get("wet_minus_dry_mm_yr"), "seen": seen(st, sign, th),
                         "controls_usable": len(ctl), "control_share": (float(np.mean([x[0] for x in ctl])) if ctl else None),
                         "control_wet_minus_dry_median": (float(np.nanmedian([x[1] for x in ctl])) if ctl else None)})
    for name in choice["by_site"]:
        if name not in {r["site"] for r in rows}:
            rows.append({"site": name, "frame": choice["by_site"][name]["frame"], "usable": False,
                         "reason": "no radar rows in range", "seen": False, "geometry": choice["by_site"][name]["geometry"].split()[0]})
    df = pd.DataFrame(rows)
    return summarise(df, th) | {"interpretations": INTERPRETATIONS, "sites": df.to_dict("records")}


def summarise(df: pd.DataFrame, th: dict, rng_seed: int = 5) -> dict:
    judged = df[(df.geometry == "judged") & df.usable]
    S = float(judged.seen.mean()) if len(judged) else math.nan
    wc = judged[judged.controls_usable >= th["min_control_cells"]]
    C = float(wc.control_share.mean()) if len(wc) else math.nan
    d = (wc.seen.astype(float) - wc.control_share.astype(float)).to_numpy()
    p = sign_test_p(d)
    if len(judged) < th["min_judged_usable_sites"] or len(wc) < th["min_sites_with_controls"]:
        verdict = "INSUFFICIENT"
    else:
        verdict = "PASS" if (S >= th["pass_seen_share"] and S - C >= th["pass_margin"] and p < th["pass_p"]) else "FAIL"
    rng = np.random.default_rng(rng_seed)

    def boot(x):
        x = np.asarray([v for v in x if v is not None and np.isfinite(v)], float)
        if not len(x):
            return None
        b = [np.median(x[rng.integers(0, len(x), len(x))]) for _ in range(2000)]
        return [round(float(np.median(x)), 2), round(float(np.percentile(b, 2.5)), 2), round(float(np.percentile(b, 97.5)), 2)]

    one = wc.sort_values("site").groupby("block").head(1)
    seen_sites = judged[judged.seen]
    terc = pd.qcut(judged.area_m2.astype(float), 3, labels=["small third", "middle third", "large third"]) if len(judged) >= 3 else None
    return {
        "verdict": verdict, "S_seen_share": S, "C_control_share": C, "S_minus_C": S - C if np.isfinite(S) and np.isfinite(C) else None,
        "sign_test_p": p, "judged_usable_sites": int(len(judged)), "sites_with_controls": int(len(wc)),
        "sites_total": int(len(df)), "blind_sites": int((~df.usable.astype(bool)).sum()),
        "blind_reasons": df[~df.usable.astype(bool)].reason.value_counts().to_dict(),
        "reported": {
            "S_by_seen_by": judged.groupby("seen_by").seen.mean().round(3).to_dict() if len(judged) else {},
            "S_by_area_third": judged.groupby(terc, observed=True).seen.mean().round(3).to_dict() if terc is not None else {},
            "S_by_geometry_band": judged.groupby("band").seen.mean().round(3).to_dict() if len(judged) else {},
            "poor_geometry_sites": df[df.geometry == "poor"][["site", "usable", "seen", "speed_mm_yr"]].to_dict("records"),
            "speed_at_seen_sites_mm_yr": boot(seen_sites.speed_mm_yr.abs()),
            "wet_minus_dry_at_seen_sites_mm_yr": boot(seen_sites.wet_minus_dry_mm_yr),
            "wet_minus_dry_at_their_controls_mm_yr": boot(seen_sites.control_wet_minus_dry_median),
            "one_site_per_block": {"sites": int(len(one)), "S": float(one.seen.mean()) if len(one) else None,
                                   "C": float(one.control_share.mean()) if len(one) else None,
                                   "sign_test_p": sign_test_p((one.seen.astype(float) - one.control_share.astype(float)).to_numpy())},
        },
    }


def ready(data_dir: Path) -> str | None:
    p = data_dir / SLOW / "progress.json"
    if not p.exists():
        return "no movement read yet"
    left = json.loads(p.read_text()).get("reads_left")
    return None if left == 0 else f"radar reads left: {left}"


def run_registered(data_dir: Path, reg_dir: Path = REG_DIR, code_commit: str | None = None) -> list[dict]:
    p = reg_dir / f"{ID}.json"
    if not p.exists():
        return [{"id": ID, "status": "not locked"}]
    reg = experiments.load(reg_dir, ID)
    res = data_dir / "results" / f"{ID}.json"
    if res.exists():
        return [{"id": ID, "status": "done earlier"}]
    wait = ready(data_dir)
    if wait:
        return [{"id": ID, "status": "waiting", "detail": wait}]
    r = run(data_dir, reg["spec"])
    doc = {"id": ID, "spec_hash": reg["spec_hash"], "locked_at": reg["locked_at"], "code_commit": code_commit,
           "pass_bar": reg["spec"]["pass_bar"], "variants_registered_for_idea": experiments.variant_count(reg_dir, IDEA),
           **{k: v for k, v in r.items() if k != "sites"}}
    res.parent.mkdir(parents=True, exist_ok=True)
    res.write_text(json.dumps(doc, indent=1, sort_keys=True, default=lambda o: None if o is None else float(o)) + "\n")
    pd.DataFrame(r["sites"]).to_csv(res.with_suffix(".sites.csv"), index=False)
    return [{"id": ID, "status": "result recorded", "verdict": r["verdict"]}]
