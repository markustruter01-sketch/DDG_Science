"""Phase 2: does NASA's radar agree with GPS? Station-pair relative velocities along the line of sight.

The bar is NASA's own DISP-S1 requirement: line-of-sight displacement rates with an uncertainty of
5 mm/yr or better over 0.1-50 km, based on four years of data, for at least 80% of cases
(Staniewicz et al., arXiv 2511.12051, section V, read 19 Dec 2026). NASA validates it with
GPS station pairs; so does this check.

Method (locked in the registrations under experiments/registered/ before any result existed):
1. Radar, per station and frame: displacement (good pixels of a 3x3 window, median) minus the
   product's solid-earth-tide layer, chained across ministacks (watchtower.radar.disp.rebase).
   Velocity = least-squares slope over the window's secondary dates.
2. GPS, per station: daily east/north/up from Nevada Geodetic Lab, projected onto the line of sight
   with the look vector at the station's pixel. Velocity = least-squares slope over the window.
   GPS values are used in the run only and never published; only velocities are.
3. Pairs: stations in the same frame 0.1-50 km apart. Residual = (radar_a - radar_b) - (gps_a - gps_b).
   Differencing within a frame cancels NASA's moving reference pixel and the shared plate motion.
No seasonal or step terms are fitted, in either. Nothing is tuned on the result.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.experiments import registry as experiments
from watchtower.radar.disp import station_series as radar_series

VERSION = "radar_gps/1"
IDEA = "radar-gps-agreement"
REG_DIR = Path(__file__).resolve().parents[3] / "experiments" / "registered"
RADAR = Path("radar") / "opera_disp_s1"


def km(lon1, lat1, lon2, lat2) -> float:
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def decyear(ts: pd.Series) -> np.ndarray:
    y = ts.dt.year
    start = pd.to_datetime(y.astype(str) + "-01-01")
    end = pd.to_datetime((y + 1).astype(str) + "-01-01")
    return (y + (ts - start) / (end - start)).to_numpy(dtype=float)


def slope(t: np.ndarray, v: np.ndarray) -> float:
    ok = np.isfinite(t) & np.isfinite(v)
    return float(np.polyfit(t[ok], v[ok], 1)[0]) if ok.sum() >= 2 else math.nan


def run(data_dir: Path, spec: dict, gps_fetch) -> dict:
    """Compute one registered check. gps_fetch(sta) -> DataFrame with date, decyear, e0, east, n0, north, u0, up."""
    th = spec["thresholds"]
    start, end = pd.Timestamp(th["window"][0]), pd.Timestamp(th["window"][1]) + pd.Timedelta(days=1)
    prog = json.loads((data_dir / RADAR / "progress.json").read_text())
    los = pd.read_csv(data_dir / RADAR / "los.csv", dtype={"sta": str})
    stations, pairs = [], []
    gps_cache: dict[str, pd.DataFrame | None] = {}
    for frame in spec["frames"]:
        fp = prog["frames"][str(frame)]
        rows = pd.read_csv(data_dir / RADAR / f"F{frame}.csv.gz", dtype={"sta": str, "reference": str, "secondary": str})
        rs = radar_series(rows)
        in_win = rs[(rs.date >= start) & (rs.date < end)]
        n_products = rows.loc[(pd.to_datetime(rows.secondary, format="%Y%m%dT%H%M%SZ") >= start)
                              & (pd.to_datetime(rows.secondary, format="%Y%m%dT%H%M%SZ") < end), "secondary"].nunique()
        got = {}
        for sta, lon, lat in fp["stations"]:
            rec = {"frame": frame, "sta": sta, "lon": lon, "lat": lat, "radar_mm_yr": None, "gps_mm_yr": None,
                   "radar_epochs": 0, "gps_days": 0, "excluded": ""}
            lv = los[(los.frame == frame) & (los.sta == sta)]
            s = in_win[in_win.sta == sta]
            rec["radar_epochs"] = int(s.los_m.notna().sum())
            if lv.empty or lv.iloc[0][["los_east", "los_north", "los_up"]].isna().any():
                rec["excluded"] = "no look vector"
            elif int(lv.iloc[0]["layover_shadow"] or 0) != 0:
                rec["excluded"] = "layover or shadow at station"
            elif rec["radar_epochs"] < th["min_radar_epoch_fraction"] * n_products:
                rec["excluded"] = f"radar epochs {rec['radar_epochs']} of {n_products} (chain break or masking)"
            else:
                if sta not in gps_cache:
                    try:
                        gps_cache[sta] = gps_fetch(sta)
                    except Exception as e:  # recorded per station
                        gps_cache[sta] = None
                        rec["excluded"] = f"GPS fetch failed: {type(e).__name__}"
                g = gps_cache[sta]
                if g is not None:
                    g = g[(g.date >= start) & (g.date < end)]
                    rec["gps_days"] = len(g)
                    if len(g) < th["min_gps_days"]:
                        rec["excluded"] = f"GPS days {len(g)} below {th['min_gps_days']}"
                    else:
                        e, n, u = (float(lv.iloc[0][c]) for c in ("los_east", "los_north", "los_up"))
                        gl = e * (g.e0 + g.east) + n * (g.n0 + g.north) + u * (g.u0 + g.up)
                        rec["gps_mm_yr"] = round(1000 * slope(g.decyear.to_numpy(float), gl.to_numpy(float)), 3)
                        rec["radar_mm_yr"] = round(1000 * slope(decyear(s.date), s.los_m.to_numpy(float)), 3)
                        got[sta] = rec
            stations.append(rec)
        names = sorted(got)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                d = km(got[a]["lon"], got[a]["lat"], got[b]["lon"], got[b]["lat"])
                if th["pair_km"][0] <= d <= th["pair_km"][1]:
                    rr = got[a]["radar_mm_yr"] - got[b]["radar_mm_yr"]
                    gg = got[a]["gps_mm_yr"] - got[b]["gps_mm_yr"]
                    pairs.append({"frame": frame, "sta_a": a, "sta_b": b, "km": round(d, 2), "radar_mm_yr": round(rr, 3),
                                  "gps_mm_yr": round(gg, 3), "residual_mm_yr": round(rr - gg, 3)})
    return summarise(spec, pd.DataFrame(stations), pd.DataFrame(pairs))


def summarise(spec: dict, stations: pd.DataFrame, pairs: pd.DataFrame) -> dict:
    th = spec["thresholds"]

    def stats(p: pd.DataFrame) -> dict:
        r = p["residual_mm_yr"].abs() if len(p) else pd.Series(dtype=float)
        return {"pairs": int(len(p)), "within_bar": int((r <= th["residual_mm_yr"]).sum()),
                "fraction_within_bar": round(float((r <= th["residual_mm_yr"]).mean()), 4) if len(p) else None,
                "median_abs_residual_mm_yr": round(float(r.median()), 3) if len(p) else None,
                "rms_residual_mm_yr": round(float(np.sqrt((p["residual_mm_yr"] ** 2).mean())), 3) if len(p) else None}

    pooled = stats(pairs)
    if pooled["pairs"] < th["min_pairs"]:
        verdict = "INSUFFICIENT"
    else:
        verdict = "PASS" if pooled["fraction_within_bar"] >= th["pass_fraction"] else "FAIL"
    return {"verdict": verdict, "pooled": pooled,
            "by_frame": {str(f): stats(pairs[pairs.frame == f]) for f in spec["frames"]} if len(pairs) else {},
            "stations_used": int((stations["excluded"] == "").sum()) if len(stations) else 0,
            "stations_excluded": int((stations["excluded"] != "").sum()) if len(stations) else 0,
            "stations": stations.to_dict("records"), "pair_rows": pairs.to_dict("records")}


def ready(data_dir: Path, spec: dict) -> str | None:
    """None when every frame has been read past the window end; otherwise what is still missing."""
    p = data_dir / RADAR / "progress.json"
    if not p.exists():
        return "no radar data yet"
    prog = json.loads(p.read_text())
    end = spec["thresholds"]["window"][1].replace("-", "")
    waiting = []
    for f in spec["frames"]:
        fp = prog["frames"].get(str(f), {})
        last = fp.get("last_secondary") or ""
        if last[:8] <= end:
            waiting.append(f"frame {f} read to {last[:8] or 'nothing'}")
        elif fp.get("holes", 1):
            waiting.append(f"frame {f} has {fp.get('holes')} unread products before {last[:8]}")
    return "; ".join(waiting) or None


def run_registered(data_dir: Path, gps_fetch, reg_dir: Path = REG_DIR, code_commit: str | None = None) -> list[dict]:
    """Run each registered check once, when its data is complete. A stored result is never replaced."""
    out = []
    for p in sorted(reg_dir.glob("*.json")):
        reg = experiments.load(reg_dir, p.stem)
        spec = reg["spec"]
        if spec["idea"] != IDEA:
            continue
        res_path = data_dir / "results" / f"{spec['id']}.json"
        if res_path.exists():
            out.append({"id": spec["id"], "status": "done earlier"})
            continue
        wait = ready(data_dir, spec)
        if wait:
            out.append({"id": spec["id"], "status": "waiting", "detail": wait})
            continue
        res = run(data_dir, spec, gps_fetch)
        doc = {"id": spec["id"], "spec_hash": reg["spec_hash"], "locked_at": reg["locked_at"], "code_commit": code_commit,
               "check_version": VERSION, "variants_registered_for_idea": experiments.variant_count(reg_dir, IDEA),
               **{k: v for k, v in res.items() if k not in ("stations", "pair_rows")}}
        res_path.parent.mkdir(parents=True, exist_ok=True)
        res_path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
        pd.DataFrame(res["stations"]).to_csv(res_path.with_suffix(".stations.csv"), index=False)
        pd.DataFrame(res["pair_rows"]).to_csv(res_path.with_suffix(".pairs.csv"), index=False)
        out.append({"id": spec["id"], "status": "result recorded", "verdict": res["verdict"], "pooled": res["pooled"]})
    write_index(data_dir, reg_dir, out)
    return out


def write_index(data_dir: Path, reg_dir: Path, statuses: list[dict]) -> None:
    """results/index.json: what was locked, when, and where each check stands. No timestamp of its own:
    the data branch commit that changed it is the record of when."""
    by_id = {s["id"]: s for s in statuses}
    checks = []
    for p in sorted(reg_dir.glob("*.json")):
        reg = experiments.load(reg_dir, p.stem)
        spec = reg["spec"]
        if spec["idea"] != IDEA:
            continue
        res_path = data_dir / "results" / f"{spec['id']}.json"
        done = json.loads(res_path.read_text()) if res_path.exists() else None
        st = by_id.get(spec["id"], {})
        checks.append({"id": spec["id"], "window": spec["thresholds"]["window"], "frames": spec["frames"],
                       "primary_measure": spec["primary_measure"], "pass_bar": spec["pass_bar"],
                       "locked_at": reg["locked_at"], "spec_hash": reg["spec_hash"],
                       "registration_url": f"https://github.com/markustruter01-sketch/DDG_Science/blob/main/experiments/registered/{p.name}",
                       "status": "done" if done else st.get("status", "waiting"), "waiting_for": st.get("detail"),
                       "verdict": done["verdict"] if done else None, "pooled": done["pooled"] if done else None})
    out = data_dir / "results" / "index.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"idea": IDEA, "variants_registered": experiments.variant_count(reg_dir, IDEA),
                               "checks": checks}, indent=1, sort_keys=True) + "\n")
