"""Observability rating v1 (handoff 3.9, D25, D53): can the radar see this site, and could it have seen this event?

Detector-independent. It looks only at whether good radar values exist, how noisy they are, and how the
satellite views the ground. It never looks at whether a detector alerted, so it can be used to sort
events before any detector is scored. Product: cube v2 tiles, site = the site's 480 m cell minus its
7.7 km block (the recipe of registered test 2, inner = 0).

Per site and radar frame:
- products read, and how many gave a usable value; the rest are put down to one cause each:
  site cell decorrelated (fewer than MIN_GOOD good pixels: forest, water, snow, fast motion) or
  too little background. A usable value after a missing ministack join is kept in a new segment
  (radar.disp.rebase_segments): speeds are fitted within segments, offsets between them never guessed.
  How many usable values sit on the one continuous chain (the recipe of the tests already run) is
  reported beside it;
- median coherence at the site pixel;
- noise: robust spread of second differences / sqrt(6) (a straight-line trend drops out).
  For an event site only dates before its warning window are used, so a run-up cannot make a site
  look noisy and push itself out;
- minimum detectable speed change (MDC): the change between the speed over the LEAD_DAYS before a
  date and the speed over the BASELINE_DAYS before that, that would stand Z noise units out, given
  the dates actually present (white-noise assumption; checked against planted signals in the lab);
- viewing geometry: NASA's layover/shadow flag; for landslides, the share of downslope motion the
  satellite sees, |downslope unit vector . line of sight| (from NASA's own DEM and look vector).

Per event (the best frame is the one with most usable dates in the window):
- blind: no frame, no product, layover/shadow at every frame, or no usable date in the window;
- thin: 1 or 2 usable dates in the window, or fewer than MIN_IN_BASELINE in the baseline before it;
- observable: otherwise. MDC and geometry are reported beside it, never folded into the class.

Every constant marked PROPOSED was set before any rating was read. A test that uses this rating cites
RULE and the file's hash (`rule_hash`), and the rating is reviewed before that test locks (handoff D55).
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.radar.tiles import MIN_GOOD
from watchtower.suites.factory import LEAD_DAYS
from watchtower.suites.split import held_out
from watchtower.suites.tiles import MIN_BACKGROUND_CELLS, tile_rows

RULE = "observability-rating/v1"
OUT = Path("results") / "observability"
BASELINE_DAYS = 270     # PROPOSED: the "speed before" window, as in the field's speed-change rules
MIN_IN_WINDOW = 3       # PROPOSED: usable dates needed inside the warning window
MIN_IN_BASELINE = 5     # PROPOSED: usable dates needed in the baseline before it
MIN_FOR_NOISE = 10      # PROPOSED: usable dates needed to estimate noise
Z = 3.0                 # PROPOSED: noise units a change must stand out by to count as detectable
GEOMETRY_BANDS = ((0.5, "good"), (0.2, "weak"), (0.0, "poor"))  # PROPOSED: share of downslope motion seen


RULE_FILES = ("observability/rating.py", "suites/tiles.py", "suites/factory.py", "radar/disp.py", "radar/tiles.py", "radar/static.py")


def rule_hash() -> str:
    """One fingerprint over every file that decides a rating, so a test can lock the exact rule."""
    root = Path(__file__).resolve().parents[1]
    h = hashlib.sha256()
    for f in RULE_FILES:
        h.update(f.encode() + b"\0" + (root / f).read_bytes())
    return h.hexdigest()


# ---------- the maths ----------

def noise_mm(mm: np.ndarray, seg: np.ndarray | None = None) -> float:
    """Robust date-to-date noise in mm: 1.4826 * MAD of second differences / sqrt(6), within segments only.

    NaN if fewer than MIN_FOR_NOISE dates."""
    mm = np.asarray(mm, float)
    seg = np.zeros(len(mm), int) if seg is None else np.asarray(seg)
    if len(mm) < MIN_FOR_NOISE:
        return math.nan
    same = (seg[2:] == seg[1:-1]) & (seg[1:-1] == seg[:-2])
    d2 = np.diff(mm, 2)[same]
    if len(d2) < MIN_FOR_NOISE - 2:
        return math.nan
    return float(1.4826 * np.median(np.abs(d2 - np.median(d2))) / math.sqrt(6))


def _se_speed(t_years: np.ndarray, seg: np.ndarray, sigma: float) -> float:
    """Standard error of one speed (mm/yr) fitted through these dates with one free offset per segment."""
    ss = sum(float(np.sum((t_years[seg == k] - t_years[seg == k].mean()) ** 2)) for k in np.unique(seg) if (seg == k).sum() >= 2)
    return sigma / math.sqrt(ss) if len(t_years) >= 3 and ss > 0 else math.inf


def mdc_mm_yr(dates: np.ndarray, at: np.datetime64, sigma: float, seg: np.ndarray | None = None) -> float:
    """Minimum detectable speed change at date `at`: Z * SE(recent speed - baseline speed). inf if a window is too thin."""
    if not np.isfinite(sigma):
        return math.nan
    seg = np.zeros(len(dates), int) if seg is None else np.asarray(seg)
    t = (dates - at).astype("timedelta64[D]").astype(float) / 365.25
    r = (t > -LEAD_DAYS / 365.25) & (t <= 0)
    b = (t <= -LEAD_DAYS / 365.25) & (t > -(LEAD_DAYS + BASELINE_DAYS) / 365.25)
    return Z * math.hypot(_se_speed(t[r], seg[r], sigma), _se_speed(t[b], seg[b], sigma))


def downslope_sensitivity(los_enu: tuple[float, float, float], slope_deg: float, aspect_deg: float) -> float:
    """Share of downslope motion (along the slope, facing aspect) that shows along the line of sight, 0..1."""
    if not all(np.isfinite([*los_enu, slope_deg, aspect_deg])):
        return math.nan
    s, a = math.radians(slope_deg), math.radians(aspect_deg)
    d = (math.sin(a) * math.cos(s), math.cos(a) * math.cos(s), -math.sin(s))
    n = math.sqrt(sum(x * x for x in los_enu)) or math.nan
    return abs(sum(x * y for x, y in zip(d, los_enu)) / n)


def geometry_band(sens: float) -> str:
    if not np.isfinite(sens):
        return "unknown"
    return next(name for lo, name in GEOMETRY_BANDS if sens >= lo)


# ---------- per site and frame ----------

def _dates(g: pd.DataFrame) -> np.ndarray:
    return pd.to_datetime(g.secondary, format="%Y%m%dT%H%M%SZ").values.astype("datetime64[D]")


def site_frame(frame: int, sta: str, g: pd.DataFrame, event_date: np.datetime64 | None, static: dict | None) -> dict:
    d = _dates(g)
    sv, sg = g.seg_value.to_numpy(float), g.segment.to_numpy(int)
    ok = np.isfinite(sv)                                   # usable: a value, in some segment
    chain = np.isfinite(g.chained.to_numpy(float))         # on the one continuous chain (registered recipe)
    lost_site = ~np.isfinite(g.site_mm.to_numpy(float))
    lost_bg = ~lost_site & (g.bg_n.to_numpy() < MIN_BACKGROUND_CELLS)
    dv, cv, sgv = d[ok], sv[ok], sg[ok]
    if event_date is not None:
        pre = dv <= event_date - np.timedelta64(LEAD_DAYS, "D")
        sigma = noise_mm(cv[pre], sgv[pre])
        at = [event_date]
        win = (d > event_date - np.timedelta64(LEAD_DAYS, "D")) & (d <= event_date)
        base = (d <= event_date - np.timedelta64(LEAD_DAYS, "D")) & (d > event_date - np.timedelta64(LEAD_DAYS + BASELINE_DAYS, "D"))
    else:
        sigma = noise_mm(cv, sgv)
        at, win, base = [], np.zeros(len(d), bool), np.zeros(len(d), bool)
    rolling = [mdc_mm_yr(dv, x, sigma, sgv) for x in dv if x - dv[0] >= np.timedelta64(LEAD_DAYS + BASELINE_DAYS, "D")]
    rolling = [x for x in rolling if np.isfinite(x)]
    at_event = mdc_mm_yr(dv, at[0], sigma, sgv) if at else math.nan
    st = static or {}
    ls = st.get("layover_shadow")
    sens = downslope_sensitivity((st.get("los_east", math.nan), st.get("los_north", math.nan), st.get("los_up", math.nan)),
                                 st.get("slope_deg", math.nan), st.get("aspect_deg", math.nan))
    return {
        "frame": frame, "sta": sta, "products": len(g), "usable": int(ok.sum()), "on_continuous_chain": int(chain.sum()),
        "segments": int(len(np.unique(sgv))) if len(sgv) else 0,
        "lost_site_cell": int(lost_site.sum()), "lost_background": int(lost_bg.sum()),
        "site_good_pixels_median": float(np.median(g.site_good)), "coherence_median": _r(_nanmedian(g.temporal_coherence), 3),
        "first": str(dv[0]) if len(dv) else None, "last": str(dv[-1]) if len(dv) else None,
        "noise_mm": round(sigma, 2) if np.isfinite(sigma) else None,
        "mdc_mm_yr_typical": round(float(np.median(rolling)), 1) if rolling else None,
        "window_products": int(win.sum()), "window_usable": int((win & ok).sum()),
        "window_lost_site_cell": int((win & lost_site).sum()), "window_lost_background": int((win & lost_bg).sum()),
        "baseline_usable": int((base & ok).sum()),
        "window_on_chain": int((win & chain).sum()), "baseline_on_chain": int((base & chain).sum()),
        "mdc_mm_yr_at_event": _r(at_event),
        "layover_shadow": None if ls is None or (isinstance(ls, float) and math.isnan(ls)) else int(ls),
        "slope_deg": _r(st.get("slope_deg")), "aspect_deg": _r(st.get("aspect_deg")),
        "downslope_seen": _r(sens, 2), "geometry": geometry_band(sens),
    }


def _nanmedian(s: pd.Series) -> float:
    x = s.astype(float).to_numpy()
    return float(np.median(x[np.isfinite(x)])) if np.isfinite(x).any() else math.nan


def _r(x, n=1):
    return None if x is None or not np.isfinite(x) else round(float(x), n)


# ---------- per event ----------

def _main_loss(r: dict) -> str:
    if r["window_products"] == 0:
        return "no radar product in the window"
    losses = {"site cell decorrelated": r["window_lost_site_cell"], "too little background": r["window_lost_background"]}
    return max(losses, key=losses.get)


def rate_event(info: dict, rows: list[dict]) -> dict:
    usable = [r for r in rows if r["layover_shadow"] in (None, 0)]
    base = {"hazard": info["hazard"], "type": info.get("type"), "date": info["date"], "frames_listed": len(info.get("frames", [])),
            "frames_read": len(rows), "frames_observable": 0, "best_frame": None, "window_usable": 0, "baseline_usable": 0,
            "mdc_mm_yr_at_event": None, "noise_mm": None, "downslope_seen": None, "geometry": "unknown",
            "observable_on_continuous_chain": False, "class_continuous_chain": "blind"}
    if not info.get("frames"):
        return {**base, "class": "blind", "reason": "no radar frame covers the site"}
    if not rows:
        return {**base, "class": "blind", "reason": "no radar product read at the site"}
    if not usable:
        return {**base, "class": "blind", "reason": "layover or shadow in every frame"}
    obs = [r for r in usable if r["window_usable"] >= MIN_IN_WINDOW and r["baseline_usable"] >= MIN_IN_BASELINE]
    best = max(usable, key=lambda r: (r in obs, r["window_usable"], r["baseline_usable"], -(r["mdc_mm_yr_at_event"] or math.inf)))
    out = {**base, "frames_observable": len(obs), "best_frame": best["frame"], "window_usable": best["window_usable"],
           "baseline_usable": best["baseline_usable"], "mdc_mm_yr_at_event": best["mdc_mm_yr_at_event"], "noise_mm": best["noise_mm"],
           "downslope_seen": best["downslope_seen"] if info["hazard"] == "landslide" else None,
           "geometry": best["geometry"] if info["hazard"] == "landslide" else "n/a"}
    chain_ok = any(r["window_on_chain"] >= MIN_IN_WINDOW and r["baseline_on_chain"] >= MIN_IN_BASELINE for r in usable)
    out["observable_on_continuous_chain"] = chain_ok
    # The same three classes, counting only dates on the one continuous chain (what a continuous-chain recipe can score).
    bc = max(usable, key=lambda r: (r["window_on_chain"], r["baseline_on_chain"]))
    out["class_continuous_chain"] = ("observable" if chain_ok else "blind" if bc["window_on_chain"] == 0 else "thin")
    if best["window_usable"] == 0:
        return {**out, "class": "blind", "reason": f"no usable date in the window: {_main_loss(best)}"}
    if best["window_usable"] < MIN_IN_WINDOW:
        return {**out, "class": "thin", "reason": f"{best['window_usable']} usable date(s) in the window"}
    if best["baseline_usable"] < MIN_IN_BASELINE:
        return {**out, "class": "thin", "reason": "too few usable dates before the window to compare with"}
    return {**out, "class": "observable", "reason": ""}


# ---------- build ----------

def load_static(data_dir: Path) -> dict:
    p = data_dir / "radar" / "tiles" / "static.csv"
    if not p.exists():
        return {}
    s = pd.read_csv(p, dtype={"sta": str})
    return {(int(r.frame), r.sta): r._asdict() for r in s.itertuples(index=False)}


def build(data_dir: Path) -> dict:
    prog = json.loads((data_dir / "radar" / "opera_disp_sites" / "progress.json").read_text())
    sites = prog["sites"]
    static = load_static(data_dir)
    per = []
    for frame, sta, g in tile_rows(data_dir, inner=0):
        info = sites.get(sta)
        ev = np.datetime64(info["date"]) if info else None
        per.append({"kind": "event" if info else "gps", **site_frame(frame, sta, g, ev, static.get((frame, sta)))})
    by_site: dict[str, list] = {}
    for r in per:
        by_site.setdefault(r["sta"], []).append(r)
    events = []
    for sid, info in sorted(sites.items()):
        e = rate_event(info, by_site.get(sid, []))
        events.append({"site": sid, "lat": info["lat"], "lon": info["lon"],
                       "split": "held-out" if held_out(info["lat"], info["lon"], info["date"]) else "training", **e})
    out = data_dir / OUT
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(per).to_csv(out / "sites.csv", index=False)
    ev = pd.DataFrame(events)
    ev.to_csv(out / "events.csv", index=False)
    doc = summary(ev, pd.DataFrame(per), bool(static))
    doc["events_sha256"] = hashlib.sha256((out / "events.csv").read_bytes()).hexdigest()   # a test stores this to freeze its rating
    (out / "rating.json").write_text(json.dumps(doc, indent=1, sort_keys=True, default=str) + "\n")
    return doc


def _counts(s: pd.Series) -> dict:
    return {str(k): int(v) for k, v in s.value_counts().items()}


def summary(ev: pd.DataFrame, per: pd.DataFrame, geometry_read: bool) -> dict:
    obs = ev[ev["class"] == "observable"]
    mdc = obs.mdc_mm_yr_at_event.dropna()
    gps = per[per.kind == "gps"]
    return {
        "rule": RULE, "rule_hash": rule_hash(), "product": "cube v2 tiles, site 480 m cell minus its 7.7 km block",
        "settings": {"lead_days": LEAD_DAYS, "baseline_days": BASELINE_DAYS, "min_in_window": MIN_IN_WINDOW,
                     "min_in_baseline": MIN_IN_BASELINE, "min_for_noise": MIN_FOR_NOISE, "z": Z, "min_good_pixels": MIN_GOOD,
                     "min_background_cells": MIN_BACKGROUND_CELLS, "geometry_bands": [list(b) for b in GEOMETRY_BANDS]},
        "event_sites": int(len(ev)), "by_class": _counts(ev["class"]),
        "by_class_and_hazard": {h: _counts(g["class"]) for h, g in ev.groupby("hazard")},
        "by_class_and_split": {k: _counts(g["class"]) for k, g in ev.groupby("split")},
        "blind_and_thin_reasons": _counts(ev[ev["class"] != "observable"].reason.str.replace(r"\d+ usable", "1-2 usable", regex=True)),
        "observable_seen_from_two_or_more_frames": int((obs.frames_observable >= 2).sum()),
        "observable_on_continuous_chain": int(ev.observable_on_continuous_chain.sum()),
        "by_class_continuous_chain": _counts(ev["class_continuous_chain"]),
        "observable_mdc_mm_yr": {"median": _q(mdc, 50), "p25": _q(mdc, 25), "p75": _q(mdc, 75), "n": int(len(mdc))},
        "geometry_read": geometry_read,
        "observable_landslide_geometry": _counts(obs[obs.hazard == "landslide"].geometry),
        "gps_sites": {"site_frames": int(len(gps)), "noise_mm_median": _q(gps.noise_mm.dropna(), 50),
                      "mdc_mm_yr_typical_median": _q(gps.mdc_mm_yr_typical.dropna(), 50)},
        "caveats": "Detector-independent: a site rated observable can still be missed. MDC assumes independent noise per date "
                   "and is checked against planted signals in the lab. Data delay (radar products appear weeks to months after "
                   "the pass) is not part of this rating; it is scored separately. Fast motion also decorrelates the radar, "
                   "so a fast failure can make its own site 'blind'; that is real blindness, not a data gap.",
    }


def _q(s: pd.Series, p: float):
    return round(float(np.percentile(s, p)), 1) if len(s) else None
