import json

import numpy as np
import pandas as pd

from watchtower.accuracy import radar_gps as A

SPEC = {"id": "t", "idea": A.IDEA, "frames": [1],
        "thresholds": {"window": ["2017-01-01", "2020-12-31"], "pair_km": [0.1, 50], "residual_mm_yr": 5,
                       "pass_fraction": 0.8, "min_pairs": 1, "min_radar_epoch_fraction": 0.6, "min_gps_days": 1000}}
LOS = (-0.6, -0.1, 0.79)
STATIONS = [["AAAA", -118.50, 37.10], ["BBBB", -118.40, 37.12]]  # ~9 km apart


def _write(tmp_path, radar_rate_a_mm=None):
    base = tmp_path / A.RADAR
    base.mkdir(parents=True)
    dates = pd.date_range("2016-07-07", "2021-06-30", freq="12D")
    rows, ref = [], dates[0]
    up_a = lambda d: 0.010 * ((d - dates[0]).days / 365.25)  # A rises 10 mm/yr  # noqa: E731
    for i, d in enumerate(dates[1:], 1):
        if i % 15 == 1 and i > 1:
            ref = dates[i - 1]  # new ministack, referenced to the previous product's date
        for sta in ("AAAA", "BBBB"):
            true = (LOS[2] * (up_a(d) - up_a(ref))) if sta == "AAAA" else 0.0
            if sta == "AAAA" and radar_rate_a_mm is not None:
                true = radar_rate_a_mm / 1000 * (d - ref).days / 365.25
            rows.append({"frame": 1, "reference": ref.strftime("%Y%m%dT%H%M%SZ"), "secondary": d.strftime("%Y%m%dT%H%M%SZ"),
                         "sta": sta, "disp_good_median_m": true + 0.002, "solid_earth_tide_m": 0.002})
    pd.DataFrame(rows).to_csv(base / "F1.csv.gz", index=False, compression="gzip")
    pd.DataFrame([{"frame": 1, "sta": s, "los_east": LOS[0], "los_north": LOS[1], "los_up": LOS[2], "layover_shadow": 0}
                  for s, _, _ in STATIONS]).to_csv(base / "los.csv", index=False)
    (base / "progress.json").write_text(json.dumps({"frames": {"1": {"stations": STATIONS, "holes": 0,
                                                                      "last_secondary": rows[-1]["secondary"]}}}))


def gps(sta):
    d = pd.date_range("2016-01-01", "2021-12-31", freq="D")
    t = 2016 + (d - pd.Timestamp("2016-01-01")).days / 365.25
    up = 0.010 * (t - 2016) if sta == "AAAA" else np.zeros(len(d))
    return pd.DataFrame({"date": d, "decyear": t, "e0": 1.0, "east": 0.0, "n0": 2.0, "north": 0.0, "u0": 3.0, "up": up})


def test_matching_motion_passes_with_zero_residual(tmp_path):
    _write(tmp_path)
    res = A.run(tmp_path, SPEC, gps)
    p = res["pair_rows"][0]
    assert abs(p["gps_mm_yr"] - 7.9) < 0.05 and abs(p["residual_mm_yr"]) < 0.2
    assert res["verdict"] == "PASS" and res["stations_used"] == 2


def test_disagreement_fails(tmp_path):
    _write(tmp_path, radar_rate_a_mm=20.0)
    res = A.run(tmp_path, SPEC, gps)
    assert res["pair_rows"][0]["residual_mm_yr"] > 10 and res["verdict"] == "FAIL"


def test_not_ready_until_window_read_and_no_holes(tmp_path):
    _write(tmp_path)
    assert A.ready(tmp_path, SPEC) is None
    prog = json.loads((tmp_path / A.RADAR / "progress.json").read_text())
    prog["frames"]["1"]["holes"] = 2
    (tmp_path / A.RADAR / "progress.json").write_text(json.dumps(prog))
    assert "unread" in A.ready(tmp_path, SPEC)


def test_distance():
    assert abs(A.km(-118.5, 37.1, -118.4, 37.12) - 9.1) < 0.3


def test_registrations_are_locked_and_unedited():
    from watchtower.experiments import registry
    ids = sorted(p.stem for p in A.REG_DIR.glob("p2-*.json"))
    assert ids == ["p2-radar-gps-2017-2020", "p2-radar-gps-2022-2026"]
    for i in ids:
        assert registry.load(A.REG_DIR, i)["result"] is None


def test_index_lists_locked_checks_and_waiting_state(tmp_path):
    out = A.run_registered(tmp_path, gps)
    idx = json.loads((tmp_path / "results" / "index.json").read_text())
    assert idx["variants_registered"] == 2 and [c["status"] for c in idx["checks"]] == ["waiting", "waiting"]
    assert idx["checks"][0]["waiting_for"] == "no radar data yet" and len(out) == 2


def test_heldout_split_code_matches_its_lock():
    import hashlib
    from pathlib import Path
    from watchtower.suites import split
    root = Path(__file__).resolve().parents[2]
    lock = json.loads((root / "experiments/splits/heldout-v1.json").read_text())
    code = (root / "pipeline/watchtower/suites/split.py").read_text()
    assert hashlib.sha256(code.encode()).hexdigest() == lock["code_sha256"]
    assert split.held_out(0.5, 0.5, "2022-01-01") and lock["time_cut"] == split.TIME_CUT
