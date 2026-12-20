"""Observability rating v1, segment-aware chaining, and the static geometry reader."""

import json
import math

import numpy as np
import pandas as pd

from watchtower.observability import rating as R
from watchtower.radar.disp import rebase, rebase_segments
from watchtower.radar.static import slope_aspect


def test_rebase_segments_keeps_data_after_a_missing_join_without_guessing():
    refs = ["a", "a", "b", "b", "c", "c"]
    secs = ["a1", "b", "b1", "c", "c1", "c2"]
    vals = [1.0, 2.0, 1.0, math.nan, 5.0, 6.0]   # the value at the b->c join is missing
    old = rebase(refs, vals, secs)
    new, seg = rebase_segments(refs, vals, secs)
    assert old[:3] == [1.0, 2.0, 3.0] and all(math.isnan(x) for x in old[4:])  # the old rule ends the series
    assert new[:3] == [1.0, 2.0, 3.0] and new[4:] == [5.0, 6.0]                # the new one restarts from c ...
    assert seg == [0, 0, 0, 0, 1, 1]                                          # ... in its own segment


def test_rebase_segments_a_missing_product_at_a_join_also_starts_a_segment():
    new, seg = rebase_segments(["a", "a", "c"], [1.0, 2.0, 3.0], ["a1", "b", "c1"])   # c != last secondary b
    assert new == [1.0, 2.0, 3.0] and seg == [0, 0, 1]


def test_noise_ignores_offsets_between_segments_and_a_straight_trend():
    rng = np.random.default_rng(0)
    t = np.arange(400, dtype=float)
    mm = 0.5 * t + rng.normal(0, 2.0, 400)
    seg = (t >= 200).astype(int)
    mm[200:] += 500.0                                 # an unknown offset between segments
    assert 1.6 < R.noise_mm(mm, seg) < 2.4            # about 2 mm; neither the trend nor the offset leaks in
    assert math.isnan(R.noise_mm(mm[:5]))


def test_mdc_shrinks_with_more_dates_and_is_infinite_without_a_baseline():
    at = np.datetime64("2020-01-01")
    dense = at - np.arange(0, 360, 6).astype("timedelta64[D]")
    sparse = at - np.arange(0, 360, 24).astype("timedelta64[D]")
    m6, m24 = R.mdc_mm_yr(np.sort(dense), at, 3.0), R.mdc_mm_yr(np.sort(sparse), at, 3.0)
    assert 0 < m6 < m24 < math.inf
    recent_only = np.sort(at - np.arange(0, 80, 6).astype("timedelta64[D]"))
    assert R.mdc_mm_yr(recent_only, at, 3.0) == math.inf


def test_slope_aspect_from_a_plane():
    # height rises to the west, so the slope faces east (aspect 90), 45 degrees at 30 m pixels
    cols = np.arange(5)[None, :].repeat(5, 0)
    z = (4 - cols) * 30.0
    s, a = slope_aspect(z, 30.0)
    assert abs(s - 45) < 1e-6 and abs(a - 90) < 1e-6
    rows = np.arange(5)[:, None].repeat(5, 1)          # row 0 is north; height rises to the north -> faces south
    s, a = slope_aspect(rows * -10.0, 30.0)
    assert abs(a - 180) < 1e-6
    assert math.isnan(slope_aspect(np.full((5, 5), np.nan), 30.0)[0])


def test_downslope_sensitivity_sees_east_facing_slopes_and_not_north_facing_ones():
    los = (-0.6, -0.1, 0.79)                          # ascending pass, looking east, typical Sentinel-1 numbers
    east = R.downslope_sensitivity(los, 30, 90)       # slope faces east: motion away from the satellite
    north = R.downslope_sensitivity(los, 30, 0)       # slope faces north: motion mostly across the view
    assert east > 0.8 and north < 0.5 and R.geometry_band(east) == "good"
    assert R.geometry_band(float("nan")) == "unknown"


def _row(**k):
    base = {"frame": 1, "layover_shadow": 0, "window_usable": 6, "baseline_usable": 15, "window_on_chain": 6, "baseline_on_chain": 15,
            "window_products": 6, "window_lost_site_cell": 0, "window_lost_background": 0, "mdc_mm_yr_at_event": 40.0,
            "noise_mm": 3.0, "downslope_seen": 0.7, "geometry": "good"}
    return {**base, **k}


