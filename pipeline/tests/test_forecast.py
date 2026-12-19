import json

import numpy as np
import pandas as pd

from watchtower.forecast import league as L
from watchtower.ledger import chain


def _pilot(tmp_path, n_dates):
    base = tmp_path / "radar/opera_disp_s1"
    base.mkdir(parents=True, exist_ok=True)
    rows = []
    for i in range(n_dates):
        sec = (pd.Timestamp("2019-01-01") + pd.Timedelta(days=12 * i)).strftime("%Y%m%dT%H%M%SZ")
        for j, sta in enumerate(["A", "B", "C"]):
            rows.append({"reference": "20181220T000000Z", "secondary": sec, "sta": sta, "version": "1.0", "generated": "x",
                         "disp_good_median_m": 0.001 * j * i / 12 * 12 / 365.25 * 12, "solid_earth_tide_m": 0.0})
    pd.DataFrame(rows).to_csv(base / "F1.csv.gz", index=False, compression="gzip")
    (base / "progress.json").write_text(json.dumps({"frames": {"1": {"stations": [["A", 0, 0], ["B", 0, 0], ["C", 0, 0]]}}}))


def test_issue_once_per_new_date_then_score_when_truth_arrives(tmp_path):
    _pilot(tmp_path, 100)
    n = L.issue(tmp_path)
    assert n == 3 * 2 * len(L.HORIZONS) and L.issue(tmp_path) == 0
    assert chain.verify(tmp_path / L.CHAIN)[0] == n
    assert L.score(tmp_path)["forecasts_scored"] == 0          # no truth yet
    _pilot(tmp_path, 140)                                       # 480 more days of radar arrive
    doc = L.score(tmp_path)
    assert doc["forecasts_scored"] == n
    row = next(r for r in doc["table"] if r["model"] == "same_speed_continues" and r["days_ahead"] == 365)
    assert row["typical_miss_mm"] < 0.01                        # straight lines are forecast exactly by "same speed"
