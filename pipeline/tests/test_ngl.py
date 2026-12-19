import pandas as pd

from watchtower.loaders import ngl_gps
from watchtower.status import counters

HOLD = b"""Sta  Lat(deg)   Long(deg) Hgt(m)  X(m)           Y(m)         Z(m)          Dtbeg      Dtend      Dtmod      NumSol StaOrigName
P311  37.1776  -118.5198 3698.6 1 2 3 2008-08-29 2026-11-14 2026-11-21   6000
FAR1 -12.4666   130.8440  104.851 1 2 3 2008-03-27 2018-09-25 2025-09-25   3185 Some Name
WRAP  35.0000   241.0000  10.0 1 2 3 2010-01-01 2026-01-01 2026-01-02   5000
"""
TENV = b"""site YYMMMDD yyyy.yyyy __MJD week d reflon _e0(m) __east(m) ____n0(m) _north(m) u0(m) ____up(m) _ant(m) sig_e(m) sig_n(m) sig_u(m) __corr_en __corr_eu __corr_nu _latitude(deg) _longitude(deg) __height(m)
P311 08AUG29 2008.6598 54707 1494 5 -118.5  -1758 -0.444921   4116216  0.774627  3698  0.652324  0.0083 0.000718 0.000906 0.003081  0.045663 -0.019792 -0.128747  37.17 -118.51  3698.65
P311 08AUG30 2008.6626 54708 1494 6 -118.5  -1758 -0.444515   4116216  0.774572  3698  0.656080  0.0083 0.000718 0.000901 0.003160  0.012973  0.013209 -0.166870  37.17 -118.51  3698.65
P311 08SEP02 2008.6708 54711 1495 2 -118.5  -1758 -0.445414   4116216  0.774592  3698  0.653353  0.0083 0.000720 0.000897 0.003037  0.033973 -0.006249 -0.124496  37.17 -118.51  3698.65
"""


def test_holdings_and_region():
    st = ngl_gps.parse_holdings(HOLD)
    assert list(st.sta) == ["P311", "FAR1", "WRAP"] and st.loc[2, "lon"] == -119.0
    assert set(ngl_gps.in_region(st).sta) == {"P311", "WRAP"}


def test_series_mm_relative_no_fill():
    s = ngl_gps.to_series(ngl_gps.parse_tenv3(TENV, "P311"), "P311")
    up = next(x for x in s if x.meta["component"] == "up")
    assert up.dates == ("2008-08-29", "2008-08-30", "2008-09-02")   # the gap stays a gap
    assert up.values[0] == 0.0 and abs(up.values[1] - 3.756) < 1e-6


def test_load_publishes_summaries_not_values(tmp_path, monkeypatch):
    monkeypatch.setattr(ngl_gps, "require_loadable", lambda sid: None)
    fake = {ngl_gps.HOLDINGS: HOLD, ngl_gps.SERIES.format(sta="P311"): TENV}
    r = ngl_gps.load(tmp_path, fetch=lambda url: fake[url] if url in fake else (_ for _ in ()).throw(OSError("404")))
    assert r["stations_catalogued"] == 3 and r["series_checked_this_run"] == 2
    summ = pd.read_csv(tmp_path / "summaries" / "ngl_gps_series_checks.csv")
    assert summ.set_index("sta").loc["P311", "longest_gap_days"] == 3
    assert not summ.set_index("sta").loc["WRAP", "passed"]          # its download failed: recorded, not hidden
    assert "up" not in summ.columns and "east" not in summ.columns  # no raw values published
    assert counters(tmp_path)["series"] == 3
    again = ngl_gps.load(tmp_path, fetch=lambda url: fake[url] if url in fake else (_ for _ in ()).throw(OSError("404")))
    assert again["series_checked_this_run"] == 1                      # passed stations skipped; the failure is retried
    assert len(pd.read_csv(tmp_path / "summaries" / "ngl_gps_series_checks.csv")) == 2  # one row per station


def test_clean_days_drops_a_far_off_solution_and_nothing_else():
    import numpy as np
    import pandas as pd
    from watchtower.loaders.ngl_gps import clean_days
    n = 400
    g = pd.DataFrame({"reflon": [-119.0] * n, "e0": [4130] * n, "east": np.linspace(0.6, 0.4, n), "n0": [4171654] * n,
                      "north": [0.5] * n, "u0": [2416] * n, "up": [0.3] * n})
    g.loc[200, ["reflon", "e0", "n0", "u0"]] = [-118.9, 181, 4173078, 2440]
    k, dropped = clean_days(g)
    assert dropped == 1 and len(k) == n - 1 and 200 not in k.index


def test_station_candidates_come_from_the_cleaned_audit_when_it_exists(tmp_path):
    import json
    from watchtower.lab.batch1 import m_station_candidates
    p = tmp_path / "results" / "experiments"
    p.mkdir(parents=True)
    (p / "gps_audit_v4.json").write_text(json.dumps({"stations_fetched": 55, "bad_days_dropped": {"SAWC": 1}, "windows": {
        "p2-radar-gps-2022-2026": {"candidates": [{"sta": "HOTK", "radar_minus_gps_mm_yr": -9.5, "pairs": 37}]}}}))
    m = m_station_candidates(tmp_path)
    assert m["numbers"] == {"stations_checked": 55, "candidates": 1} and "SAWC (1)" in m["caveats"] and m["table"][0]["window"] == "2022-2026"


def test_event_population_counts_date_clumping():
    from watchtower.lab.observability import population
    s = {"a": {"hazard": "landslide", "date": "2018-05-18", "type": "Debris Slide", "lon": -82.0},
         "b": {"hazard": "landslide", "date": "2018-05-18", "type": "Slide", "lon": -120.0},
         "c": {"hazard": "volcano", "date": "2018-01-14", "type": "San Miguel", "lon": -88.0}}
    p = population(s)
    assert p["largest_single_date"] == {"date": "2018-05-18", "sites": 2} and p["volcano_sites"] == 1
    assert p["landslide_sites_west_of_114W"] == 1 and p["landslide_sites_east_of_90W"] == 1
