"""WP1 measurement (build plan 2): with 30 m pixels inside the outline, how many slow slides do we see moving?

A measurement on the TRAINING half, not a registered test. Rules fixed before any 30 m movement value was read (24 Dec 2026):
- Series: median displacement of the good pixels inside the outline minus the median of its 60-500 m ring, chained over NASA's
  reference changes. A pass counts if at least MIN_GOOD of the outline is good (the 10% rule of the 480 m tiles).
- "Usable" and "seen moving" are the functions and thresholds of slow-sight-v1, unchanged.
- Ordinary ground: the same shape moved elsewhere (up to 12 copies per slide), judged with the slide's own expected sign.
- The headline compares the slides slow-sight-v1 judged. Slides it left out because they fill under half a 480 m square are
  reported apart. Three other recipes are reported beside the headline, never instead of it.
Noise: 1.4826 x median |change between passes| / sqrt(2), on ordinary ground, same formula at both sizes.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight as S
from watchtower.loaders import opera_disp_fine as F
from watchtower.radar.disp import rebase_segments

OUT = Path("results") / "experiments" / "fine_sight_v1.json"
SITES = Path("results") / "experiments" / "fine_sight_v1.sites.csv"
MIN_GOOD = 100             # of 1000
RECIPES = {"headline": ("disp_q50", "disp_ring"), "short_wavelength": ("short_q50", "short_ring"),
           "whole_block_reference": ("disp_q50", "disp_far"), "fastest_tenth": (None, "disp_ring")}


def table(z, name: str) -> np.ndarray:
    a = z[name + "_f"].astype(float)
    a[a == F.NODATA] = np.nan
    return a


def series(a: np.ndarray, shape: int, recipe: str, sign: float) -> np.ndarray:
    """Millimetres, slide minus its reference, one value a pass (not yet chained)."""
    k = F.FEATURES.index
    top, ref = RECIPES[recipe]
    top = top or ("disp_q90" if sign > 0 else "disp_q10")
    v = (a[:, shape, k(top)] - a[:, shape, k(ref)]) / 10.0
    return np.where(a[:, shape, k("good")] >= MIN_GOOD, v, np.nan)


def noise(v: np.ndarray, seg: np.ndarray) -> float:
    ok = np.isfinite(v)
    d, s = np.diff(v[ok]), np.diff(seg[ok])
    d = d[s == 0]
    return float(1.4826 * np.median(np.abs(d)) / np.sqrt(2)) if len(d) >= 10 else np.nan


def judge(refs, secs, dates, v, sign, th) -> tuple[dict, float]:
    sv, sid = rebase_segments(refs, v.tolist(), secs)
    sv, sid = np.array(sv, float), np.array(sid, int)
    st = S.series_stats(dates, sv, sid, th)
    return st, noise(sv, sid)


def share(df: pd.DataFrame, col: str) -> dict:
    u = df[df[col + "_usable"].astype(bool)]
    c = u[u[col + "_controls"] > 0]
    s, g = u[col + "_seen"].astype(float).mean(), c[col + "_control_share"].mean()
    return {"slides": int(len(df)), "usable": int(len(u)), "seen": int(u[col + "_seen"].sum()), "seen_share": float(s),
            "ordinary_ground_share": float(g), "slides_with_controls": int(len(c))}


def run(data_dir: Path) -> dict:
    th = json.loads((S.REG_DIR / f"{S.ID}.json").read_text())["spec"]["thresholds"]
    choice = json.loads((data_dir / th["frame_choice_file"]).read_text())["by_site"]
    old = pd.read_csv(data_dir / "results" / f"{S.ID}.sites.csv").set_index("site")
    todo = F.left(data_dir)
    if todo:
        return {"status": "waiting", "products_left": int(sum(todo.values()))}
    rows = []
    for f in sorted({c["frame"] for c in choice.values()}):
        with np.load(data_dir / F.OUT / f"F{f}.npz") as z:
            refs, secs = z["ref"].astype(str).tolist(), z["sec"].astype(str).tolist()
            dates = pd.to_datetime(pd.Series(secs), format="%Y%m%dT%H%M%SZ").values.astype("datetime64[D]")
            for name in [k[:-2] for k in z.files if k.endswith("_f")]:
                a, sign, o = table(z, name), choice[name]["downslope_los"], old.loc[name]
                row = {"site": name, "frame": f, "pixels": int(z[name + "_p"].shape[1]), "downslope_los": sign,
                       "judged_at_480": o.geometry == "judged", "not_judged_because": o.not_judged_because,
                       "seen_by": o.seen_by, "seen_480": bool(o.seen), "usable_480": bool(o.usable), "speed_480": o.speed_mm_yr}
                for r in RECIPES:
                    st, nz = judge(refs, secs, dates, series(a, 0, r, sign), sign, th)
                    ctl = [judge(refs, secs, dates, series(a, k, r, sign), sign, th) for k in range(1, a.shape[1])]
                    use = [(S.seen(c, sign, th), n) for c, n in ctl if c["usable"]]
                    row.update({f"{r}_usable": st["usable"], f"{r}_seen": S.seen(st, sign, th), f"{r}_speed": st.get("speed_mm_yr"),
                                f"{r}_noise": nz, f"{r}_controls": len(use),
                                f"{r}_control_share": float(np.mean([u[0] for u in use])) if use else np.nan,
                                f"{r}_control_noise": float(np.nanmedian([u[1] for u in use])) if use else np.nan})
                rows.append(row)
    df = pd.DataFrame(rows)
    geo = df.downslope_los.abs() >= th["min_geometry_share"]
    mov = df.seen_by.isin(th["judged_seen_by"])
    judged, small = df[df.judged_at_480], df[geo & mov & ~df.judged_at_480]
    both = judged[judged.usable_480 & judged.headline_usable.astype(bool)]
    pair = both[both.seen_480 & both.headline_seen]
    doc = {"what": "measurement on the training half, not a registered test", "recipes_tried": len(RECIPES), "headline_recipe": "headline",
           "same_slides_at_480_m": {"usable": int(judged.usable_480.sum()), "seen": int(judged[judged.usable_480].seen_480.sum()),
                                    "seen_share": float(judged[judged.usable_480].seen_480.mean())},
           "same_slides_at_30_m": {r: share(judged, r) for r in RECIPES},
           "too_small_for_480_m": {r: share(small, r) for r in RECIPES},
           "both_usable": {"slides": int(len(both)), "seen_only_at_30": int((both.headline_seen & ~both.seen_480).sum()),
                           "seen_only_at_480": int((~both.headline_seen.astype(bool) & both.seen_480).sum())},
           "speed_ratio_30_over_480_where_both_see": float((pair.headline_speed / pair.speed_480).median()) if len(pair) else None,
           "noise_mm_on_ordinary_ground": {r: float(df[f"{r}_control_noise"].median()) for r in RECIPES},
           "slides_measured": int(len(df))}
    (data_dir / OUT).parent.mkdir(parents=True, exist_ok=True)
    (data_dir / OUT).write_text(json.dumps(S.clean(doc), indent=1, sort_keys=True, allow_nan=False) + "\n")
    df.round(3).to_csv(data_dir / SITES, index=False)
    return doc
