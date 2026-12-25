import io
from datetime import date

import h5py
import numpy as np
import pandas as pd
import pytest

from watchtower.loaders import gridmet_rain as R


def year_file(y, units="mm", mm=5.0):
    n = 366 if y % 4 == 0 else 365
    b = io.BytesIO()
    with h5py.File(b, "w") as h:
        h["lat"], h["lon"] = 41 - np.arange(5) / 24, -124 + np.arange(5) / 24
        h["day"] = (np.datetime64(f"{y}-01-01") - np.datetime64("1900-01-01")).astype(int) + np.arange(n, dtype=float)
        h["day"].attrs["units"] = "days since 1900-01-01 00:00:00"
        a = np.full((n, 5, 5), mm * 10, np.uint16)
        a[10] = 32767
        a[:, 1, 1] = 120
        h["precipitation_amount"] = a
        h["precipitation_amount"].attrs.update(units=units, scale_factor=0.1, add_offset=0.0, _FillValue=np.uint16(32767))
    return b.getvalue()


def test_rain_is_scaled_joined_and_updated(tmp_path):
    (tmp_path / "context").mkdir()
    pd.DataFrame({"name": ["a", "b", "c"], "lat": [41.0, 41 - 1 / 24, 41.0], "lon": [-124.0, -124 + 1 / 24, -124.001]}).to_csv(tmp_path / R.SLIDES, index=False)
    read = []

    def fetch(url, timeout):
        read.append(int(url[-7:-3]))
        return year_file(read[-1])
    r = R.load(tmp_path, fetch, date(2017, 3, 1))
    assert r["grid_cells"] == 2 and r["last"] == "2017-02-28" and read == [2015, 2016, 2017]
    with np.load(tmp_path / R.OUT / "daily.npz") as z:
        assert z["mm"][0].tolist() == [50, 120] and z["mm"][10, 0] == -1
    read.clear()
    assert R.load(tmp_path, fetch, date(2017, 3, 8))["last"] == "2017-03-07" and read == [2016, 2017]


def test_rain_refuses_changed_units():
    with pytest.raises(ValueError):
        R.read_year(year_file(2017, units="inches"), np.array([41.0]), np.array([-124.0]))
