"""The maths league, side by side (memo maths-league-2026-12-20, tracks B, C, D): which method sees the smallest run-up?

Ground: ordinary cells (at least 1 km from every slide outline) in the TRAINING blocks of slow-sight-v1, already read. No
held-out data. Every method watches each cell date by date, as a live system would, using only the past.
Known answers: a run-up is planted in a 2 x 2 cell patch (about 1 km across) ending on the cell's last date: displacement
A x (time/90 days)^3 over the last 90 days, the accelerating shape failure physics predicts, A = 10 to 80 mm.
Fair comparison: blocks are split in two halves; each method's alarm level is set on one half to the owner's budget
(0.01 false alarms per site-year) and tried on the other, both ways round. Catch = an alarm in the last 90 days.
Everything here was fixed before the first run. Output: results/experiments/detector_league_v1.json.
A planted slide is cleaner than a real one, so these catch rates are upper limits, good for ranking methods only.

Added after the first run (23 Dec 2026), because its winner, the failure-shape filter, had been handed the very shape that was
planted: (1) the same test with two shapes it was not built for (a steady ramp, and the 1/(time left) log curve of
Fukuzono's inverse-velocity law); (2) the one-series methods on the REAL failures of the training half of the event suites.
The first run's table is unchanged by these.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight as S
from watchtower.detectors import v0

OUT = Path("results") / "experiments" / "detector_league_v1.json"
AMPS = (10, 20, 40, 80)
OTHER = (("steady ramp", 20), ("steady ramp", 40), ("inverse velocity", 20), ("inverse velocity", 40))
RUNUP = 90
WARM = 425           # days of history every method gets before its first score
BUDGET = 0.01
CELLS_PER_BLOCK = 4
SEED = 21


def _noise(r):
    return 1.4826 * np.median(np.abs(r - np.median(r))) + 1e-6


def matched_filter(t, y, g, c):
    """Fit the past year's line plus the cubic run-up shape; how many error bars is the shape's size?"""
    m = t > t[-1] - RUNUP - 365
    if m.sum() < 15 or (t[m] > t[-1] - RUNUP).sum() < 4:
        return np.nan
    x = t[m] - t[-1]
    X = np.column_stack([np.ones(m.sum()), x, np.clip((x + RUNUP) / RUNUP, 0, None) ** 3])
    b, *_ = np.linalg.lstsq(X, y[m], rcond=None)
    r = y[m] - X @ b
    return abs(b[2]) / (_noise(r) * np.sqrt(np.linalg.inv(X.T @ X)[2, 2]))


def curvature(t, y, g, c):
    """Accelerating creep: the bend in a quadratic through the last 180 days."""
    m = t > t[-1] - 180
    if m.sum() < 8:
        return np.nan
    x = (t[m] - t[-1]) / 180
    X = np.column_stack([np.ones(m.sum()), x, x * x])
    b, *_ = np.linalg.lstsq(X, y[m], rcond=None)
    return abs(b[2]) / (_noise(y[m] - X @ b) * np.sqrt(np.linalg.inv(X.T @ X)[2, 2]))


def critical_slowing(t, y, g, c):
    """Chaos theory: near a tipping point the wobble grows and gets stickier. Log ratio of variance plus rise in memory."""
    a, b = t > t[-1] - 120, (t <= t[-1] - 120) & (t > t[-1] - 420)
    if a.sum() < 7 or b.sum() < 12:
        return np.nan
    def f(k):
        r = y[k] - np.polyval(np.polyfit(t[k], y[k], 1), t[k])
        return np.log(r.var() + 1e-3), float(np.corrcoef(r[1:], r[:-1])[0, 1])
    (va, ra), (vb, rb) = f(a), f(b)
    return va - vb + (ra - rb)


def _depart(t, y):
    return v0.trend_departure(t, y)


def flock(t, y, g, c):
    """Birds in a flock: do the cell and its neighbours leave their track together? Best of the four 2 x 2 patches."""
    i, j = c
    best = np.nan
    for a in (i - 1, i):
        for b in (j - 1, j):
            if a < 0 or b < 0 or a > 14 or b > 14:
                continue
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                p = np.nanmean(g[:, a:a + 2, b:b + 2].reshape(len(g), -1), axis=1)
            k = np.isfinite(p)
            if k.sum() > 20 and k[-1]:
                best = np.fmax(best, _depart(t[k], p[k]))
    return best


def twin(t, y, g, c):
    """Synthetic control (economics): predict the cell from the ten far cells that tracked it best, watch the gap."""
    i, j = c
    ii, jj = np.indices((16, 16))
    far = np.maximum(np.abs(ii - i), np.abs(jj - j)) > 2
    m = t > t[-1] - 425
    G, yy, tt = g[m][:, far], y[m], t[m]
    G = G[:, np.isfinite(G).mean(0) > 0.9]
    if G.shape[1] < 10 or m.sum() < 20:
        return np.nan
    G = np.where(np.isfinite(G), G, np.nanmedian(G, axis=0))
    past = tt <= tt[-1] - 60
    if past.sum() < 15:
        return np.nan
    A, b = G[past] - G[past].mean(0), yy[past] - yy[past].mean()
    r = (A * b[:, None]).sum(0) / (np.sqrt((A ** 2).sum(0) * (b ** 2).sum()) + 1e-9)
    top = np.argsort(-r)[:10]
    A = A[:, top]
    w = np.linalg.solve(A.T @ A + np.trace(A.T @ A) / 10 * np.eye(10), A.T @ b)
    return _depart(tt, yy - (G[:, top] - G[past][:, top].mean(0)) @ w)


def betting(t, y, g, c):
    """Betting maths: a gambler bets each new date against 'this site is quiet'. Score = log of the winnings (restarting)."""
    m = t > t[-1] - 365 - RUNUP
    past = m & (t <= t[-1] - RUNUP)
    if past.sum() < 12 or (m & ~past).sum() < 4:
        return np.nan
    p = np.polyfit(t[past], y[past], 1)
    z = (y - np.polyval(p, t)) / _noise(y[past] - np.polyval(p, t[past]))
    best = -np.inf
    for lam in (-1.0, -0.5, 0.5, 1.0):
        w = 0.0
        for v in z[m & ~past]:
            w = (w + 1) * np.exp(np.clip(lam * v - lam * lam / 2, -30, 30))
        best = max(best, np.log(w + 1e-12))
    return best


one = lambda fn: (lambda t, y, g, c: fn(t, y))  # noqa: E731
METHODS = {"Speed change (detector v0)": one(v0.speed_change), "Recent speed only (baseline)": one(v0.recent_speed),
           "Left its own track": one(v0.trend_departure), "Failure-shape filter": matched_filter, "Bend in the curve": curvature,
           "Chaos: critical slowing down": critical_slowing, "Flock: neighbours move together": flock,
           "Twin site": twin, "Betting against quiet": betting}


def load_cells(data_dir: Path) -> list[dict]:
    th = json.loads((S.REG_DIR / f"{S.ID}.json").read_text())["spec"]["thresholds"]
    choice = json.loads((data_dir / th["frame_choice_file"]).read_text())["by_site"]
    inv = pd.read_csv(data_dir / S.CONTEXT)
    boxes = [(r.min_lon, r.min_lat, r.max_lon, r.max_lat) for r in inv.itertuples() if pd.notna(r.min_lon)]
    rng, out, seen = np.random.default_rng(SEED), [], set()
    for f in sorted({c["frame"] for c in choice.values()}):
        p = data_dir / S.SLOW / f"F{f}.csv.gz"
        meta = pd.read_csv(p, dtype={k: str for k in ("sta", "reference", "secondary", "generated", "version")})
        with np.load(p.with_name(p.name.replace(".csv.gz", ".npz"))) as z:
            grids = z["displacement"]
        for name in sorted(meta.sta.unique()):
            ch = choice[name]
            key = (f, ch["block_row"], ch["block_col"])
            if key in seen or ch["site_cell"] is None:
                continue
            seen.add(key)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ss = S.site_series(meta[meta.sta == name], grids, th, tuple(ch["site_cell"]))
            days = ss["dates"].astype("datetime64[D]").astype(float)
            val = np.full((len(days), 16, 16), np.nan)
            seg = np.full((len(days), 16, 16), -1)
            for (i, j), (sv, sid) in ss["cells"].items():
                val[:, i, j], seg[:, i, j] = sv, sid
            ok = []
            for i in range(1, 14):
                for j in range(1, 14):
                    lo, la = S.cell_lonlat(ch["lon"], ch["lat"], ss, i, j, ss["pixel_m"])
                    if min(S.bbox_distance_m(lo, la, b) for b in boxes) < 1000:
                        continue
                    k = np.isfinite(val[:, i, j])
                    if not k.any():
                        continue
                    ids, n = np.unique(seg[k, i, j], return_counts=True)
                    q = k & (seg[:, i, j] == ids[n.argmax()])
                    if q.sum() >= 80 and np.ptp(days[q]) >= WARM + 365:
                        ok.append((i, j, q))
            if not ok:
                continue
            for x in rng.choice(len(ok), min(CELLS_PER_BLOCK, len(ok)), replace=False):
                i, j, q = ok[x]
                g = np.where(seg[q] == seg[q][:, i:i + 1, j:j + 1], val[q], np.nan)   # neighbours on the same unbroken piece only
                out.append({"block": f"{f}:{key[1]}:{key[2]}", "c": (i, j), "t": days[q], "g": g})
    return out


def scan(cell: dict) -> dict:
    """Every method's score on every date (quiet), and on the last 90 days with each planted run-up."""
    t, g, (i, j) = cell["t"], cell["g"], cell["c"]
    y, res = g[:, i, j], {}
    live = np.nonzero(t - t[0] >= WARM)[0]
    end = live[t[live] > t[-1] - RUNUP]
    u = np.clip((t - t[-1] + RUNUP) / RUNUP, 0, 1)
    lg = -np.log(1 - 0.98 * u)                       # failure falls 2% of the run-up after the last date
    shapes = {**{a: a * u ** 3 for a in AMPS},
              **{(n, a): a * (u if n == "steady ramp" else lg / lg.max()) for n, a in OTHER}}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for name, fn in METHODS.items():
            r = {"quiet": np.array([fn(t[:k + 1], y[:k + 1], g[:k + 1], (i, j)) for k in live], float)}
            for a, add in shapes.items():
                g2 = g.copy()
                g2[:, i:i + 2, j:j + 2] += add[:, None, None]
                y2 = g2[:, i, j]
                r[a] = np.array([fn(t[:k + 1], y2[:k + 1], g2[:k + 1], (i, j)) for k in end], float)
            res[name] = r
    return {"block": cell["block"], "years": float(t[live[-1]] - t[live[0]]) / 365.25, "scores": res}


