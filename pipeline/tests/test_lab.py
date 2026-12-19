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
