"""Known-earthquake check (programme item SC): does the radar show a large, known ground shift at the size GPS recorded?

Rules: experiments/registered/sc-ridgecrest-2019-v1.json (locked before any radar for it was read).
Radar comes from watchtower.loaders.opera_disp_quake; GPS is fetched in the run and never published.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.experiments import registry as experiments
from watchtower.radar.disp import station_series

REG_DIR = Path(__file__).resolve().parents[3] / "experiments" / "registered"
IDEA = "known-earthquake-check"


def km(lo1, la1, lo2, la2) -> float:
    p1, p2 = math.radians(la1), math.radians(la2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lo2 - lo1) / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def event_times(data_dir: Path, ids: list[str]) -> list[dict]:
    cat = pd.read_csv(data_dir / "context" / "usgs_earthquakes_m45.csv.gz")
    ev = cat[cat["id"].isin(ids)].sort_values("time")
    if len(ev) != len(ids):
        raise RuntimeError(f"events missing from the loaded catalogue: {set(ids) - set(ev['id'])}")
    return [{"id": r["id"], "time": pd.Timestamp(r["time"]).tz_convert(None), "lat": float(r["latitude"]), "lon": float(r["longitude"]),
             "mag": float(r["mag"])} for _, r in ev.iterrows()]


def shift(dates: pd.Series, vals: np.ndarray, t1: pd.Timestamp, t2: pd.Timestamp, w: int, need: int) -> float:
    d = pd.to_datetime(dates).to_numpy()
    before = (d >= np.datetime64(t1 - pd.Timedelta(days=w))) & (d < np.datetime64(t1))
    after = (d > np.datetime64(t2)) & (d <= np.datetime64(t2 + pd.Timedelta(days=w)))
    b, a = vals[before], vals[after]
    b, a = b[np.isfinite(b)], a[np.isfinite(a)]
    return float(np.median(a) - np.median(b)) if len(b) >= need and len(a) >= need else math.nan


def run(data_dir: Path, spec: dict, gps_fetch) -> dict:
    th = spec["thresholds"]
    ev = event_times(data_dir, th["events"])
    t1, t2, w = ev[0]["time"], ev[-1]["time"], th["window_days"]
    base = data_dir / "radar" / "quake" / spec["id"]
    prog = json.loads((base / "progress.json").read_text())
    los = pd.read_csv(base / "los.csv", dtype={"sta": str})
    gps_cache, stations, pairs = {}, [], []
    for f, fp in sorted(prog["frames"].items()):
        p = base / f"F{f}.csv.gz"
        if not p.exists():
            continue
        rows = pd.read_csv(p, dtype={"sta": str, "reference": str, "secondary": str})
        ser = station_series(rows)
        got = {}
        for sta, lon, lat in fp["stations"]:
            rec = {"frame": int(f), "sta": sta, "lon": lon, "lat": lat, "km_from_epicentre": round(km(lon, lat, ev[-1]["lon"], ev[-1]["lat"]), 1),
                   "radar_mm": None, "gps_mm": None, "excluded": ""}
            s = ser[ser.sta == sta]
            lv = los[(los.frame == int(f)) & (los.sta == sta)]
            r = shift(s.date, s.los_m.to_numpy(float) * 1000, t1, t2, w, th["min_good_dates_each_side"]) if len(s) else math.nan
            if lv.empty or lv.iloc[0][["los_east", "los_north", "los_up"]].isna().any():
                rec["excluded"] = "no look vector"
            elif int(lv.iloc[0]["layover_shadow"] or 0) != 0:
                rec["excluded"] = "layover or shadow at station"
            elif not math.isfinite(r):
                rec["excluded"] = "too few good radar dates on a side, or the chain broke"
            else:
                if sta not in gps_cache:
                    try:
                        gps_cache[sta] = gps_fetch(sta)
                    except Exception as e:  # recorded per station
                        gps_cache[sta] = None
                        rec["excluded"] = f"GPS fetch failed: {type(e).__name__}"
                g = gps_cache[sta]
                if g is not None:
                    e_, n_, u_ = (float(lv.iloc[0][c]) for c in ("los_east", "los_north", "los_up"))
                    gl = (e_ * (g.e0 + g.east) + n_ * (g.n0 + g.north) + u_ * (g.u0 + g.up)).to_numpy(float) * 1000
                    gv = shift(g.date, gl, t1, t2, w, th["min_gps_days_each_side"])
                    if not math.isfinite(gv):
                        rec["excluded"] = "too few GPS days on a side"
                    else:
                        rec["radar_mm"], rec["gps_mm"] = round(r, 2), round(gv, 2)
                        got[sta] = rec
            stations.append(rec)
        names = sorted(got)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                d = km(got[a]["lon"], got[a]["lat"], got[b]["lon"], got[b]["lat"])
                if d < th["pair_min_km"]:
                    continue
                rr, gg = got[a]["radar_mm"] - got[b]["radar_mm"], got[a]["gps_mm"] - got[b]["gps_mm"]
                pairs.append({"frame": int(f), "sta_a": a, "sta_b": b, "km": round(d, 1), "radar_mm": round(rr, 2), "gps_mm": round(gg, 2),
                              "residual_mm": round(rr - gg, 2), "qualifies": abs(gg) >= th["min_gps_pair_offset_mm"]})
    P = pd.DataFrame(pairs)
    q = P[P.qualifies] if len(P) else P
    if len(q) < th["min_pairs"]:
        verdict, med, slope = "INSUFFICIENT", (float(q.residual_mm.abs().median()) if len(q) else None), None
    else:
        med = float(q.residual_mm.abs().median())
        slope = float(np.sum(q.gps_mm * q.radar_mm) / np.sum(q.gps_mm ** 2))  # through the origin: a pair with no GPS shift should show none
        ok = med <= th["max_median_abs_residual_mm"] and th["slope_range"][0] <= slope <= th["slope_range"][1]
        verdict = "PASS" if ok else "FAIL"
    S = pd.DataFrame(stations)
    return {"verdict": verdict, "events": [{**e, "time": e["time"].isoformat() + "Z"} for e in ev],
            "qualifying_pairs": int(len(q)), "all_pairs": int(len(P)), "median_abs_residual_mm": None if med is None else round(med, 2),
            "slope_radar_vs_gps": None if slope is None else round(slope, 3),
            "stations_used": int((S.excluded == "").sum()) if len(S) else 0, "stations_excluded": int((S.excluded != "").sum()) if len(S) else 0,
            "stations": stations, "pairs": pairs}


def ready(data_dir: Path, spec: dict) -> str | None:
    p = data_dir / "radar" / "quake" / spec["id"] / "progress.json"
    if not p.exists():
        return "no radar read yet"
    left = json.loads(p.read_text()).get("reads_left")
    return None if left == 0 else f"radar reads left: {left}"


def run_registered(data_dir: Path, gps_fetch, reg_dir: Path = REG_DIR, code_commit: str | None = None) -> list[dict]:
    out = []
    for p in sorted(reg_dir.glob("*.json")):
        reg = experiments.load(reg_dir, p.stem)
        spec = reg["spec"]
        if spec["idea"] != IDEA:
            continue
        res = data_dir / "results" / f"{spec['id']}.json"
        if res.exists():
            out.append({"id": spec["id"], "status": "done earlier"})
            continue
        wait = ready(data_dir, spec)
        if wait:
            out.append({"id": spec["id"], "status": "waiting", "detail": wait})
            continue
        r = run(data_dir, spec, gps_fetch)
        doc = {"id": spec["id"], "spec_hash": reg["spec_hash"], "locked_at": reg["locked_at"], "code_commit": code_commit,
               "pass_bar": spec["pass_bar"], **{k: v for k, v in r.items() if k not in ("stations", "pairs")}}
        res.parent.mkdir(parents=True, exist_ok=True)
        res.write_text(json.dumps(doc, indent=1, sort_keys=True, default=str) + "\n")
        pd.DataFrame(r["stations"]).to_csv(res.with_suffix(".stations.csv"), index=False)
        pd.DataFrame(r["pairs"]).to_csv(res.with_suffix(".pairs.csv"), index=False)
        out.append({"id": spec["id"], "status": "result recorded", "verdict": r["verdict"]})
    return out
