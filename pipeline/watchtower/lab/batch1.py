"""Experiment batch 1: MEASUREMENTS on radar data already read (pilot frames, California).

These are descriptive measurements, not pass/fail tests: each reports numbers with its method
fixed here before the numbers were looked at (experiments/program.json). Anything surprising is
labelled exploratory until a registered test confirms it on fresh data.

Common basis: per frame, each station's chained line-of-sight series minus the median of all
stations on that date ("relative to the frame's stations"). That removes NASA's moving
reference point and any signal the whole frame shares, so only LOCAL differences remain.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.radar.disp import station_series

PILOT = Path("radar") / "opera_disp_s1"
OUT = Path("results") / "experiments" / "batch1.json"
TS = "%Y%m%dT%H%M%SZ"
YEAR = 365.25


def _frames(data_dir: Path):
    prog = json.loads((data_dir / PILOT / "progress.json").read_text())
    for f, fp in prog["frames"].items():
        p = data_dir / PILOT / f"F{f}.csv.gz"
        if p.exists():
            rows = pd.read_csv(p, dtype={c: str for c in ("sta", "reference", "secondary", "version", "generated")})
            yield int(f), fp, rows


def relative(rows: pd.DataFrame, only: set | None = None) -> pd.DataFrame:
    """dates x stations, mm, each date minus the median over stations (needs half the stations present)."""
    s = station_series(rows if only is None else rows[rows.sta.isin(only)])
    w = s.pivot_table(index="date", columns="sta", values="los_m", aggfunc="first") * 1000
    ok = w.notna().sum(axis=1) >= max(3, w.shape[1] // 2)
    return w[ok].sub(w[ok].median(axis=1), axis=0)


def _t(idx) -> np.ndarray:
    return (idx - pd.Timestamp("2016-01-01")).days.to_numpy(float) / YEAR


def fit(t: np.ndarray, v: np.ndarray):
    """Least squares: level, rate (mm/yr), yearly cycle. Returns (rate, amplitude, peak_month, residuals)."""
    ok = np.isfinite(v)
    if ok.sum() < 30:
        return None
    A = np.column_stack([np.ones(ok.sum()), t[ok], np.sin(2 * np.pi * t[ok]), np.cos(2 * np.pi * t[ok])])
    c, *_ = np.linalg.lstsq(A, v[ok], rcond=None)
    res = np.full(len(v), np.nan)
    res[ok] = v[ok] - A @ c
    amp = float(np.hypot(c[2], c[3]))
    peak = (np.arctan2(c[2], c[3]) / (2 * np.pi)) % 1.0 * 12  # month number 0-12 from 1 Jan
    return float(c[1]), amp, float(peak), res


def mad(x) -> float:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    return float(1.4826 * np.median(np.abs(x - np.median(x)))) if len(x) else float("nan")


def m_latency(data_dir: Path, today: pd.Timestamp | None = None) -> dict:
    today = today or pd.Timestamp.now(tz="UTC").tz_localize(None)
    lag, newest = [], {}
    for f, _, rows in _frames(data_dir):
        u = rows.drop_duplicates("secondary")
        sec, gen = pd.to_datetime(u.secondary, format=TS), pd.to_datetime(u.generated, format=TS)
        newest[f] = sec.max()
        recent = sec >= sec.max() - pd.Timedelta(days=180)  # the live stream, not the bulk-made archive
        lag += list(((gen - sec).dt.total_seconds() / 86400)[recent])
    x = np.array(lag)
    age = sorted((today - d).days for d in newest.values())
    return {"title": "How late does NASA's radar product arrive?", "audience": "emergency managers, every user",
            "headline": f"Products from the last six months were made a median {np.median(x):.0f} days after the satellite pass "
                        f"(range {x.min():.0f}-{x.max():.0f}); the newest data we can read today is {age[0]}-{age[-1]} days old",
            "numbers": {"products": len(x), "median_days": round(float(np.median(x)), 1), "min_days": round(float(x.min()), 1),
                        "max_days": round(float(x.max()), 1), "newest_data_age_days": age},
            "caveats": "Time from satellite pass to the file's stated production time, for passes in each frame's last 180 days. "
                       "A warning cannot arrive sooner than the data does."}


def m_noise_and_hops(data_dir: Path) -> dict:
    six, twelve, across, within = [], [], [], []
    for f, _, rows in _frames(data_dir):
        r = relative(rows)
        ref = rows.drop_duplicates("secondary").assign(d=lambda x: pd.to_datetime(x.secondary, format=TS)).set_index("d")["reference"]
        t = _t(r.index)
        gap = np.diff(r.index.values).astype("timedelta64[h]").astype(float) / 24
        hop = (ref.reindex(r.index).values[1:] != ref.reindex(r.index).values[:-1])
        for sta in r.columns:
            ft = fit(t, r[sta].to_numpy())
            if ft is None:
                continue
            d = np.diff(ft[3])
            six += list(d[(gap > 4.5) & (gap < 6.5) & ~hop]); twelve += list(d[(gap > 10.5) & (gap < 12.5) & ~hop])
            across += list(d[hop & (gap < 12.5)]); within += list(d[~hop & (gap < 12.5)])
    return {"title": "NASA product self-audit: is 6-day data noisier, and does the reference change leave a mark?", "audience": "NASA, radar specialists",
            "headline": f"Date-to-date scatter {mad(six):.1f} mm at 6-day spacing vs {mad(twelve):.1f} mm at 12-day; "
                        f"{mad(across):.1f} mm across a reference change vs {mad(within):.1f} mm otherwise",
            "numbers": {"scatter_mm_6_day": round(mad(six), 2), "n_6_day": len(six), "scatter_mm_12_day": round(mad(twelve), 2), "n_12_day": len(twelve),
                        "scatter_mm_across_reference_change": round(mad(across), 2), "n_across": int(np.isfinite(across).sum()),
                        "scatter_mm_within": round(mad(within), 2)},
            "caveats": "Scatter of date-to-date changes after removing each station's trend and yearly cycle; robust (MAD-based)."}


def m_seasonal_and_rates(data_dir: Path) -> tuple[dict, dict]:
    rec = []
    for f, fp, rows in _frames(data_dir):
        r = relative(rows)
        t = _t(r.index)
        for sta in r.columns:
            ft = fit(t, r[sta].to_numpy())
            if ft:
                rec.append({"frame": f, "sta": sta, "rate_mm_yr": round(ft[0], 2), "yearly_swing_mm": round(2 * ft[1], 1), "peak_month": round(ft[2], 1)})
    d = pd.DataFrame(rec)
    big = d.sort_values("yearly_swing_mm", ascending=False).head(8)
    seasonal = {"title": "Seasonal breathing: how much does the ground rise and fall each year?", "audience": "water managers, agriculture",
                "headline": f"Median yearly swing {d.yearly_swing_mm.median():.1f} mm along the radar's view; largest {big.iloc[0].yearly_swing_mm:.0f} mm at {big.iloc[0].sta}",
                "numbers": {"series": len(d), "median_swing_mm": round(float(d.yearly_swing_mm.median()), 1)}, "table": big.to_dict("records"),
                "caveats": "Relative to the other stations in the frame, so a swing the whole region shares is invisible here. "
                           "Radar weather effects also have a yearly cycle; not separated."}
    yrs = 20 / d.rate_mm_yr.abs().clip(lower=1e-6)
    shelf = {"title": "Coordinate shelf life: how long until a survey mark has moved 20 mm relative to its neighbours?", "audience": "surveyors, construction, precision agriculture",
             "headline": f"{(yrs <= 5).mean():.0%} of station series pass 20 mm within 5 years, {(yrs <= 10).mean():.0%} within 10",
             "numbers": {"series": len(d), "share_within_5_years": round(float((yrs <= 5).mean()), 3), "share_within_10_years": round(float((yrs <= 10).mean()), 3),
                         "median_abs_rate_mm_yr": round(float(d.rate_mm_yr.abs().median()), 2)},
             "table": d.reindex(d.rate_mm_yr.abs().sort_values(ascending=False).index).head(8).to_dict("records"),
             "caveats": "Line-of-sight movement relative to the frame's stations, straight-line rate over the whole record. 20 mm is an example tolerance, PROPOSED."}
    return seasonal, shelf


def m_forecast_skill(data_dir: Path) -> dict:
    horizons, err = (30, 90, 180, 365), {}
    for f, _, rows in _frames(data_dir):
        r = relative(rows)
        days = (r.index - r.index[0]).days.to_numpy(float)
        for sta in r.columns:
            v = r[sta].to_numpy()
            for i in range(len(v)):
                if days[i] < 2 * YEAR or i % 10:   # origins: every 10th radar date after two years of history
                    continue
                past = np.isfinite(v[: i + 1])
                last = v[: i + 1][past][-3:]
                yr = past & (days[: i + 1] > days[i] - YEAR)
                if len(last) < 3 or yr.sum() < 10:
                    continue
                slope, icpt = np.polyfit(days[: i + 1][yr], v[: i + 1][yr], 1)
                for h in horizons:
                    m = np.abs(days - (days[i] + h)) <= 9
                    if not np.isfinite(v[m]).any():
                        continue
                    truth = np.nanmedian(v[m])
                    e = err.setdefault(h, {"nothing_changes": [], "same_speed_continues": []})
                    e["nothing_changes"].append(abs(np.median(last) - truth))
                    e["same_speed_continues"].append(abs(slope * (days[i] + h) + icpt - truth))
    table = [{"days_ahead": h, "forecasts": len(e["nothing_changes"]), "typical_miss_mm_nothing_changes": round(float(np.median(e["nothing_changes"])), 2),
              "typical_miss_mm_same_speed": round(float(np.median(e["same_speed_continues"])), 2)} for h, e in sorted(err.items())]
    best = table[-1]
    return {"title": "How predictable is the ground? (hindcast baselines)", "audience": "infrastructure owners, insurers, modellers",
            "headline": f"A year ahead, 'nothing changes' is typically off by {best['typical_miss_mm_nothing_changes']} mm and "
                        f"'same speed continues' by {best['typical_miss_mm_same_speed']} mm",
            "table": table, "numbers": {"forecasts_at_365_days": best["forecasts"]},
            "caveats": "Hindcast on past data, quiet GPS-station sites only. These are the baselines any model must beat; the forward (registered-in-advance) league is not started."}


def m_up_east(data_dir: Path) -> dict:
    los = pd.read_csv(data_dir / PILOT / "los.csv", dtype={"sta": str})
    fr = {f: (fp, rows) for f, fp, rows in _frames(data_dir)}
    out = []
    asc = [f for f, (fp, _) in fr.items() if (fp.get("geometry") or {}).get("orbit_pass_direction", "").lower().startswith("asc")]
    desc = [f for f in fr if f not in asc]
    for a in asc:
        for d in desc:
            common = set(fr[a][1].sta) & set(fr[d][1].sta)
            if len(common) < 6:
                continue
            ra, rd = relative(fr[a][1], common), relative(fr[d][1], common)
            for sta in sorted(common):
                fa, fd = fit(_t(ra.index), ra[sta].to_numpy()) if sta in ra else None, fit(_t(rd.index), rd[sta].to_numpy()) if sta in rd else None
                la, ld = los[(los.frame == a) & (los.sta == sta)], los[(los.frame == d) & (los.sta == sta)]
                if not fa or not fd or la.empty or ld.empty:
                    continue
                G = np.array([[la.iloc[0].los_east, la.iloc[0].los_up], [ld.iloc[0].los_east, ld.iloc[0].los_up]], float)
                east, up = np.linalg.solve(G, np.array([fa[0], fd[0]]))
                out.append({"sta": sta, "frames": f"{a}+{d}", "up_mm_yr": round(float(up), 2), "east_mm_yr": round(float(east), 2)})
    d = pd.DataFrame(out)
    if d.empty:
        return {"title": "Up/down and east/west from two radar directions", "headline": "No station is seen from both directions yet", "numbers": {}}
    top = d.reindex(d.up_mm_yr.abs().sort_values(ascending=False).index).head(10)
    return {"title": "Up/down and east/west movement from combining the two radar directions", "audience": "engineers, water managers, insurers",
            "headline": f"{len(d)} stations seen from both directions; fastest relative sinking {d.up_mm_yr.min():.1f} mm/yr at {d.loc[d.up_mm_yr.idxmin()].sta}, "
                        f"fastest rising {d.up_mm_yr.max():.1f} mm/yr at {d.loc[d.up_mm_yr.idxmax()].sta}",
            "numbers": {"stations": len(d), "median_abs_up_mm_yr": round(float(d.up_mm_yr.abs().median()), 2)}, "table": top.to_dict("records"),
            "caveats": "Relative to the shared stations' median. North-south movement is assumed zero (radar barely sees it); where the ground moves north-south this is wrong. Not yet checked against GPS."}


def m_station_candidates(data_dir: Path) -> dict:
    v4 = data_dir / "results" / "experiments" / "gps_audit_v4.json"
    if v4.exists():  # audit, 20 Dec 2026: candidates are only meaningful once bad daily GPS solutions are dropped
        d = json.loads(v4.read_text())
        tab = [{"sta": c["sta"], "window": k.replace("p2-radar-gps-", ""), "radar_minus_gps_mm_yr": c["radar_minus_gps_mm_yr"], "pairs": c["pairs"]}
               for k, w in d["windows"].items() for c in w["candidates"]]
        names = sorted({r["sta"] for r in tab})
        dropped = ", ".join(f"{k} ({v})" for k, v in d["bad_days_dropped"].items()) or "none"
        return {"title": "GPS audit from space: stations where radar and GPS disagree", "audience": "geodesists, earthquake scientists, surveyors",
                "headline": f"With bad GPS days dropped, {len(names)} of {d['stations_fetched']} stations disagree with radar by more than 5 mm/yr "
                            f"against five or more neighbours: {', '.join(names) or 'none'}",
                "numbers": {"stations_checked": d["stations_fetched"], "candidates": len(names)}, "table": tab,
                "caveats": "Candidates to examine, not verdicts. Correction (audit, 20 Dec 2026): this list used to show SAWC at about 60 mm/yr. "
                           "That was one bad daily GPS solution (about 4 km off), not ground movement and not a faulty antenna. "
                           f"Bad days dropped, by station: {dropped}. Rates are plain least squares; jumps and seasons are not removed."}
    rec = []
    for p in sorted((data_dir / "results").glob("p2-radar-gps-*.pairs.csv")):
        pr = pd.read_csv(p, dtype={"sta_a": str, "sta_b": str})
        long = pd.concat([pr.assign(sta=pr.sta_a, r=pr.residual_mm_yr), pr.assign(sta=pr.sta_b, r=-pr.residual_mm_yr)])
        g = long.groupby(["frame", "sta"]).r.agg(["median", "count"]).reset_index()
        rec.append(g.assign(window=p.stem.replace("p2-radar-gps-", "").replace(".pairs", "")))
    d = pd.concat(rec)
    flag = d[(d["count"] >= 5) & (d["median"].abs() > 5)].sort_values("median", key=np.abs, ascending=False)
    tab = [{"sta": r.sta, "frame": int(r.frame), "window": r.window, "radar_minus_gps_mm_yr": round(float(r["median"]), 1), "pairs": int(r["count"])} for _, r in flag.iterrows()]
    names = sorted(set(flag.sta))
    return {"title": "GPS audit from space: stations where radar and GPS disagree", "audience": "geodesists, earthquake scientists, surveyors",
            "headline": f"{len(names)} of {d.sta.nunique()} stations disagree with radar by more than 5 mm/yr against five or more neighbours: {', '.join(names) or 'none'}",
            "numbers": {"stations_checked": int(d.sta.nunique()), "candidates": len(names)}, "table": tab,
            "caveats": "Candidates to examine, not verdicts. GPS equipment changes and earthquake jumps are NOT yet removed; the radar window is 90 m, the antenna a point."}


def run(data_dir: Path) -> dict:
    seasonal, shelf = m_seasonal_and_rates(data_dir)
    ms = {"data-delay": m_latency(data_dir), "nasa-self-audit": m_noise_and_hops(data_dir), "seasonal-breathing": seasonal,
          "coordinate-shelf-life": shelf, "forecast-baselines": m_forecast_skill(data_dir), "up-east": m_up_east(data_dir),
          "gps-audit-candidates": m_station_candidates(data_dir)}
    doc = {"batch": 1, "kind": "measurements, not tests", "area": "four pilot radar frames, eastern California, 2016-2026",
           "source": "NASA JPL OPERA DISP-S1 (CC BY 4.0), contains modified Copernicus Sentinel data", "measurements": ms}
    out = data_dir / OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, sort_keys=True, default=float) + "\n")
    return doc
