"""Raw radar, step 1: does our own processing see slow slides moving, and does it agree with NASA's product where that works?
A measurement on the TRAINING half, not a registered test. Rules fixed 25 Dec 2026, after a 19-slide pilot and before this run:
- Images: OPERA CSLC-S1, 1 Oct 2016 to 30 Sep 2018, the burst flown on the same dates as the slide's DISP-S1 frame.
- Series: radar/own.measure inside the outline against its 60-500 m ring (held-out slides and event sites left out of every shape and ring).
- Ordinary ground: up to CONTROLS copies of the same shape in a window 2.5 km wider than the slide, at least 500 m from every mapped
  slide and closed site.
- USABLE: middle coherence of the shape's cells at least MIN_COH (18 looks of pure noise give about 0.2), at least 40 passes in pieces of 3 or more, and at least MIN_CONTROLS usable copies.
- SEEN MOVING: expected direction in each of the two years, and over both years beyond the middle copy by at least
  10 mm a year and at least 3 robust spreads (1.4826 x MAD, at least 3 mm a year). Each copy is judged the same way against the other copies.
- Two recipes: "short" (up to 3 passes apart, 60 days; the headline) and "long" (up to 8 passes, 120 days). Short pairs can carry a bias
  from wet plants and soil; if it were large, the two recipes would disagree.
Version 2 (same day, after version 1 was read): a third recipe, "downhill" = short pairs read in the downhill range (radar/own.py), added
because simulation showed slides faster than about 350 mm a year being read backwards. Rules unchanged. It is the recipe the second gate uses.
Also from version 2: a pair whose cells agree no better than chance is dropped (version 1 kept them, so its count of slides seen where
NASA is blind is withdrawn). Version 3, after reading version 2: a broken record goes on as a new piece with an unknown offset (project
rule D57) instead of ending; 40 passes are counted over pieces of 3 or more. Nothing else changed.
"""

from __future__ import annotations

import gzip
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight as S
from watchtower.lab import fine_sight as M
from watchtower.loaders import opera_cslc as C
from watchtower.loaders import opera_disp_fine as F
from watchtower.radar import own as O
from watchtower.radar.disp import rebase_segments
from watchtower.suites import slow

OUT = Path("results") / "experiments" / "own_sight_v3.json"
TABLE = Path("results") / "experiments" / "own_sight_v3.sites.csv"
SERIES = Path("radar") / "own"
FIRST, SPLIT, LAST = "20161001", "20171001", "20180930"
CONTROLS, MIN_CONTROLS, MIN_COH, MIN_PASSES, MIN_SPEED = 12, 6, 0.28, 40, 10.0
FAR = 17                       # cells of 30 m: 500 m
RECIPES = {"short": (3, 60, False), "long": (8, 120, False), "downhill": (3, 60, True)}


def lay_out(site: str, x: np.ndarray, y: np.ndarray, epsg: int, rings: dict, closed: list, controls: int = CONTROLS) -> dict:
    """Masks on the 30 m cells: the slide and its copies, each with its ring."""
    from pyproj import Transformer
    t = Transformer.from_crs(4326, epsg, always_xy=True)
    cx, cy = O.cells(x, y)
    lo, la = rings[site][0][0][:2]
    every, shut, me = (np.zeros((len(cy), len(cx)), bool) for _ in range(3))
    for n, rr in rings.items():
        if abs(rr[0][0][0] - lo) < 0.2 and abs(rr[0][0][1] - la) < 0.2:
            m = F.raster([np.column_stack(t.transform(*np.asarray(r, float)[:, :2].T)) for r in rr], cx, cy)
            every |= m
            if n == site:
                me = m
            elif slow.held_out(n):
                shut |= m
    me &= ~shut
    pins = np.zeros_like(every)
    for a, b in closed:
        if abs(a - lo) < 0.2 and abs(b - la) < 0.2:
            px, py = t.transform(a, b)
            pins |= np.hypot(cx[None] - px, cy[:, None] - py) < 500
    ordinary = ~F.grow(every, 1) & ~pins
    shapes, taken = [(me, O.ring_of(me, ordinary, F.grow))], F.grow(every, FAR) | pins
    ii, jj = np.nonzero(me)
    if not len(ii):
        return {"shapes": shapes}
    rng = np.random.default_rng(abs(hash_name(site)))
    for _ in range(40000):
        if len(shapes) > controls:
            break
        a = ii + rng.integers(-ii.min(), me.shape[0] - ii.max())
        b = jj + rng.integers(-jj.min(), me.shape[1] - jj.max())
        if not taken[a, b].any():
            m = np.zeros_like(me)
            m[a, b] = True
            taken = taken | m
            shapes.append((m, O.ring_of(m, ordinary, F.grow)))
    return {"shapes": shapes}


