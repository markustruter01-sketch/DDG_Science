import json

import numpy as np
import pandas as pd
import pytest

from watchtower.detectors import evaluate as E
from watchtower.experiments import noise
from watchtower.experiments.registry import RegistrationError, register


def test_delay_moves_lead_time_and_drops_late_alerts():
    d = np.array(["2020-01-01", "2020-02-20", "2020-02-25"], dtype="datetime64[D]")
    sc = np.array([0.0, 1.0, 1.0])
    ev = np.datetime64("2020-03-01")
    assert E.hit(d, sc, ev, 0.5) == (True, 10.0)                     # old rule unchanged
    assert E.hit(d, sc, ev, 0.5, delay_days=3) == (True, 7.0)        # out on 23 Feb: 7 days of warning
    assert E.hit(d, sc, ev, 0.5, delay_days=12)[0] is False          # both alerts' data out after the event


def test_noise_margin_and_poisson_bound():
    assert noise.catch_margin(100, 0.0) == 0
    m = noise.catch_margin(100, 0.2)
    assert 8 <= m <= 14                                               # sd of a difference ~ sqrt(2*100*.2*.8) = 5.7
    assert noise.poisson_upper(0) == pytest.approx(3.689, abs=0.01)   # textbook exact 97.5% bound for 0 counts
    assert noise.false_alarm_upper(0, 100.0) == pytest.approx(0.0369, abs=0.001)


def test_detector_registrations_must_state_noise_and_delay(tmp_path):
    spec = {k: "x" for k in ("id", "idea", "hazard", "detector_version", "suite_set", "held_out_split", "primary_measure",
                             "pass_bar", "description")}
    spec["thresholds"] = {"budget_false_alarms_per_site_year": 0.01}
    with pytest.raises(RegistrationError, match="noise_budget"):
        register(tmp_path, spec)
    spec["thresholds"].update({"noise_budget": noise.budget(50, 0.1, "test"), "delay_days": 9})
    assert register(tmp_path, spec)["spec"]["id"] == "x"


def test_delay_v2_uses_first_listing_and_voids_v1(tmp_path):
    from watchtower.lab import delay
    from watchtower.radar.availability import lookup, product_times
    st = tmp_path / "radar" / "tiles"
    st.mkdir(parents=True)
    pd.DataFrame([{"frame": 7, "reference": "20260101T000000Z", "secondary": "20261105T000000Z", "generated": "20261109T000000Z",
                   "version": "1.0", "sta": "a"}]).to_csv(st / "F7.csv.gz", index=False)
    assert lookup(product_times(tmp_path))[(7, "2026-11-05")] == "2026-11-09T00:00:00Z"
    pd.DataFrame([{"frame": 7, "sta": "a", "lon": -120.0, "lat": 35.0}]).to_csv(st / "static.csv", index=False)
    (tmp_path / "results" / "experiments").mkdir(parents=True)
    (tmp_path / "results" / "experiments" / "delay_v1.json").write_text(json.dumps({"registered_delay_days": 167}))
    gr = [{"frame": 7, "sec": f"202612{d:02d}T000000Z", "inserted": f"2026-12-{d + 2:02d}T00:00:00Z"} for d in range(1, 21)]
    gr += [{"frame": 7, "sec": "20261201T000000Z", "inserted": "2026-12-09T00:00:00Z"}]      # a later version: ignored
    gr += [{"frame": 7, "sec": "20260601T000000Z", "inserted": "2026-11-20T00:00:00Z"}]      # backlog batch
    doc = delay.run(tmp_path, search=lambda name, bbox: gr, short_name="X")
    assert doc["recent"]["passes"] == 20 and doc["recent"]["median_days"] == 2.0
    assert doc["last_12_months_all"]["max_days"] > 150
    v1 = json.loads((tmp_path / "results" / "experiments" / "delay_v1.json").read_text())
    assert v1["status"].startswith("VOID") and v1["registered_delay_days"] is None
