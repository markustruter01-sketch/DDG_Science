"""WP2, the gate (build plan 2): can this radar see a real run-up at all? Two published cases, two registered positive controls.

gate-mud-creek-v1               one outline (USGS wc476, HELD-OUT half of slow-v1: a counted use), Big Sur, failed 20 May 2017.
gate-rolling-hills-v1           a 330 m box around the published point of the Rolling Hills Estates slide, failed 8 July 2023. Reviewed and NOT
                                locked: too small for 30 m pixels to test (25 Dec 2026).
A control proves the chain can see; it proves nothing about warning skill. Each runs once, reads only the frozen product list in its
registration, and publishes only the numbers below. Rules live in the registrations; this file follows them.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from watchtower.accuracy import slow_sight as S
from watchtower.experiments import registry as experiments
from watchtower.loaders import opera_disp_fine as F
from watchtower.loaders import opera_disp_s1 as pilot
from watchtower.radar.disp import rebase_segments

REG_DIR = S.REG_DIR
IDS = ("gate-mud-creek-v1", "gate-rolling-hills-v1")


def listing_sha(products: list[dict]) -> str:
    return hashlib.sha256(json.dumps(products, sort_keys=True).encode()).hexdigest()


def day(s: str) -> np.datetime64:
    return np.datetime64(f"{s[:4]}-{s[4:6]}-{s[6:8]}")


def read_gate(g: dict, sites: list[tuple[str, dict]]) -> dict:
    """Worker: one product. Features of every shape, and the single pixels of every shape."""
    import h5py

    from watchtower.radar.remote import bytes_fetched, open_remote
    f = open_remote(g["url"], pilot.BLOCK)
    try:
        with h5py.File(f, "r") as h:
            out = {name: from_file(h, name, lay) for name, lay in sites}
    except Exception as e:
        raise RuntimeError(f"{type(e).__name__}: {e}") from None
    finally:
        nbytes = bytes_fetched(f)
        f.close()
    return {"frame": g["frame"], "rows": [{"ref": g["ref"], "sec": g["sec"], "sites": out}], "bytes": nbytes}


def from_file(h, name: str, lay: dict) -> tuple[np.ndarray, np.ndarray]:
    window = F.windows(h)
    a = {k: window(k, *lay["window"]) for k in F.LAYERS}
    shapes = F.cached_shapes(name, lay)
    return F.measure(a, shapes, lay["ordinary"]), np.stack([F.good_mm(a, i, j) for i, j, *_ in shapes])


def real(a: np.ndarray) -> np.ndarray:
    a = a.astype(float)
    a[a == F.NODATA] = np.nan
    return a


def chained(refs, secs, v) -> tuple[np.ndarray, np.ndarray]:
    sv, sid = rebase_segments(refs, np.asarray(v, float).tolist(), secs)
    return np.array(sv, float), np.array(sid, int)


def pct_beaten(x: float, controls: np.ndarray) -> float:
    """Share of controls that are LESS extreme (more extreme = more negative: away from the satellite)."""
    c = controls[np.isfinite(controls)]
    return float((c > x).mean()) if len(c) and np.isfinite(x) else float("nan")


# ------------------------------------------------------------------------------------------------ Mud Creek: one outline


def outline_stats(dates, v, seg, th) -> dict:
    """Movement over the whole window and the change of speed at th['split'], on one unbroken record."""
    ok = np.isfinite(v)
    if not ok.any():
        return {"usable": False}
    ids, n = np.unique(seg[ok], return_counts=True)
    ok &= seg == ids[n.argmax()]
    t, y = dates[ok], v[ok]
    early = t < np.datetime64(th["split"])
    out = {"passes_before_split": int(early.sum()), "passes_after_split": int((~early).sum())}
    if early.sum() < th["min_passes_each_side"] or (~early).sum() < th["min_passes_each_side"]:
        return {**out, "usable": False}
    yr = (t - t[0]).astype(float) / 365.25
    fits = []
    for m in (early, ~early):
        c = np.polyfit(yr[m], y[m], 1)
        r = y[m] - np.polyval(c, yr[m])
        s = 1.4826 * np.median(np.abs(r - np.median(r)))
        fits.append((c[0], s / np.sqrt(((yr[m] - yr[m].mean()) ** 2).sum())))
    k = th["ends_median_of"]
    return {**out, "usable": True, "moved_mm": float(np.median(y[-k:]) - np.median(y[:k])), "speed_before": float(fits[0][0]),
            "speed_after": float(fits[1][0]), "speed_change": float(fits[1][0] - fits[0][0]),
            "speed_change_se": float(np.hypot(fits[0][1], fits[1][1])), "last_pass": str(t[-1])}


def judge_outline(refs, secs, feats: np.ndarray, th: dict) -> dict:
    """feats [pass, shape, feature]; shape 0 is the slide."""
    dates = np.array([day(s) for s in secs])
    k, a = F.FEATURES.index, real(feats)
    rows = []
    for n in range(a.shape[1]):
        v = (a[:, n, k("disp_q50")] - a[:, n, k("disp_ring")]) / 10.0
        v = np.where(a[:, n, k("good")] >= th["min_good_permille"], v, np.nan)
        rows.append(outline_stats(dates, *chained(refs, secs, v), th))
    me, ctl = rows[0], [r for r in rows[1:] if r["usable"]]
    out = {"slide": me, "controls_usable": len(ctl)}
    dark = {}
    late = dates >= np.datetime64(th["split"])
    for name, key in (("phase_quality", "quality"), ("phase_similarity", "similarity"), ("good_pixels", "good")):
        with np.errstate(all="ignore"):
            ratio = a[:, :, k(key)] / a[:, :, k(key + "_ring")]
            drop = np.array([np.nanmedian(r[late]) - np.nanmedian(r[~late]) if np.isfinite(r[late]).any() and np.isfinite(r[~late]).any()
                             else np.nan for r in ratio.T])
        dark[name] = {"change_in_ratio_to_ring": float(drop[0]), "share_of_controls_less_dark": pct_beaten(drop[0], drop[1:])}
    out["reported_going_dark"] = dark
    if not me["usable"] or len(ctl) < th["min_controls"]:
        return {**out, "verdict": "INSUFFICIENT"}
    return {**out, **bars(me, ctl, th)}


def bars(me: dict, ctl: list[dict], th: dict) -> dict:
    """The four registered bars, the same for every reader of this gate."""
    moved, change = (np.array([r[q] for r in ctl]) for q in ("moved_mm", "speed_change"))
    tests = {"A_moved_enough": me["moved_mm"] <= -th["min_moved_mm"], "A_beats_controls": pct_beaten(me["moved_mm"], moved) >= th["beat_share"],
             "B_sped_up_3se": me["speed_change"] <= -th["z"] * me["speed_change_se"],
             "B_beats_controls": pct_beaten(me["speed_change"], change) >= th["beat_share"]}
    return {"tests": tests, "beats_controls": {"moved": pct_beaten(me["moved_mm"], moved), "speed_change": pct_beaten(me["speed_change"], change)},
            "controls_5th_percentile": {"moved_mm": float(np.percentile(moved, 5)), "speed_change": float(np.percentile(change, 5))},
            "verdict": "PASS" if all(tests.values()) else "FAIL"}


# ------------------------------------------------------------------------------------------------ Rolling Hills: a box of single pixels


def box_change(dates, series: np.ndarray, segs: np.ndarray, year: int, th: dict) -> float:
    """Most negative pixel change in one box, winter to June of one year. series [pass, pixel]."""
    a = (dates >= np.datetime64(f"{year - 1}-{th['winter'][0]}")) & (dates <= np.datetime64(f"{year}-{th['winter'][1]}"))
    b = (dates >= np.datetime64(f"{year}-{th['june'][0]}")) & (dates <= np.datetime64(f"{year}-{th['june'][1]}"))
    vals = []
    for p in range(series.shape[1]):
        ok = np.isfinite(series[:, p])
        i, j = ok & a, ok & b
        if i.sum() >= th["min_winter_passes"] and j.sum() >= th["min_june_passes"] and len(set(segs[i, p]) | set(segs[j, p])) == 1:
            vals.append(np.median(series[j, p]) - np.median(series[i, p]))
    return float(min(vals)) if len(vals) >= th["min_pixels"] else float("nan")


def judge_box(refs, secs, feats: np.ndarray, px: np.ndarray, th: dict) -> dict:
    """px [pass, shape, pixel]; box 0 is the site."""
    dates = np.array([day(s) for s in secs])
    ring = real(feats)[:, :, F.FEATURES.index("disp_ring")]
    rel = (real(px) - ring[:, :, None]) / 10.0
    changes = np.full((rel.shape[1], len(th["years"])), np.nan)
    for n in range(rel.shape[1]):
        ch = [chained(refs, secs, rel[:, n, p]) for p in range(rel.shape[2])]
        v, s = np.stack([c[0] for c in ch], 1), np.stack([c[1] for c in ch], 1)
        changes[n] = [box_change(dates, v, s, y, th) for y in th["years"]]
    k = th["years"].index(th["failure_year"])
    me, ctl = changes[0, k], changes[1:, k]
    other = {str(y): changes[0, q] for q, y in enumerate(th["years"]) if q != k}
    known = [v for v in other.values() if np.isfinite(v)]
    out = {"site_change_mm": float(me), "same_box_other_years_mm": other, "controls_usable": int(np.isfinite(ctl).sum()),
           "controls_5th_percentile_mm": float(np.nanpercentile(ctl, 5)) if np.isfinite(ctl).any() else None,
           "beats_controls": pct_beaten(me, ctl)}
    if not np.isfinite(me) or np.isfinite(ctl).sum() < th["min_controls"] or len(known) < th["min_other_years"]:
        return {**out, "verdict": "INSUFFICIENT"}
    tests = {"A_moved_enough": me <= -th["min_moved_mm"], "B_beats_controls": out["beats_controls"] >= th["beat_share"],
             "C_beats_every_other_year": me < min(known)}
    return {**out, "tests": tests, "verdict": "PASS" if all(tests.values()) else "FAIL"}


# ------------------------------------------------------------------------------------------------ run once


def layout(data_dir: Path, spec: dict, x, y, wkt: str) -> dict:
    """Outlines, coordinates and the grid only."""
    import gzip

    from pyproj import CRS, Transformer

    from watchtower.lab.places import closed_ground
    from watchtower.suites import slow
    th = spec["thresholds"]
    t = Transformer.from_crs(4326, CRS.from_wkt(wkt), always_xy=True)
    gj = json.loads(gzip.decompress((data_dir / "context" / "usgs_slow_landslides.geojson.gz").read_bytes()))
    lo, la = th["point"]
    rings = {q["properties"]["name"]: [np.column_stack(t.transform(*np.asarray(r, float)[:, :2].T)) for r in q["geometry"]["coordinates"]]
             for q in gj["features"] if abs(q["geometry"]["coordinates"][0][0][0] - lo) < 0.5 and abs(q["geometry"]["coordinates"][0][0][1] - la) < 0.5}
    name = th["outline"] or "box"
    if not th["outline"]:
        px, py = t.transform(lo, la)
        i, j = int(round((y[0] - py) / 30)), int(round((px - x[0]) / 30))
        h = th["box_half_pixels"]
        w, e, n, s = x[j - h] - 15, x[j + h] + 15, y[i - h] + 15, y[i + h] - 15
        rings[name] = [np.array([[w, n], [e, n], [e, s], [w, s], [w, n]])]
    elif slow.held_out(name) != th["outline_is_held_out"]:
        raise RuntimeError("the registration misstates which half this outline is in")
    _, pts = closed_ground(data_dir)
    near = [p for p in pts if abs(p[0] - lo) < 0.5 and abs(p[1] - la) < 0.5]
    closed = np.column_stack(t.transform(*np.array(near).T)) if near else np.zeros((0, 2))
    return F.layout_site(name, rings, x, y, closed, controls=th["controls_sought"], pad_blocks=th["pad_blocks"])


def run_one(data_dir: Path, reg: dict, header_reader, reader=read_gate, workers: int = pilot.WORKERS, budget_s: float = 50 * 60) -> dict:
    from watchtower.loaders.opera_disp_tiles import run_pool
    th = reg["spec"]["thresholds"]
    products = th["products"]
    if listing_sha(products) != th["products_sha256"]:
        raise RuntimeError("the product list differs from its registered hash")
    hdr = header_reader(products[0])
    lay = layout(data_dir, reg["spec"], hdr["x"], hdr["y"], hdr["wkt"])
    rows, done = {}, 0
    for _ in range(3):                                        # NASA sometimes answers 502; the same list, again
        todo = [g for g in products if (g["ref"], g["sec"]) not in rows]
        if not todo:
            break
        new, failures, n, _b = run_pool([(g, [("gate", lay)]) for g in todo], reader, workers, budget_s / 3)
        done += n
        rows.update({(r["ref"], r["sec"]): r["sites"]["gate"] for q in new.values() for r in q})
    if len(rows) < len(products):
        raise RuntimeError(f"only {len(rows)} of {len(products)} files could be read; nothing judged, nothing published")
    keys = sorted(rows)
    refs, secs = [k[0] for k in keys], [k[1] for k in keys]
    feats, px = np.stack([rows[k][0] for k in keys]), np.stack([rows[k][1] for k in keys])
    res = judge_outline(refs, secs, feats, th) if th["outline"] else judge_box(refs, secs, feats, px, th)
    return {**res, "passes_read": len(keys), "pixels_in_shape": int(px.shape[2]), "control_shapes_laid_out": int(px.shape[1] - 1)}


def run_registered(data_dir: Path, header_reader=None, reader=read_gate, reg_dir: Path = REG_DIR, code_commit: str | None = None) -> list[dict]:
    from watchtower.loaders.opera_disp_slow import read_header
    out = []
    for i in IDS:
        res = data_dir / "results" / f"{i}.json"
        if not (reg_dir / f"{i}.json").exists():
            out.append({"id": i, "status": "not locked"})
            continue
        reg = experiments.load(reg_dir, i)
        if res.exists():
            out.append({"id": i, "status": "done earlier"})
            continue
        r = run_one(data_dir, reg, header_reader or read_header, reader)
        doc = {"id": i, "spec_hash": reg["spec_hash"], "locked_at": reg["locked_at"], "code_commit": code_commit, "pass_bar": reg["spec"]["pass_bar"],
               "variants_registered_for_idea": experiments.variant_count(reg_dir, reg["spec"]["idea"]), **r}
        res.write_text(json.dumps(S.clean(doc), indent=1, sort_keys=True, allow_nan=False) + "\n")
        out.append({"id": i, "status": "result recorded", "verdict": r["verdict"]})
    return out


def products_for(frame: int, lon: float, lat: float, first: str, last: str, search=None) -> list[dict]:
    """The frozen list for a draft: latest version of every pass in the window (names and dates only)."""
    from watchtower.loaders.opera_disp_s1 import SHORT_NAME
    from watchtower.radar import cmr
    gs = cmr.latest_versions((search or cmr.search)(SHORT_NAME, (lon - .01, lat - .01, lon + .01, lat + .01)))
    return [{k: g[k] for k in ("name", "url", "frame", "ref", "sec", "version", "gen")} for g in gs
            if g["frame"] == frame and first <= g["sec"][:8] <= last]