def hash_name(s: str) -> int:
    import hashlib
    return int(hashlib.sha256(f"own:{s}".encode()).hexdigest()[:8], 16)


def read_site(site: str, images: list[dict], box, ex) -> tuple[np.ndarray, np.ndarray, dict, int]:
    ws = [w for w in ex.map(_read, [(g, box) for g in images]) if "z" in w]
    if len(ws) < len(images):
        raise RuntimeError(f"{site}: {len(images) - len(ws)} of {len(images)} images could not be read")
    ws.sort(key=lambda w: w["date"])
    a = ws[0]
    if any(w["z"].shape != a["z"].shape or w["x"][0] != a["x"][0] or w["y"][0] != a["y"][0] for w in ws):
        raise RuntimeError(f"{site}: NASA's grid moved between dates")
    d = np.array([np.datetime64(f"{w['date'][:4]}-{w['date'][4:6]}-{w['date'][6:]}") for w in ws])
    return np.stack([w["z"] for w in ws]), d, a, sum(w["bytes"] for w in ws)


def _read(job):
    g, box = job
    for k in range(4):
        try:
            return C.read_window(g, box)
        except Exception as e:
            err = str(e)
            time.sleep(2 + 6 * k)
    return {"failed": err}


def one_site(site: str, frame: int, los: float, box, images: list[dict], rings: dict, closed: list, ex) -> dict:
    z, d, a, nbytes = read_site(site, images, box, ex)
    shapes = lay_out(site, a["x"], a["y"], a["epsg"], rings, closed)["shapes"]
    out = {"site": site, "frame": frame, "burst": images[0]["burst"], "los": los, "dates": [str(q) for q in d], "cells": int(shapes[0][0].sum()), "bytes": nbytes, "recipes": {}}
    for name, (step, gap, down) in RECIPES.items():
        res = O.measure(z, d, shapes, step, gap, int(np.sign(los)) if down else 0)
        out["recipes"][name] = [{"position": [None if not np.isfinite(v) else round(float(v), 2) for v in r["position"]], "piece": r["piece"].tolist(), "coh": float(np.nanmedian(r["coh"])) if np.isfinite(r["coh"]).any() else 0.0,
                                 "misfit": r["misfit"], "ambiguous": r["ambiguous"]} for r in res]
    return out


