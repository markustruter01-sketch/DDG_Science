"""Measurement for detector 3's design: do known slow landslides speed up more than the ground beside them?

Training half of split slow-v1 only (already read for slow-sight-v1). No pass bar; method fixed here before the numbers
were read. The held-out half is not touched.

For the site cell of every judged usable slide and for its control cells (slow_sight's own rules): speed per water year
(1 Oct to 30 Sep, named by the year it ends), at least 10 usable dates, one offset per segment. Speed-up of a water
year = downslope speed (sign flipped so that downslope is positive) minus the median of ALL EARLIER water years of that
cell, at least 3 of them. Slow-downs (the same size the other way) are counted beside them: noise alone gives as many of
each, so speed-ups minus slow-downs is the part noise cannot explain. Both this and the 240-day rule were added after a
first look at the training numbers (22 Dec 2026), which is allowed for a measurement and must be said.
Matched controls: control cells whose own year-to-year scatter is at least the slide's (steep ground is noisier). Only the past is used, as a live system would.
Reported per threshold: share of slide-years and of control-years with a speed-up at least that big, split by whether
slow-sight-v1 saw the slide moving; and by water year. Slides are resampled by 7.7 km block for the 95% range.
Output: results/experiments/slow_speedups_v1.json.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight as S

OUT = Path("results") / "experiments" / "slow_speedups_v1.json"
THRESHOLDS = (5, 10, 15, 20, 26, 30)   # 26 added after the budget calibration (0.01 alarms per control cell-year)
MIN_PAST = 3
MIN_SPAN_DAYS = 240      # added after the first look: a part-year (2027 was 2 months old) gives a noise speed


def water_year_speeds(dates: np.ndarray, mm: np.ndarray, seg: np.ndarray, min_dates: int = 10) -> dict[int, float]:
    ok = np.isfinite(mm)
    d, y, s = dates[ok], mm[ok], seg[ok]
    if not len(d):
        return {}
    wy = (d + np.timedelta64(92, "D")).astype("datetime64[Y]").astype(int) + 1970
    t = (d - d[0]).astype("timedelta64[D]").astype(float) / 365.25
    out = {}
    for w in np.unique(wy):
        m = wy == w
        if m.sum() >= min_dates and (d[m][-1] - d[m][0]).astype(int) >= MIN_SPAN_DAYS:
            v = S._fit(t[m], y[m], s[m])
            if np.isfinite(v):
                out[int(w)] = v
    return out


def speedups(speeds: dict[int, float], sign: float) -> dict[int, float]:
    out, past = {}, []
    for w in sorted(speeds):
        v = speeds[w] * np.sign(sign)
        if len(past) >= MIN_PAST:
            out[w] = float(v - np.median(past))
        past.append(v)
    return out


def table(data_dir: Path) -> pd.DataFrame:
    spec = json.loads((S.REG_DIR / f"{S.ID}.json").read_text())["spec"]
    th = spec["thresholds"]
    res = pd.read_csv(data_dir / "results" / f"{S.ID}.sites.csv").set_index("site")
    use = res[(res.geometry == "judged") & res.usable.astype(bool)]
    choice = json.loads((data_dir / th["frame_choice_file"]).read_text())["by_site"]
    inv = pd.read_csv(data_dir / S.CONTEXT)
    boxes = [(r.min_lon, r.min_lat, r.max_lon, r.max_lat) for r in inv.itertuples() if pd.notna(r.min_lon)]
    rows = []
    for f, grp in use.groupby("frame"):
        c = data_dir / S.SLOW / f"F{int(f)}.csv.gz"
        meta = pd.read_csv(c, dtype={k: str for k in ("sta", "reference", "secondary", "generated", "version")})
        with np.load(c.with_name(c.name.replace(".csv.gz", ".npz"))) as z:
            grids = z["displacement"]
        for name in grp.index:
            ch = choice[name]
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ss = S.site_series(meta[meta.sta == name], grids, th, tuple(ch["site_cell"]))
            for (i, j), (sv, sid) in ss["cells"].items():
                kind = "slide" if (i, j) == ss["site_cell"] else "control"
                if kind == "control":
                    lo, la = S.cell_lonlat(ch["lon"], ch["lat"], ss, i, j, ss["pixel_m"])
                    if min(S.bbox_distance_m(lo, la, b) for b in boxes) < th["control_min_km_from_outline_bbox"] * 1000:
                        continue
                    if not S.series_stats(ss["dates"], sv, sid, th)["usable"]:
                        continue
                for w, a in speedups(water_year_speeds(ss["dates"], sv, sid), ch["downslope_los"]).items():
                    rows.append((name, use.block[name], bool(use.seen[name]), kind, f"{i}:{j}", w, a))
    return pd.DataFrame(rows, columns=["site", "block", "seen", "kind", "cell", "water_year", "speedup"])


def run(data_dir: Path) -> dict:
    t = table(data_dir)
    rng = np.random.default_rng(9)

    def share(x: pd.DataFrame, thr: float, sgn: int = 1) -> dict:
        blocks = {b: (sgn * g.speedup >= thr).to_numpy() for b, g in x.groupby("block")}
        keys = list(blocks)
        if not keys:
            return {"years": 0}
        k, n = np.array([blocks[b].sum() for b in keys]), np.array([len(blocks[b]) for b in keys])
        idx = rng.integers(0, len(keys), (1000, len(keys)))
        d = k[idx].sum(1) / n[idx].sum(1)
        return {"years": int(n.sum()), "hits": int(k.sum()), "share": round(float(k.sum() / n.sum()), 4),
                "range_95": [round(float(np.quantile(d, a)), 4) for a in (0.025, 0.975)]}

    groups = {"slides_seen": t[(t.kind == "slide") & t.seen], "slides_not_seen": t[(t.kind == "slide") & ~t.seen],
              "slides_all": t[t.kind == "slide"], "controls": t[t.kind == "control"]}
    mad = t.groupby(["site", "kind", "cell"]).speedup.agg(lambda x: np.median(np.abs(x - np.median(x)))).rename("scatter").reset_index()
    sl = mad[mad.kind == "slide"].set_index("site").scatter
    ok = mad[(mad.kind == "control") & (mad.scatter >= mad.site.map(sl))][["site", "cell"]]
    groups["controls_at_least_as_noisy"] = groups["controls"].merge(ok, on=["site", "cell"])
    doc = {"title": "Do known slow landslides speed up more than the ground beside them?", "kind": "measurement (training half only)",
           "sites": {k: int(v.site.nunique()) for k, v in groups.items()},
           "by_threshold_mm_yr": {str(q): {k: share(v, q) for k, v in groups.items()} for q in THRESHOLDS},
           "slow_downs_by_threshold": {str(q): {k: share(v, q, -1) for k, v in groups.items()} for q in THRESHOLDS},
           "by_water_year_at_10": {str(w): {k: share(v[v.water_year == w], 10) for k, v in groups.items()} for w in sorted(t.water_year.unique())},
           "caveat": "Slides count as 'seen' using their whole record, so a slide that sped up is more likely to be in that group: "
                     "the seen group's share is flattered. A speed-up is not a failure; no failure dates are known for these slides."}
    p = data_dir / OUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc
