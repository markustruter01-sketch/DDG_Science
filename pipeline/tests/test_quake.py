import json

import numpy as np
import pandas as pd

from watchtower.accuracy import quake as Q

SPEC = {"id": "t", "idea": Q.IDEA, "thresholds": {"events": ["a", "b"], "window_days": 36, "station_radius_km": 150, "pair_min_km": 0.1,
        "min_gps_pair_offset_mm": 10, "min_pairs": 1, "max_median_abs_residual_mm": 10, "slope_range": [0.8, 1.2],
        "min_good_dates_each_side": 2, "min_gps_days_each_side": 20}}
LOS = (-0.6, -0.1, 0.79)
T1, T2 = pd.Timestamp("2019-07-04 17:33"), pd.Timestamp("2019-07-06 03:19")
STEP = {"AAAA": (0.05, 0.0, 0.02), "BBBB": (0.0, 0.0, 0.0), "CCCC": (-0.02, 0.01, 0.0)}  # metres east, north, up


def _write(tmp_path, radar_scale=1.0):
    (tmp_path / "context").mkdir()
    pd.DataFrame({"id": ["a", "b"], "time": [T1.isoformat() + "Z", T2.isoformat() + "Z"], "latitude": [35.7, 35.77],
                  "longitude": [-117.5, -117.6], "mag": [6.4, 7.1]}).to_csv(tmp_path / "context/usgs_earthquakes_m45.csv.gz", index=False)
    base = tmp_path / "radar/quake/t"
    base.mkdir(parents=True)
    dates = pd.date_range("2019-05-01", "2019-09-30", freq="12D")
    rows, ref = [], "20190427T000000Z"
    for i, d in enumerate(dates):
        if i == 6:
            ref = dates[5].strftime("%Y%m%dT%H%M%SZ")  # a ministack starts inside the window
        for sta, (e, n, u) in STEP.items():
            full = (LOS[0] * e + LOS[1] * n + LOS[2] * u) * radar_scale if d > T2 else 0.0
            at_ref = (LOS[0] * e + LOS[1] * n + LOS[2] * u) * radar_scale if pd.Timestamp(ref[:8]) > T2 else 0.0
            rows.append({"reference": ref, "secondary": d.strftime("%Y%m%dT%H%M%SZ"), "sta": sta,
                         "disp_good_median_m": full - at_ref + 0.003, "solid_earth_tide_m": 0.0})
    pd.DataFrame(rows).to_csv(base / "F1.csv.gz", index=False, compression="gzip")
    pts = [["AAAA", -117.5, 35.9], ["BBBB", -118.4, 36.5], ["CCCC", -117.2, 35.5]]
    pd.DataFrame([{"frame": 1, "sta": s, "los_east": LOS[0], "los_north": LOS[1], "los_up": LOS[2], "layover_shadow": 0} for s, _, _ in pts]).to_csv(base / "los.csv", index=False)
    (base / "progress.json").write_text(json.dumps({"frames": {"1": {"stations": pts}}, "reads_left": 0}))


def gps(sta):
    d = pd.date_range("2019-04-01", "2019-10-31", freq="D")
    e, n, u = STEP[sta]
    after = (d > T2).astype(float)
    return pd.DataFrame({"date": d, "e0": 0.0, "east": e * after, "n0": 0.0, "north": n * after, "u0": 0.0, "up": u * after})


def test_matching_shift_passes(tmp_path):
    _write(tmp_path)
    r = Q.run(tmp_path, SPEC, gps)
    assert r["verdict"] == "PASS" and r["qualifying_pairs"] == 3 and r["median_abs_residual_mm"] < 0.01 and abs(r["slope_radar_vs_gps"] - 1) < 1e-3


def test_radar_showing_half_the_shift_fails(tmp_path):
    _write(tmp_path, radar_scale=0.5)
    r = Q.run(tmp_path, SPEC, gps)
    assert r["verdict"] == "FAIL" and abs(r["slope_radar_vs_gps"] - 0.5) < 1e-3
