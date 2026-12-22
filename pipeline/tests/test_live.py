import json

import numpy as np

from watchtower.forecast import live_league as V
from watchtower.lab import detector_league as D
from watchtower.loaders import opera_disp_live as Lv


def test_every_entrant_forecasts_a_straight_line_sensibly():
    t = np.arange(-1500, 1, 12.0)
    y = 0.02 * t + np.random.default_rng(1).normal(0, 0.2, len(t))
    p = V.predict(t, y)
    assert set(p) == set(V.ENTRANTS)
    assert all(len(v) == len(V.HORIZONS) for v in p.values())
    for n in ("same_speed", "robust_speed", "seasons"):
        assert abs(p[n][-1] - 0.02 * 180) < 0.6
    assert abs(p["nothing_changes"][-1]) < 0.5


def test_one_read_per_block_and_held_out_never_named():
    ch = {"by_site": {"b": {"frame": 1, "block_row": 0, "block_col": 0, "lon": 1, "lat": 2, "site_cell": [1, 1]},
                      "a": {"frame": 1, "block_row": 0, "block_col": 0, "lon": 3, "lat": 4, "site_cell": [2, 2]},
                      "c": {"frame": 1, "block_row": None, "block_col": None, "lon": 3, "lat": 4, "site_cell": None}}}
    assert Lv.blocks(ch) == {1: [("a", 3, 4)]}


def test_loader_reads_only_passes_newer_than_the_frozen_list(tmp_path):
    d = tmp_path / "radar/slow"
    d.mkdir(parents=True)
    (d / "frames.json").write_text(json.dumps({"by_site": {"a": {"frame": 1, "block_row": 0, "block_col": 0, "lon": 1.0, "lat": 2.0, "site_cell": [1, 1]}}}))
    (d / "listing.json").write_text(json.dumps({"1": [{"ref": "r", "sec": "20261110T000000Z"}]}))
    g = lambda sec: {"frame": 1, "ref": "r", "sec": sec, "version": "1", "gen": "x", "name": sec}  # noqa: E731
    rep = Lv.load(tmp_path, search=lambda *_: [g("20261110T000000Z"), g("20261122T000000Z")], reader=None, budget_s=-1)
    assert rep["product_reads_left"] == 1
    assert json.loads((tmp_path / "radar/live/progress.json").read_text())["newest_pass_by_frame"] == {"1": "20261122"}


def _ground(n):
    dates = np.datetime64("2020-01-01") + 12 * np.arange(n)
    return [(1, "1:0:0", "slide", (3, 3), dates, 0.3 * np.arange(n), np.zeros(n, int))]


def test_issue_once_then_score_when_the_radar_arrives(tmp_path, monkeypatch):
    reg = tmp_path / "reg"
    reg.mkdir()
    (reg / f"{V.LEAGUE}.json").write_text(json.dumps({"spec": {"thresholds": {"failure_shape_level": 5}}}))
    monkeypatch.setattr(V.S, "REG_DIR", reg)
    monkeypatch.setattr(V, "cells", lambda d: _ground(120))
    assert V.issue(tmp_path) == 1 and V.issue(tmp_path) == 0
    assert V.score(tmp_path)["forecasts_scored"] == 0
    monkeypatch.setattr(V, "cells", lambda d: _ground(140))
    doc = V.score(tmp_path)
    assert doc["forecasts_scored"] == len(V.ENTRANTS) * len(V.HORIZONS)
    row = next(r for r in doc["table"] if r["model"] == "same_speed" and r["days_ahead"] == 180)
    assert row["typical_miss_mm"] < 0.1 and row["frames_won"] == 1


def test_alarm_level_meets_the_budget_and_filter_finds_its_shape():
    q = [np.random.default_rng(i).normal(size=200) for i in range(20)]
    lv = D.level(q, 100.0)
    assert sum(D.alarms(s, lv) for s in q) / 100.0 <= D.BUDGET
    t = np.arange(0, 700, 12.0)
    y = np.random.default_rng(2).normal(0, 1, len(t))
    ramp = 40 * np.clip((t - t[-1] + 90) / 90, 0, None) ** 3
    assert D.matched_filter(t, y + ramp, None, None) > 5 * D.matched_filter(t, y, None, None)


def test_watch_map_joins_two_published_results(tmp_path):
    from watchtower.lab import watch_map
    for d in ("results/observability", "context"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "results/observability/events.csv").write_text("lat,lon,class\n1,2,observable\n3,4,blind\n")
    (tmp_path / "results/slow-sight-v1.sites.csv").write_text("site,usable,usable_dates\na,True,90\nb,False,30\nc,False,0\n")
    (tmp_path / "context/usgs_slow_landslides.csv").write_text("name,lat,lon\na,5,6\nb,5,6\nc,5,6\n")
    assert watch_map.run(tmp_path) == {"see": 2, "thin": 1, "blind": 2}
