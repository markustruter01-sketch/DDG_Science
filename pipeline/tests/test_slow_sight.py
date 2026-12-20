import hashlib
import json

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight as S


def _store(tmp_path, n_sites=3, speed=-30.0, seed=0):
    rng = np.random.default_rng(seed)
    (tmp_path / "radar" / "slow").mkdir(parents=True)
    (tmp_path / "context").mkdir()
    secs = pd.date_range("2017-01-05", "2022-12-31", freq="12D")
    rows, grids, inv, by = [], [], [], {}
    for k in range(n_sites):
        name, lon, lat = f"wc{k}", -123.0 + k * 0.5, 41.0
        by[name] = {"frame": 9, "lon": lon, "lat": lat, "downslope_los": -0.8, "geometry": "judged", "products": len(secs)}
        inv.append({"name": name, "flag": 3, "seen_by": "both", "area_m2": 1e5 * (k + 1), "comments": "",
                    "lat": lat, "lon": lon, "min_lat": lat - 0.001, "min_lon": lon - 0.001, "max_lat": lat + 0.001,
                    "max_lon": lon + 0.001, "rings": 1})
        for d in secs:
            t = (d - secs[0]).days / 365.25
            g = rng.normal(0, 1.5, (16, 16))
            g[8, 8] += speed * t
            rows.append({"frame": 9, "reference": "20170105T000000Z", "secondary": d.strftime("%Y%m%dT000000Z"), "version": "1.0",
                         "generated": "20250101T000000Z", "sta": name, "row": 8 * 16 + 3, "col": 8 * 16 + 3, "block_row": 0,
                         "block_col": 0, "x0": 0.0, "y0": 0.0})
            grids.append(np.round(g * 10).astype(np.int16))
    pd.DataFrame(rows).to_csv(tmp_path / "radar" / "slow" / "F9.csv.gz", index=False)
    np.savez(tmp_path / "radar" / "slow" / "F9.npz", displacement=np.stack(grids), good=np.full((len(grids), 16, 16), 200, np.uint8))
    fj = json.dumps({"by_site": by}).encode()
    (tmp_path / "radar" / "slow" / "frames.json").write_bytes(fj)
    pd.DataFrame(inv).to_csv(tmp_path / "context" / "usgs_slow_landslides.csv", index=False)
    spec = json.load(open(S.REG_DIR.parent / "drafts" / "slow-sight-v1.json"))
    spec["thresholds"]["frame_choice_sha256"] = hashlib.sha256(fj).hexdigest()
    return spec


def test_moving_site_seen_quiet_controls_not(tmp_path):
    spec = _store(tmp_path)
    r = S.run(tmp_path, spec)
    assert r["judged_usable_sites"] == 3 and r["S_seen_share"] == 1.0
    assert r["C_control_share"] < 0.05 and r["verdict"] == "INSUFFICIENT"        # 3 sites < 30: too few to judge
    site = next(x for x in r["sites"] if x["site"] == "wc0")
    assert abs(site["speed_mm_yr"] + 30) < 1.5 and site["controls_usable"] > 150


def test_wrong_direction_is_not_seen_and_changed_frame_file_refused(tmp_path):
    spec = _store(tmp_path, speed=+30.0)
    r = S.run(tmp_path, spec)
    assert r["S_seen_share"] == 0.0
    spec["thresholds"]["frame_choice_sha256"] = "0" * 64
    import pytest
    with pytest.raises(RuntimeError, match="changed after"):
        S.run(tmp_path, spec)


def test_usable_rule_and_sign_test():
    th = json.load(open(S.REG_DIR.parent / "drafts" / "slow-sight-v1.json"))["thresholds"]
    d = np.array(pd.date_range("2019-01-01", periods=40, freq="12D").values.astype("datetime64[D]"))
    st = S.series_stats(d, np.zeros(40), np.zeros(40, int), th)
    assert st["usable"] is False and "usable dates" in st["reason"]
    assert S.sign_test_p(np.array([1.0] * 10)) == 2 ** -10
    assert S.sign_test_p(np.array([1.0, -1.0, 0.0])) == 0.75