def test_rate_event_classes_and_reasons():
    info = {"hazard": "landslide", "type": "Slide", "date": "2020-01-01", "frames": [1]}
    assert R.rate_event({**info, "frames": []}, [])["reason"] == "no radar frame covers the site"
    assert R.rate_event(info, [])["class"] == "blind"
    assert R.rate_event(info, [_row(layover_shadow=2)])["reason"] == "layover or shadow in every frame"
    e = R.rate_event(info, [_row(window_usable=0, window_lost_site_cell=6)])
    assert e["class"] == "blind" and e["reason"].endswith("site cell decorrelated")
    assert R.rate_event(info, [_row(window_usable=2)])["class"] == "thin"
    assert R.rate_event(info, [_row(baseline_usable=3)])["class"] == "thin"
    ok = R.rate_event(info, [_row(), _row(frame=2, window_usable=7, window_on_chain=0)])
    assert ok["class"] == "observable" and ok["best_frame"] == 2 and ok["frames_observable"] == 2
    assert ok["observable_on_continuous_chain"] is True
    vol = R.rate_event({**info, "hazard": "volcano"}, [_row()])
    assert vol["geometry"] == "n/a" and vol["downslope_seen"] is None


def _tile_dataset(tmp):
    """Two sites in one frame: one with good data, one whose site cell never has enough good pixels."""
    from watchtower.loaders.opera_disp_tiles import _save
    rows, disp, good = [], [], []
    ref = "20190101T000000Z"
    dates = pd.date_range("2019-01-13", periods=90, freq="12D")
    for k, d in enumerate(dates):
        sec = d.strftime("%Y%m%dT%H%M%SZ")
        for sta, g in (("evt-ok", 200), ("evt-blind", 3)):
            grid = np.full((16, 16), k, np.int16)
            gd = np.full((16, 16), 200, np.uint8)
            if g < 26:
                grid[2, 3] = -32768                      # site cell (row 300 -> cell 2, col 400 -> cell 3) is missing
                gd[2, 3] = g
            rows.append({"frame": 7, "reference": ref, "secondary": sec, "version": "1.0", "generated": "20250101T000000Z", "sta": sta,
                         "row": 300, "col": 400, "block_row": 256, "block_col": 352, "x0": 0.0, "y0": 0.0, "ionosphere_m": 0.0,
                         "solid_earth_tide_m": 0.0, "component": 1, "temporal_coherence": 0.9})
            disp.append(grid)
            good.append(gd)
    base = tmp / "radar" / "tiles"
    base.mkdir(parents=True)
    _save(base, 7, pd.DataFrame(rows), {"displacement": np.stack(disp), "short_wavelength": np.stack(disp), "good": np.stack(good)})
    sites = {"evt-ok": {"date": "2021-06-01", "frames": [7], "hazard": "landslide", "lat": 35.0, "lon": -120.0, "type": "Slide"},
             "evt-blind": {"date": "2021-06-01", "frames": [7], "hazard": "landslide", "lat": 35.0, "lon": -120.1, "type": "Slide"},
             "evt-noframe": {"date": "2021-06-01", "frames": [], "hazard": "volcano", "lat": 1.0, "lon": 1.0, "type": "X"}}
    p = tmp / "radar" / "opera_disp_sites"
    p.mkdir(parents=True)
    (p / "progress.json").write_text(json.dumps({"sites": sites}))
    q = tmp / "radar" / "opera_disp_s1"
    q.mkdir(parents=True)
    (q / "progress.json").write_text(json.dumps({"frames": {}}))


def test_build_rates_every_selected_site_and_writes_the_files(tmp_path):
    _tile_dataset(tmp_path)
    doc = R.build(tmp_path)
    ev = pd.read_csv(tmp_path / "results/observability/events.csv").set_index("site")
    assert doc["event_sites"] == 3 and doc["rule"] == R.RULE and len(doc["rule_hash"]) == 64
    assert ev.loc["evt-ok", "class"] == "observable"
    assert ev.loc["evt-blind", "class"] == "blind" and "decorrelated" in ev.loc["evt-blind", "reason"]
    assert ev.loc["evt-noframe", "reason"] == "no radar frame covers the site"
    assert (tmp_path / "results/observability/sites.csv").exists() and doc["geometry_read"] is False


def test_static_loader_reads_only_missing_sites(tmp_path):
    from watchtower.loaders import opera_disp_static as S
    _tile_dataset(tmp_path)
    calls = []

    def fake(frame, pts, bbox, search):
        calls.append([p[0] for p in pts])
        return [{"frame": frame, "sta": s, "lon": lo, "lat": la, "los_east": -0.6, "los_north": -0.1, "los_up": 0.79,
                 "layover_shadow": 0, "dem_m": 100.0, "slope_deg": 20.0, "aspect_deg": 90.0} for s, lo, la in pts]

    rep = S.load(tmp_path, search=None, reader=fake, workers=1)
    assert rep["sites_read"] == 2 and calls == [["evt-blind", "evt-ok"]]
    assert S.load(tmp_path, search=None, reader=fake, workers=1)["sites_read"] == 0 and len(calls) == 1
    doc = R.build(tmp_path)
    assert doc["geometry_read"] is True and doc["observable_landslide_geometry"] == {"good": 1}