def alarms(sc, thr):
    on = np.nan_to_num(sc, nan=-np.inf) >= thr
    return int(on[0]) + int((on[1:] & ~on[:-1]).sum()) if len(on) else 0


def level(q: list, years: float) -> float:
    """Lowest alarm level whose alarms per site-year on this quiet ground meet the budget."""
    v = np.concatenate(q)
    allv, lo = np.unique(v[np.isfinite(v)]), 0
    hi = len(allv)
    while lo < hi:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if sum(alarms(s, allv[mid]) for s in q) / years <= BUDGET else (mid + 1, hi)
    return float(allv[lo]) if lo < len(allv) else np.inf


def real_failures(data_dir: Path) -> dict:
    """The one-series methods on the training half's real landslides and eruptions (already opened; never a result)."""
    from watchtower.detectors import evaluate as E
    from watchtower.suites.factory import split
    from watchtower.suites.tiles import tile_series
    train, _ = split(tile_series(data_dir))
    out = {}
    for name in ("Speed change (detector v0)", "Recent speed only (baseline)", "Left its own track", "Failure-shape filter", "Bend in the curve",
                 "Chaos: critical slowing down", "Betting against quiet"):
        fn = METHODS[name]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            sc = [(s, *E.scores(s, lambda t, y, fn=fn: fn(t, y, None, None))) for s in train]
        r = E.score_set(sc, E.calibrate(sc, BUDGET))
        by = {}
        for hz in sorted({s.hazard for s in train if s.kind == "event"}):
            e = E.score_set([x for x in sc if x[0].kind == "event" and x[0].hazard == hz], E.calibrate(sc, BUDGET))["event"]
            by[hz] = {"events": e["suites"], "caught": e["hits"]}
        out[name] = {"events": r["event"]["suites"], "caught": r["event"]["hits"], "by_hazard": by,
                     "false_alarms_per_site_year": r["quiet"]["alarms_per_site_year"], "quiet_site_years": r["quiet"]["site_years"]}
    return out


