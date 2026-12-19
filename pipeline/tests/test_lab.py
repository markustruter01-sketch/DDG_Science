import numpy as np
import pandas as pd

from watchtower.lab import batch1 as B


def test_fit_recovers_rate_and_yearly_swing():
    t = np.arange(0, 6, 12 / 365.25)
    v = 3.0 * t + 4.0 * np.sin(2 * np.pi * t) + 1.0
    rate, amp, _, res = B.fit(t, v)
    assert abs(rate - 3.0) < 1e-6 and abs(amp - 4.0) < 1e-6 and np.nanmax(np.abs(res)) < 1e-6


def test_relative_removes_what_all_stations_share():
    rows = []
    for i in range(40):
        sec = (pd.Timestamp("2017-01-01") + pd.Timedelta(days=12 * i)).strftime(B.TS)
        for j, sta in enumerate(["A", "B", "C"]):
            rows.append({"reference": "20160707T000000Z", "secondary": sec, "sta": sta,
                         "disp_good_median_m": 0.05 * np.sin(i) + 0.001 * j * i, "solid_earth_tide_m": 0.0})
    r = B.relative(pd.DataFrame(rows))
    assert np.allclose(r["B"], 0) and np.allclose(r["C"].iloc[-1], 39.0)  # shared wobble gone; C moves 1 mm/step vs B


def test_steps_are_parsed_and_removed():
    from watchtower.lab import gps_audit as G
    st = G.parse_steps("SAWC  23OCT14  1  Receiver_Make_and_Model_Changed\nSAWC  16DEC28  2   102.3  76.4  5.6 nn1\nbad line")
    assert [(d.strftime("%Y-%m-%d"), k) for d, k, _ in st["SAWC"]] == [("2023-10-14", 1), ("2016-12-28", 2)]
    d = pd.date_range("2022-01-01", "2025-12-31", freq="D")
    jump = (d >= "2023-10-14").astype(float) * 0.03
    g = pd.DataFrame({"date": d, "east": 0.002 * np.arange(len(d)) / 365.25 + jump, "north": 0.0, "up": 0.0})
    g2, rem = G.remove_steps(g, st["SAWC"])
    assert len(rem) == 1 and abs(rem[0]["east_mm"] - 30) < 0.5
    rate = np.polyfit(np.arange(len(d)) / 365.25, g2.east, 1)[0]
    assert abs(rate - 0.002) < 1e-4
