import json

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_speedup as D
from watchtower.lab.slow_speedups import speedups, water_year_speeds
from watchtower.loaders import opera_disp_slow as L

TH = json.load(open(L.REG_DIR.parent / "drafts" / "slow-speedup-v1.json"))["thresholds"]


def test_speed_up_uses_the_past_only_and_skips_part_years():
    d = np.arange(np.datetime64("2016-10-01"), np.datetime64("2021-12-01"), np.timedelta64(12, "D"))
    yr = (d - d[0]).astype(float) / 365.25
    mm = -10.0 * yr - 40.0 * np.clip(yr - 4.0, 0, None)                 # 10 mm/yr, then 50 from Oct 2020
    v = water_year_speeds(d, mm, np.zeros(len(d), int))
    assert sorted(v) == [2017, 2018, 2019, 2020, 2021]                  # two months of water year 2022 are not a year
    up = speedups(v, -0.8)
    assert sorted(up) == [2020, 2021] and abs(up[2020]) < 1 and abs(up[2021] - 40) < 1


def _t(shift, seed=0, blocks=80):
    r = np.random.default_rng(seed)
    rows = []
    for b in range(blocks):
        for y in range(5):
            rows.append((f"s{b}", f"b{b}", "slide", "8:8", 2020 + y, r.normal(0, 14) + (shift if y == b % 5 and b % 4 == 0 else 0)))
            rows += [(f"s{b}", f"b{b}", "control", f"0:{k}", 2020 + y, r.normal(0, 9)) for k in range(20)]
    return pd.DataFrame(rows, columns=["site", "block", "kind", "cell", "water_year", "speedup"])


def test_noisier_slides_alone_do_not_pass_but_real_speed_ups_do():
    assert D.judge(_t(70), TH)["verdict"] == "PASS"
    assert sum(D.judge(_t(0, s), TH)["verdict"] == "PASS" for s in range(40)) <= 4      # noisier ground, no speed-ups
    assert D.judge(_t(70, blocks=10), TH)["verdict"] == "INSUFFICIENT"


def test_held_out_half_is_not_touched_before_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "require_loadable", lambda s: None)
    monkeypatch.setattr(L, "JOBS", {"slow-speedup-v1": {**L.JOBS["slow-speedup-v1"], "geometry_ok": False}})
    (tmp_path / "context").mkdir()
    (tmp_path / "context" / "usgs_slow_landslides.csv").write_text("x\n")

    def boom(*a, **k):
        raise AssertionError("must not search")
    rep = L.load(tmp_path, search=boom, reg_dir=tmp_path)
    assert "nothing read" in rep["jobs"]["slow-speedup-v1"]["skipped"] and L.open_jobs(tmp_path, tmp_path) == []


def test_a_result_resting_on_the_worst_noise_year_fails():
    t = _t(0)
    first = (t.kind == "slide") & (t.water_year == 2022) & (t.block.str[1:].astype(int) < 30)
    t.loc[first, "speedup"] = 60.0                                       # all the speed-ups in one year
    t.loc[(t.kind == "control") & (t.water_year == 2022) & (t.cell == "0:0"), "speedup"] = 40.0    # and ground flags that year too
    r = D.judge(t, {**TH, "max_held_out_false_alarms_per_site_year": 1})
    assert r["worst_control_year"] == 2022 and r["sign_test_p"] < 0.05 and not r["criteria"]["2_speed_ups_beat_slow_downs"]


def test_leaked_slides_are_excluded():
    assert "wc456" in TH["excluded_sites"] and len(TH["excluded_sites"]) == 19