def run(data_dir: Path, workers: int = 2) -> dict:
    from concurrent.futures import ProcessPoolExecutor
    cells = load_cells(data_dir)
    with ProcessPoolExecutor(workers) as ex:
        R = list(ex.map(scan, cells, chunksize=4))
    blocks = sorted({r["block"] for r in R})
    half = {b: k % 2 for k, b in enumerate(np.random.default_rng(SEED).permutation(blocks))}
    rows = []
    for name in METHODS:
        keys = [*AMPS, *OTHER]
        hits, n, fa, yrs = {a: 0 for a in keys}, 0, 0, 0.0
        for h in (0, 1):
            cal, use = [r for r in R if half[r["block"]] == h], [r for r in R if half[r["block"]] != h]
            thr = level([r["scores"][name]["quiet"] for r in cal], sum(r["years"] for r in cal))
            for r in use:
                n += 1
                fa += alarms(r["scores"][name]["quiet"], thr)
                yrs += r["years"]
                for a in keys:
                    hits[a] += bool((np.nan_to_num(r["scores"][name][a], nan=-np.inf) >= thr).any())
        rows.append({"method": name, "caught": {str(a): round(hits[a] / n, 3) for a in AMPS}, "tried": n,
                     "caught_other_shapes": {f"{s} {a} mm": round(hits[(s, a)] / n, 3) for s, a in OTHER},
                     "level_all_ground": level([r["scores"][name]["quiet"] for r in R], sum(r["years"] for r in R)),
                     "false_alarms_per_site_year": round(fa / yrs, 4), "mean_catch": round(float(np.mean([hits[a] / n for a in AMPS])), 3)})
    rows.sort(key=lambda r: -r["mean_catch"])
    doc = {"title": "Nine ways to spot a run-up, side by side", "kind": "measurement (planted run-ups on training ground)",
           "cells": len(R), "blocks": len(blocks), "site_years": round(sum(r["years"] for r in R), 1), "budget": BUDGET,
           "table": rows, "real_training_failures": real_failures(data_dir) if (data_dir / "radar" / "tiles").exists() else None,
           "caveat": "Planted run-ups are cleaner than real ones: read this as a ranking, not a promise. Catch rates "
                                    "include alarms the quiet ground would have raised in those 90 days anyway (at most about the budget)."}
    p = data_dir / OUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc
