"""Experiment batch 2: measurements on data already read. Same rules as batch 1.

Uses TRAINING-side sites only wherever real events are involved, so the held-out events stay
unseen for future detector tests. Subgroup splits are exploratory by definition.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.detectors import evaluate as E
from watchtower.detectors.v0 import speed_change
from watchtower.lab.batch1 import PILOT, _frames, _t, fit, mad, relative
from watchtower.radar.disp import station_series
from watchtower.suites.factory import suites, synthetic
from watchtower.suites.split import held_out

SITES = Path("radar") / "opera_disp_sites"
OUT = Path("results") / "experiments" / "batch2.json"
YEAR = 365.25
ATLAS_SIZES = (10, 20, 40, 80, 160, 320)   # mm added over 120 days; PROPOSED


def _rate(dates: np.ndarray, mm: np.ndarray) -> float:
    ok = np.isfinite(mm)
    if ok.sum() < 15:
        return np.nan
    t = (dates[ok] - dates[ok][0]).astype("timedelta64[D]").astype(float) / YEAR
    return float(np.polyfit(t, mm[ok], 1)[0]) if t[-1] > 1 else np.nan


def site_vs_surroundings(data_dir: Path) -> pd.DataFrame:
    """Per training event site and frame: speed of site-minus-ring before the event, and the same for each
    ring point against the other three (the control: ground 1.5 km away with no catalogued event)."""
    prog = json.loads((data_dir / SITES / "progress.json").read_text())
    rec = []
    for f in sorted((data_dir / SITES).glob("F*.csv.gz")):
        rows = pd.read_csv(f, dtype={"sta": str, "reference": str, "secondary": str})
        rows["site"] = rows.sta.str.split("~").str[0]
        for site, g in rows.groupby("site"):
            info = prog["sites"].get(site)
            if not info or held_out(info["lat"], info["lon"], info["date"]):
                continue
            w = station_series(g).pivot_table(index="date", columns="sta", values="los_m", aggfunc="first") * 1000
            w = w[w.index <= pd.Timestamp(info["date"])]
            ring = [c for c in w.columns if "~" in c]
            if site not in w or len(ring) < 4 or len(w) < 15:
                continue
            d = w.index.values
            own = _rate(d, (w[site] - w[ring].median(axis=1)).to_numpy())
            ctrl = [_rate(d, (w[r] - w[[x for x in ring if x != r]].median(axis=1)).to_numpy()) for r in ring]
            if np.isfinite(own) and np.isfinite(ctrl).all():
                rec.append({"site": site, "hazard": info["hazard"], "type": info["type"].lower().strip(), "frame": int(f.stem[1:].split(".")[0]),
                            "site_mm_yr": abs(own), "control_median_mm_yr": float(np.median(np.abs(ctrl))),
                            "site_fastest_of_five": bool(abs(own) > np.max(np.abs(ctrl)))})
    d = pd.DataFrame(rec)
    return d.sort_values("site_mm_yr", ascending=False).drop_duplicates("site") if len(d) else d  # one frame per site: where it moves most


def _binom_p(k: int, n: int, p: float) -> float:
    from math import comb
    return float(sum(comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1)))


def m_relative_risk(d: pd.DataFrame) -> dict:
    if d.empty:
        return {"title": "Were damaged sites moving more than their surroundings beforehand?", "headline": "No training event sites with a full ring yet", "numbers": {}}
    k, n = int(d.site_fastest_of_five.sum()), len(d)
    return {"title": "Were damaged sites moving more than their surroundings beforehand?", "audience": "insurers, lenders",
            "headline": f"At {k} of {n} event sites ({k / n:.0%}) the site was moving faster than all four points 1.5 km around it; chance alone gives 20%",
            "numbers": {"sites": n, "site_fastest": k, "share": round(k / n, 3), "chance_share": 0.2, "p_value_one_sided": round(_binom_p(k, n, 0.2), 4),
                        "median_site_mm_yr": round(float(d.site_mm_yr.median()), 2), "median_control_mm_yr": round(float(d.control_median_mm_yr.median()), 2)},
            "caveats": "Training-side sites only. Speed before the event over up to three years, along the radar's view. One test in a batch: "
                       "the p-value is uncorrected and this is exploratory until a registered test confirms it."}


def m_by_type(d: pd.DataFrame) -> dict:
    if d.empty:
        return {"title": "Road embankments versus natural slopes", "headline": "No data yet", "numbers": {}}
    grp = np.where(d.type.str.contains("embankment"), "road embankment failure", np.where(d.hazard == "volcano", "volcano", "natural slide"))
    tab = [{"group": g, "sites": len(x), "site_fastest_of_five": int(x.site_fastest_of_five.sum()), "share": round(float(x.site_fastest_of_five.mean()), 2),
            "median_site_mm_yr": round(float(x.site_mm_yr.median()), 2)} for g, x in d.groupby(grp)]
    return {"title": "Road embankments versus natural slopes: who moves beforehand?", "audience": "road and rail owners",
            "headline": "; ".join(f"{r['group']}: {r['site_fastest_of_five']} of {r['sites']}" for r in tab) + " were the fastest of five (chance 20%)",
            "table": tab, "numbers": {"groups": len(tab)}, "caveats": "A subgroup split of the result above: exploratory, small numbers."}


def m_onset_and_detectability(data_dir: Path) -> tuple[dict, dict]:
    res = json.loads((data_dir / "results" / "p3-speed-change-v0-heldout-v1.json").read_text())
    thr = res["detectors"]["speed_change/v0"]["threshold_from_training"]
    train, _ = suites(data_dir)
    quiet = [s for s in train if s.kind != "synthetic"]
    syn = synthetic(quiet, sizes=ATLAS_SIZES)
    delays, curve = [], {mm: [0, 0] for mm in ATLAS_SIZES}
    for s in syn:
        d, sc = E.scores(s, speed_change)
        hit, _ = E.hit(d, sc, s.dates[-1], thr)
        c = curve[s.meta["added_mm"]]
        c[1] += 1
        c[0] += int(hit)
        if hit:
            on = np.nan_to_num(sc, nan=-np.inf) >= thr
            first = d[on & (d >= s.event_date)]
            if len(first):
                delays.append((s.meta["added_mm"], float((first[0] - s.event_date).astype(float))))
    tab = [{"added_mm_over_120_days": mm, "caught": c[0], "of": c[1], "share": round(c[0] / c[1], 2) if c[1] else None} for mm, c in curve.items()]
    half = next((r["added_mm_over_120_days"] for r in tab if r["share"] is not None and r["share"] >= 0.5), None)
    dl = pd.DataFrame(delays, columns=["mm", "days"])
    atlas = {"title": "Detectability: how big must a speeding-up be before detector v0 sees it?", "audience": "everyone reading a 'no alert'",
             "headline": (f"Half of planted signals are caught only at {half} mm over 120 days or more" if half else
                          f"Even {ATLAS_SIZES[-1]} mm over 120 days is caught less than half the time"),
             "table": tab, "numbers": {"threshold": round(thr, 3), "size_for_half_caught_mm": half},
             "caveats": "Planted on training-side quiet stretches; one false alarm per 100 site-years. A first atlas: one curve for all sites, not yet per site."}
    onset = {"title": "Onset dating: how soon after a movement starts does the detector flag it?", "audience": "forensic engineers, loss adjusters, lawyers",
             "headline": (f"When caught, the flag came a median {dl.days.median():.0f} days after the true start (middle half {dl.days.quantile(.25):.0f}-{dl.days.quantile(.75):.0f} days)"
                          if len(dl) else "Too few planted signals caught to say"),
             "table": [{"added_mm": int(mm), "caught": len(x), "median_days_after_start": round(float(x.days.median()), 0)} for mm, x in dl.groupby("mm")],
             "numbers": {"caught": len(dl)}, "caveats": "Planted signals grow slowly at first, so some delay is built in. Dating precision is limited by the 6-12 day radar spacing."}
    return atlas, onset


def m_triage(data_dir: Path, d: pd.DataFrame) -> dict:
    rates = []
    for _, _, rows in _frames(data_dir):
        r = relative(rows)
        rates += [abs(ft[0]) for sta in r.columns if (ft := fit(_t(r.index), r[sta].to_numpy()))]
    x = np.sort(np.array(rates))[::-1]
    top = lambda q: float(x[: max(1, int(round(q * len(x))))].sum() / x.sum())  # noqa: E731
    return {"title": "Inspection triage: how concentrated is ground movement?", "audience": "asset owners with a fixed inspection budget",
            "headline": f"The fastest 10% of station sites hold {top(0.1):.0%} of all measured movement; the fastest 20% hold {top(0.2):.0%}",
            "numbers": {"series": len(x), "top_10_percent_share": round(top(0.1), 3), "top_20_percent_share": round(top(0.2), 3)},
            "caveats": "Pilot GPS-station sites, straight-line speed relative to the frame. A small, non-random sample of ground."}


WATCH = {"Coso geothermal field": (36.03, -117.77), "Long Valley caldera": (37.70, -118.87)}  # centre lat, lon: Claude's general knowledge, PROPOSED
RADIUS_KM = 20


def m_watch_areas(data_dir: Path) -> dict:
    b1 = json.loads((data_dir / "results" / "experiments" / "batch1.json").read_text()) if (data_dir / "results" / "experiments" / "batch1.json").exists() else None
    prog = json.loads((data_dir / PILOT / "progress.json").read_text())
    pos = {s: (la, lo) for fp in prog["frames"].values() for s, lo, la in fp["stations"]}
    tab = []
    for f, _, rows in _frames(data_dir):
        r = relative(rows)
        mid = r.index[len(r) // 2]
        for sta in r.columns:
            la, lo = pos[sta]
            for name, (cla, clo) in WATCH.items():
                km = float(np.hypot((la - cla) * 111.2, (lo - clo) * 111.2 * np.cos(np.radians(cla))))
                if km > RADIUS_KM:
                    continue
                a, b = r[sta][r.index < mid], r[sta][r.index >= mid]
                fa, fb = fit(_t(a.index), a.to_numpy()), fit(_t(b.index), b.to_numpy())
                if fa and fb:
                    tab.append({"area": name, "sta": sta, "frame": f, "km_from_centre": round(km, 1), "first_half_mm_yr": round(fa[0], 1),
                                "second_half_mm_yr": round(fb[0], 1), "change_mm_yr": round(fb[0] - fa[0], 1)})
    d = pd.DataFrame(tab)
    head = "; ".join(f"{n}: {x.sta.nunique()} stations, median speed change {x.change_mm_yr.median():+.1f} mm/yr between halves of the record" for n, x in d.groupby("area")) if len(d) else "No stations inside the watch areas"
    return {"title": "Geothermal and caldera watch: Coso and Long Valley", "audience": "geothermal operators, volcano observatories",
            "headline": head, "table": d.sort_values(["area", "change_mm_yr"]).to_dict("records") if len(d) else [], "numbers": {"rows": len(d)},
            "caveats": "Line of sight, relative to the frame's stations (many of which sit inside the same area, which mutes a shared signal). "
                       "Area centres are approximate. The July 2019 Ridgecrest earthquakes fall in the first half and their ground jump is not removed. A showcase series, not a finding."}


def run(data_dir: Path) -> dict:
    d = site_vs_surroundings(data_dir)
    atlas, onset = m_onset_and_detectability(data_dir)
    ms = {"relative-risk": m_relative_risk(d), "embankments-vs-slopes": m_by_type(d), "detectability": atlas, "onset-dating": onset,
          "inspection-triage": m_triage(data_dir, d), "watch-areas": m_watch_areas(data_dir)}
    doc = {"batch": 2, "kind": "measurements, not tests", "source": "NASA JPL OPERA DISP-S1 (CC BY 4.0), contains modified Copernicus Sentinel data",
           "measurements": ms}
    out = data_dir / OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, sort_keys=True, default=float) + "\n")
    return doc