def read(data_dir: Path, sites: list[str], workers: int = 12) -> list[dict]:
    from watchtower.lab.places import closed_ground
    if any(slow.held_out(s) for s in sites):
        raise RuntimeError("held-out slides are never read here")
    inv = pd.read_csv(data_dir / "context" / "usgs_slow_landslides.csv").set_index("name")
    rings = outlines(data_dir)
    frames = json.loads((data_dir / F.SLOW / "frames.json").read_text())["by_site"]
    listing = json.loads((data_dir / F.SLOW / "listing.json").read_text())
    closed, out = closed_ground(data_dir)[1], []
    with ProcessPoolExecutor(workers) as ex:
        for s in sites:
            r, f = inv.loc[s], frames[s]
            m = 2500 / 111200
            k = np.cos(np.radians(r.lat))
            im = C.search(r.lon, r.lat)
            b = C.matching_burst(im, {g["sec"][:8] for g in listing[str(f["frame"])]})
            mine = [g for g in im if g["burst"] == b and FIRST <= g["date"][:8] <= LAST]
            if len(mine) < MIN_PASSES:
                out.append({"site": s, "frame": f["frame"], "skipped": f"{len(mine)} images in the window"})
                continue
            try:
                out.append(one_site(s, f["frame"], f["downslope_los"], (r.min_lon - m / k, r.min_lat - m, r.max_lon + m / k, r.max_lat + m), mine, rings, closed, ex))
            except RuntimeError as e:
                out.append({"site": s, "frame": f["frame"], "skipped": str(e)})
    return out


def outlines(data_dir: Path) -> dict:
    gj = json.loads(gzip.decompress((data_dir / "context" / "usgs_slow_landslides.geojson.gz").read_bytes()))
    return {q["properties"]["name"]: q["geometry"]["coordinates"] for q in gj["features"]}


def speeds(dates: np.ndarray, r: dict) -> dict | None:
    """Speed over both years and in each; None if the shape is not usable."""
    p = np.array([np.nan if v is None else v for v in r["position"]], float)
    g = np.array(r["piece"])
    ids, n = np.unique(g[g >= 0], return_counts=True)
    if r["coh"] < MIN_COH or n[n >= 3].sum() < MIN_PASSES:
        return None
    cut = dates < np.datetime64(f"{SPLIT[:4]}-{SPLIT[4:6]}-{SPLIT[6:]}")
    out = {"v": O.line(dates, p, g)[0], "a": O.line(dates[cut], p[cut], g[cut])[0], "b": O.line(dates[~cut], p[~cut], g[~cut])[0]}
    return out if np.isfinite(list(out.values())).all() else None


def seen(me: dict, others: list[dict], sign: float) -> tuple[bool, float]:
    o = np.array([q["v"] for q in others])
    mid = np.median(o)
    z = (me["v"] - mid) / max(1.4826 * np.median(np.abs(o - mid)), 3.0) * np.sign(sign)
    return bool(z >= 3 and abs(me["v"] - mid) >= MIN_SPEED and all(np.sign(me[k]) == np.sign(sign) for k in "vab")), float(z)


def nasa_speed(data_dir: Path, site: str, frame: int, sign: float) -> float:
    with np.load(data_dir / F.OUT / f"F{frame}.npz") as z:
        refs, secs = z["ref"].astype(str).tolist(), z["sec"].astype(str).tolist()
        v = M.series(M.table(z, site), 0, "headline", sign)
    sv, sid = (np.array(q, float) for q in rebase_segments(refs, v.tolist(), secs))
    m = np.isfinite(sv) & np.array([FIRST <= s[:8] <= LAST for s in secs])
    if m.sum() < MIN_PASSES:
        return np.nan
    m &= sid == pd.Series(sid[m]).mode()[0]
    d = np.array([np.datetime64(f"{s[:4]}-{s[4:6]}-{s[6:8]}") for s in secs])
    return O.line(d[m], sv[m])[0] if m.sum() >= MIN_PASSES else np.nan


def summarise(data_dir: Path) -> dict:
    rows, null, drift = [], {r: [] for r in RECIPES}, {r: [] for r in RECIPES}
    skipped = 0
    for p in sorted((data_dir / SERIES).glob("*.json")):
        q = json.loads(p.read_text())
        if "skipped" in q:
            skipped += 1
            continue
        if abs(q["los"]) < S.GOOD_GEOMETRY:
            continue
        d = np.array(q["dates"], "datetime64[D]")
        row = {"site": q["site"], "cells": q["cells"], "los": q["los"], "nasa": nasa_speed(data_dir, q["site"], q["frame"], q["los"])}
        for r in RECIPES:
            res = [speeds(d, k) for k in q["recipes"][r]]
            me, ctl = res[0], [k for k in res[1:] if k]
            row[f"{r}_coh"], row[f"{r}_controls"] = q["recipes"][r][0]["coh"], len(ctl)
            row[f"{r}_ambiguous"] = q["recipes"][r][0]["ambiguous"]
            row[f"{r}_usable"] = me is not None and len(ctl) >= MIN_CONTROLS
            row[f"{r}_speed"] = me["v"] if me else np.nan
            if row[f"{r}_usable"]:
                row[f"{r}_seen"], row[f"{r}_z"] = seen(me, ctl, q["los"])
                null[r].append(np.mean([seen(c, ctl[:i] + ctl[i + 1:], q["los"])[0] for i, c in enumerate(ctl)]))
                drift[r].append(np.median([c["v"] for c in ctl]))
                row[f"{r}_control_spread"] = 1.4826 * np.median(np.abs(np.array([c["v"] for c in ctl]) - drift[r][-1]))
        rows.append(row)
    t = pd.DataFrame(rows)
    fine = pd.read_csv(data_dir / M.SITES).set_index("site")
    t["nasa_seen_ten_years"] = fine.headline_seen.reindex(t.site).astype(str).eq("True").to_numpy()
    t["nasa_usable_ten_years"] = fine.headline_usable.reindex(t.site).astype(str).eq("True").to_numpy()
    doc = {"what": "measurement on the training half, not a registered test", "recipes_tried": len(RECIPES), "headline": "short", "slides": int(len(t)), "skipped": skipped}
    for r in RECIPES:
        u = t[t[f"{r}_usable"].astype(bool)]
        sn = u[f"{r}_seen"].astype(bool)
        both = u[u.nasa.notna()]
        fast = both[both.nasa.abs() >= 15]
        blind = u[~u.nasa_usable_ten_years]
        doc[r] = {"usable": int(len(u)), "seen": int(sn.sum()), "seen_share": float(sn.mean()), "ordinary_ground_share": float(np.mean(null[r])),
                  "middle_drift_of_ordinary_ground_mm_yr": float(np.median(drift[r])), "middle_spread_of_ordinary_ground_mm_yr": float(u[f"{r}_control_spread"].median()),
                  "where_nasa_is_blind": {"usable": int(len(blind)), "seen": int(blind[f"{r}_seen"].astype(bool).sum())},
                  "against_nasa": {"slides": int(len(both)), "rank_correlation": float(both[f"{r}_speed"].rank().corr(both.nasa.rank())),
                                   "middle_difference_mm_yr": float((both[f"{r}_speed"] - both.nasa).median()),
                                   "fast_slides": int(len(fast)), "fast_middle_ratio_ours_over_nasa": float((fast[f"{r}_speed"] / fast.nasa).median())},
                  "fastest": u[sn].assign(q=lambda k: k[f"{r}_speed"].abs()).sort_values("q", ascending=False)[["site", f"{r}_speed", "nasa"]].head(15).round(1).values.tolist()}
    (data_dir / OUT).write_text(json.dumps(S.clean(doc), indent=1, sort_keys=True, allow_nan=False) + "\n")
    t.round(3).to_csv(data_dir / TABLE, index=False)
    return doc


def done(p: Path) -> bool:
    if not p.exists():
        return False
    q = json.loads(p.read_text())
    return "skipped" in q or all("piece" in q["recipes"].get(r, [{}])[0] for r in RECIPES)


def shards(data_dir: Path, n: int = 20) -> list[list[str]]:
    frames = json.loads((data_dir / F.SLOW / "frames.json").read_text())["by_site"]
    todo = [s for s in sorted(frames) if not done(data_dir / SERIES / f"{s}.json")]
    return [todo[i::n] for i in range(min(n, len(todo)))]