def test_registered_runner_uses_the_rating_only_if_it_is_the_locked_rule(tmp_path):
    from watchtower.detectors.registered import by_class, observability_classes
    _tile_dataset(tmp_path)
    R.build(tmp_path)
    ok, _ = observability_classes(tmp_path, {"rule": R.RULE, "rule_hash": R.rule_hash()})
    assert ok == {"evt-blind": "blind", "evt-noframe": "blind", "evt-ok": "observable"}
    bad, why = observability_classes(tmp_path, {"rule": R.RULE, "rule_hash": "0" * 64})
    assert bad is None and "changed since the test was locked" in why
    assert by_class({"evt-ok": True, "evt-blind": False}, ok) == {"observable": {"events": 1, "caught": 1},
                                                                   "blind": {"events": 1, "caught": 0}}


def test_planted_change_is_the_speed_change_of_the_planted_part_only():
    from watchtower.lab.detectability import planted_change
    from watchtower.suites.factory import Series
    d = np.datetime64("2020-01-01") + np.arange(0, 480, 6).astype("timedelta64[D]")
    s = Series("x+40mm", "synthetic", "none", 0.0, 0.0, 1, d, np.zeros(len(d)), event_date=d[-1] - np.timedelta64(120, "D"),
               meta={"added_mm": 40})
    dv = planted_change(s)
    assert 100 < dv < 250            # about 40 mm put on in the last 90 days, against almost nothing before
    s0 = Series("x+0mm", "synthetic", "none", 0.0, 0.0, 1, d, np.zeros(len(d)), event_date=s.event_date, meta={"added_mm": 0})
    assert abs(planted_change(s0)) < 1e-9


def test_continuous_chain_class_and_frozen_rating(tmp_path):
    from watchtower.detectors.registered import observability_classes
    _tile_dataset(tmp_path)
    doc = R.build(tmp_path)
    assert len(doc["events_sha256"]) == 64 and doc["by_class_continuous_chain"]["observable"] == 1
    seg, _ = observability_classes(tmp_path, {"rule": R.RULE, "rule_hash": R.rule_hash(), "chain": "segments"})
    cont, _ = observability_classes(tmp_path, {"rule": R.RULE, "rule_hash": R.rule_hash()})
    assert seg["evt-ok"] == cont["evt-ok"] == "observable"


def test_segment_series_keeps_data_after_a_broken_join(tmp_path):
    from watchtower.suites.tiles import tile_series
    _tile_dataset(tmp_path)
    s = tile_series(tmp_path, chain="segments")
    assert s and all(x.segment is not None and len(x.segment) == len(x.mm) for x in s)
    assert all(x.segment is None for x in tile_series(tmp_path))


def test_half_catch_ratio_finds_the_midpoint():
    from watchtower.lab.detectability import half_catch_ratio
    rng = np.random.default_rng(1)
    r = np.exp(rng.uniform(-2, 3, 4000))
    p = 1 / (1 + np.exp(-3 * (np.log(r) - np.log(3.0))))      # true midpoint at ratio 3
    caught = rng.random(4000) < p
    assert 2.6 < half_catch_ratio(r, caught) < 3.4


def test_stack_finds_a_shared_drop_and_counts_a_storm_once():
    from watchtower.lab.stacking import BINS, residual_bins, stack
    rng = np.random.default_rng(0)
    rows = []
    for k in range(40):
        ev = np.datetime64("2020-06-01") + np.timedelta64(k * 9, "D")
        d = ev - np.arange(0, 400, 6)[::-1].astype("timedelta64[D]")
        rel = (d - ev).astype(int).astype(float)
        mm = 0.01 * rel + rng.normal(0, 1, len(d)) - 6 * (rel > -60)       # a 6 mm drop in the last 60 days
        b = residual_bins(d, mm, ev)
        rows += [(str(ev), b)] * (5 if k == 0 else 1)                    # first event repeated: one storm, many sites
    s = stack(rows, rng)
    assert s["event_dates"] == 40 and s["sites"] == 44 and len(s["mean_mm"]) == len(BINS) - 1
    assert s["last_90_days_mean_mm"] < -2 and s["last_90_days_95"][1] < 0
