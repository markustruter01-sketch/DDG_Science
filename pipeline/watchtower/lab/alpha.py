"""WP4 and WP5 (build plan 2): treat slides like stocks. A measurement on the TRAINING half, not a registered test.

Rules fixed on 25 Dec 2026, before any of these numbers were computed:
- Speed of a slide in a water year (Oct to Sep) = straight-line speed of its 30 m outline series (headline recipe of fine_sight), one
  offset per unbroken record, at least 10 passes; turned so that positive = downslope. Slides need |downslope share| >= 0.2.
- Market model, relative: speed_y / usual = 1 + g x (rain_y / usual rain - 1). usual = the median of the slide's EARLIER years, at
  least FLOOR mm/yr. g is pooled over all slides, fitted only on years up to y - 2 (one whole year is dropped between fitting and use).
- Peer effect: the median leftover, the same year, of slides in the same radar frame but another 7.7 km block (at least 3 of them).
- ALPHA_y = speed_y - usual x (1 + g x rain anomaly) - peer effect, divided by the slide's own usual spread (at least FLOOR).
- SURGE in year y + 1: speed at least 2 x usual (usual = median of years up to y, at least FLOOR) AND at least 10 mm/yr above it.
- DARK_y: how far the slide's phase quality against its ring, October to March, fell below its own earlier years. Only these months,
  because NASA fills quality layers in batches of up to about half a year and later months could carry the next year's news.
- Question: ranking the slides of ONE year by a score, how often does a slide that surges next year stand above one that does not
  (AUC, 0.5 = coin toss), averaged over years. Baselines: this year's rain anomaly, and this year's speed over usual.
- A signal is claimed only if the score beats the better baseline and the 95% range of the difference (resampling whole blocks) stays
  above zero. Everything tried is listed; the same sums on ordinary ground are the null.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight as S
from watchtower.lab import fine_sight as M
from watchtower.loaders import gridmet_rain as R
from watchtower.loaders import opera_disp_fine as F
from watchtower.radar.disp import rebase_segments

OUT = Path("results") / "experiments" / "alpha_v1.json"
TABLE = Path("results") / "experiments" / "alpha_v1.years.csv.gz"
FLOOR = 5.0
MIN_PASSES = 10
FIRST_YEAR, LAST_YEAR = 2017, 2026
MIN_EARLIER = 3
SCORES = ("alpha", "dark", "alpha_and_dark", "rain", "last_speed")
BASE = ("rain", "last_speed")


def water_year(d: np.ndarray) -> np.ndarray:
    m = d.astype("datetime64[M]").astype(int)
    return m // 12 + 1970 + ((m % 12) >= 9)


def yearly(data_dir: Path, control: int = 0) -> pd.DataFrame:
    """One row per slide and water year: speed, winter quality ratio, rain. control k: the k-th ordinary-ground copy instead of the slide."""
    choice = json.loads((data_dir / F.SLOW / "frames.json").read_text())["by_site"]
    cells = pd.read_csv(data_dir / R.OUT / "cells.csv").set_index("name").cell
    with np.load(data_dir / R.OUT / "daily.npz") as z:
        day, mm = z["day"], z["mm"].astype(float) / 10
    mm[mm < 0] = np.nan
    ry, k = water_year(day), F.FEATURES.index
    rows = []
    for f in sorted({c["frame"] for c in choice.values()}):
        with np.load(data_dir / F.OUT / f"F{f}.npz") as z:
            refs, secs = z["ref"].astype(str).tolist(), z["sec"].astype(str).tolist()
            dates = pd.to_datetime(pd.Series(secs), format="%Y%m%dT%H%M%SZ").values.astype("datetime64[D]")
            wy, month = water_year(dates), dates.astype("datetime64[M]").astype(int) % 12 + 1
            t = (dates - np.datetime64("2016-01-01")).astype(float) / 365.25
            for name in [q[:-2] for q in z.files if q.endswith("_f")]:
                c = choice[name]
                a = M.table(z, name)
                if abs(c["downslope_los"]) < S.GOOD_GEOMETRY or control >= a.shape[1]:
                    continue
                v = M.series(a, control, "headline", c["downslope_los"]) * np.sign(c["downslope_los"])
                sv, sid = rebase_segments(refs, v.tolist(), secs)
                sv, sid = np.array(sv, float), np.array(sid, int)
                q = a[:, control, k("quality")] / a[:, control, k("quality_ring")]
                rain = mm[:, cells[name]]
                for y in range(FIRST_YEAR, LAST_YEAR + 1):
                    m = (wy == y) & np.isfinite(sv)
                    w = (wy == y) & ((month >= 10) | (month <= 3)) & np.isfinite(q)
                    rr = rain[ry == y]
                    rows.append({"site": name, "block": f"{f}:{c['block_row']}:{c['block_col']}", "frame": f, "year": y,
                                 "speed": S._fit(t[m], sv[m], sid[m]) if m.sum() >= MIN_PASSES else np.nan,
                                 "quality": float(np.median(q[w])) if w.sum() >= 5 else np.nan,
                                 "rain": float(np.nansum(rr)) if np.isfinite(rr).sum() >= 350 else np.nan})
    return pd.DataFrame(rows)


def scored(d: pd.DataFrame) -> pd.DataFrame:
    """Every score at the end of year y from years up to y only, and whether year y + 1 was a surge."""
    sp, rn, ql = (d.pivot(index="site", columns="year", values=c) for c in ("speed", "rain", "quality"))
    info = d.drop_duplicates("site").set_index("site")[["block", "frame"]]
    out, gs = [], {}
    left = {}
    for y in range(FIRST_YEAR + 1, LAST_YEAR + 1):
        early = sp.loc[:, :y - 1]
        usual = early.median(axis=1).clip(lower=FLOOR).where(early.notna().sum(axis=1) >= 1)
        dry = rn[y] / rn.loc[:, :y - 1].mean(axis=1) - 1
        left[y] = pd.DataFrame({"rel": sp[y] / usual - 1, "dry": dry}).dropna()
        fit = pd.concat([left[q] for q in left if q <= y - 2]) if y - 2 >= FIRST_YEAR + 1 else pd.DataFrame()
        g = float((fit.rel.clip(-5, 5) * fit.dry).sum() / (fit.dry ** 2).sum()) if len(fit) >= 30 else 0.0
        gs[y] = g
        n = early.notna().sum(axis=1)
        spread = (1.4826 * (early.sub(early.median(axis=1), axis=0)).abs().median(axis=1)).clip(lower=FLOOR)
        resid = sp[y] - usual * (1 + g * dry)
        r = pd.DataFrame({"resid": resid, "usual": usual, "spread": spread, "n": n, "rain": dry, "speed": sp[y]}).join(info)
        peer = {}
        for s, row in r.iterrows():
            o = r[(r.frame == row.frame) & (r.block != row.block)].resid.dropna()
            peer[s] = float(o.median()) if len(o) >= 3 else 0.0
        r["alpha"] = (r.resid - pd.Series(peer)) / r.spread
        r["last_speed"] = r.speed / r.usual
        r["dark"] = ql.loc[:, :y - 1].median(axis=1) - ql[y]
        if y + 1 <= LAST_YEAR:
            base = sp.loc[:, :y].median(axis=1).clip(lower=FLOOR)
            nxt = sp[y + 1]
            r["surge"] = ((nxt >= 2 * base) & (nxt - base >= 10)).where(nxt.notna())
        else:
            r["surge"] = np.nan
        r = r[r.n >= MIN_EARLIER].assign(year=y)
        r["alpha_and_dark"] = r.alpha.rank(pct=True) + r.dark.rank(pct=True)
        out.append(r.reset_index(names="site"))
    t = pd.concat(out, ignore_index=True)
    t.attrs["g"] = gs
    return t


def auc(x: np.ndarray, hit: np.ndarray) -> float:
    r = pd.Series(x).rank().to_numpy()
    n1, n0 = hit.sum(), (~hit).sum()
    return float((r[hit].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)) if n1 and n0 else np.nan


def by_year(t: pd.DataFrame, score: str) -> float:
    """Mean of the yearly AUCs, each weighted by its number of surges."""
    a, w = [], []
    for _, g in t.groupby("year"):
        h = g.surge.to_numpy(bool)
        v = auc(g[score].to_numpy(float), h)
        if np.isfinite(v):
            a.append(v)
            w.append(h.sum())
    return float(np.average(a, weights=w)) if a else np.nan


def summary(t: pd.DataFrame, draws: int = 1000) -> dict:
    u = t.dropna(subset=["surge", *SCORES])
    out = {"slide_years": int(len(u)), "slides": int(u.site.nunique()), "blocks": int(u.block.nunique()), "surges": int(u.surge.astype(bool).sum()),
           "surge_share_by_year": {int(y): round(float(g.surge.astype(float).mean()), 3) for y, g in u.groupby("year")}}
    if not len(u) or not u.surge.astype(bool).any():
        return out
    auc_ = {s: by_year(u, s) for s in SCORES}
    rng, parts = np.random.default_rng(11), {b: g for b, g in u.groupby("block")}
    names, boots = list(parts), {s: [] for s in SCORES}
    for _ in range(draws):
        b = pd.concat([parts[names[i]] for i in rng.integers(0, len(names), len(names))])
        for s in SCORES:
            boots[s].append(by_year(b, s))
    q = {s: np.array(v) for s, v in boots.items()}
    best = max(BASE, key=lambda s: auc_[s])
    out["auc"] = {s: {"value": auc_[s], "range95": [float(np.nanpercentile(q[s], p)) for p in (2.5, 97.5)]} for s in SCORES}
    out["better_baseline"] = best
    out["beats_better_baseline"] = {s: {"by": auc_[s] - auc_[best], "range95": [float(np.nanpercentile(q[s] - q[best], p)) for p in (2.5, 97.5)],
                                        "signal": bool(np.nanpercentile(q[s] - q[best], 2.5) > 0)} for s in SCORES if s not in BASE}
    top = {}
    for s in SCORES:
        pick = u[u.groupby("year")[s].rank(pct=True) > 0.9]
        top[s] = {"surged": int(pick.surge.astype(bool).sum()), "of": int(len(pick))}
    out["top_tenth"] = top
    a = t.pivot(index="site", columns="year", values="alpha")
    pairs = [a[[y, y + 1]].dropna().rank() for y in a.columns if y + 1 in a.columns]
    rho = [p.iloc[:, 0].corr(p.iloc[:, 1]) for p in pairs if len(p) >= 20]
    out["alpha_this_year_vs_next_rank_correlation"] = float(np.mean(rho)) if rho else None
    return out


def beta(d: pd.DataFrame) -> dict:
    """Does a wetter year mean a faster slide? Slope of relative speed on relative rain, one line through all slide-years."""
    u = d.dropna(subset=["speed", "rain"]).copy()
    g = u.groupby("site")
    u = u[g.speed.transform("size") >= 4]
    g = u.groupby("site")
    usual = g.speed.transform("median").clip(lower=FLOOR)
    y = ((u.speed - g.speed.transform("mean")) / usual).clip(-5, 5)
    x = u.rain / g.rain.transform("mean") - 1
    rng, blocks = np.random.default_rng(3), u.block.unique()
    ix = {b: np.nonzero((u.block == b).to_numpy())[0] for b in blocks}
    yv, xv = y.to_numpy(), x.to_numpy()

    def slope(i):
        return float((xv[i] * yv[i]).sum() / (xv[i] ** 2).sum())
    b = [slope(np.concatenate([ix[blocks[j]] for j in rng.integers(0, len(blocks), len(blocks))])) for _ in range(1000)]
    return {"slides": int(u.site.nunique()), "slide_years": int(len(u)), "extra_speed_per_100pct_extra_rain": slope(np.arange(len(u))),
            "range95": [float(np.percentile(b, p)) for p in (2.5, 97.5)],
            "median_speed_by_year": {int(q): round(float(v), 1) for q, v in u.groupby("year").speed.median().items()},
            "median_rain_mm_by_year": {int(q): round(float(v)) for q, v in u.groupby("year").rain.median().items()}}


def lags(data_dir: Path) -> dict:
    """Movement between two passes against the rain that fell in that gap and in the 1, 2 and 3 gaps before it (12-day windows)."""
    choice = json.loads((data_dir / F.SLOW / "frames.json").read_text())["by_site"]
    cells = pd.read_csv(data_dir / R.OUT / "cells.csv").set_index("name").cell
    with np.load(data_dir / R.OUT / "daily.npz") as z:
        day, mm = z["day"], np.maximum(z["mm"].astype(float), 0) / 10
    run = np.vstack([np.zeros(mm.shape[1]), np.cumsum(mm, 0)])
    per = {"slides": {k: [] for k in range(4)}, "ordinary ground": {k: [] for k in range(4)}}
    for f in sorted({c["frame"] for c in choice.values()}):
        with np.load(data_dir / F.OUT / f"F{f}.npz") as z:
            refs, secs = z["ref"].astype(str).tolist(), z["sec"].astype(str).tolist()
            dates = pd.to_datetime(pd.Series(secs), format="%Y%m%dT%H%M%SZ").values.astype("datetime64[D]")
            for name in [q[:-2] for q in z.files if q.endswith("_f")]:
                sign = choice[name]["downslope_los"]
                if abs(sign) < S.GOOD_GEOMETRY:
                    continue
                a = M.table(z, name)
                for who, shape in (("slides", 0), ("ordinary ground", 1)):
                    if shape >= a.shape[1]:
                        continue
                    sv, sid = rebase_segments(refs, (M.series(a, shape, "headline", sign) * np.sign(sign)).tolist(), secs)
                    sv, sid = np.array(sv, float), np.array(sid, int)
                    ok = np.nonzero(np.isfinite(sv))[0]
                    i, j = ok[:-1], ok[1:]
                    gap = (dates[j] - dates[i]).astype(int)
                    use = (sid[i] == sid[j]) & (gap >= 6) & (gap <= 24)
                    i, j, gap = i[use], j[use], gap[use]
                    if len(i) < 60:
                        continue
                    rate = (sv[j] - sv[i]) / gap * 12
                    e = (dates[j] - day[0]).astype(int)
                    for k in range(4):
                        hi, lo = np.clip(e - 12 * k, 0, len(day)), np.clip(e - 12 * (k + 1), 0, len(day))
                        w = run[hi, cells[name]] - run[lo, cells[name]]
                        if w.std() > 0:
                            per[who][k].append(float(np.corrcoef(pd.Series(rate).rank(), pd.Series(w).rank())[0, 1]))
    return {who: {f"rain {12 * k} to {12 * (k + 1)} days before": {"mean_rank_correlation": float(np.mean(v)), "share_positive": float(np.mean(np.array(v) > 0)),
                                                                   "slides": len(v)} for k, v in d.items() if v} for who, d in per.items()}


def run(data_dir: Path) -> dict:
    d = yearly(data_dir)
    t = scored(d)
    null = yearly(data_dir, control=1)
    doc = {"what": "measurement on the training half, not a registered test", "scores_tried": len(SCORES) - len(BASE), "surge_rule": "next water year at least 2 x usual and at least 10 mm/yr above it",
           "beta": beta(d), "beta_on_ordinary_ground": beta(null), "lags": lags(data_dir), "rain_factor_used_by_year": t.attrs["g"], **summary(t)}
    s0 = scored(null)
    u0 = s0.dropna(subset=["surge"])
    doc["ordinary_ground"] = {"slide_years": int(len(u0)), "false_surges": int(u0.surge.astype(bool).sum())}
    (data_dir / OUT).write_text(json.dumps(S.clean(doc), indent=1, sort_keys=True, allow_nan=False) + "\n")
    t.round(4).to_csv(data_dir / TABLE, index=False)
    return doc
