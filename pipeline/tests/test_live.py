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
    monkeypatch.setattr(V, "code_pin", lambda: json.loads(V.PIN.read_text())["code_sha256"])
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


def test_places_draw_one_unbroken_piece_from_zero_and_never_mix_pieces():
    from watchtower.lab import places as P
    n = 40
    dates = np.datetime64("2020-01-01") + 12 * np.arange(n)
    v, seg = np.arange(n, dtype=float) + 7, np.zeros(n, int)
    late = np.where(np.arange(n) < 20, np.nan, v)
    broken, bseg = v.copy(), np.where(np.arange(n) < 12, 0, 1)
    broken[bseg == 1] += 500
    names, mm = P.movement({"dates": dates, "cells": {(0, 0): (v, seg), (0, 1): (v, seg), (0, 2): (late, seg), (0, 3): (v, seg), (0, 4): (v, seg), (1, 0): (broken, bseg)}})
    first, last = mm[0], mm[-1]
    assert names[0] == "2020-01" and abs(first[0]) <= 3 and last[0] == round(np.median(v[dates >= np.datetime64("2021-04-01")]) - v[:5].mean())
    assert all(q[2] is None for q in mm)                         # starts much later than the rest: its zero would not compare
    assert max(q[16] for q in mm if q[16] is not None) < 60      # the 500 mm chain offset is never drawn


def _block(lon, lat, epsg):
    from types import SimpleNamespace

    from pyproj import Transformer
    x, y = Transformer.from_crs(4326, epsg, always_xy=True).transform(lon, lat)
    return SimpleNamespace(x0=x - 128 * 30, y0=y + 128 * 30, row=128, col=128, block_row=0, block_col=0)


def test_places_ground_finds_the_files_own_zone_at_a_zone_edge():
    from watchtower.lab import places as P
    for epsg in (32610, 32611):                       # the same place, delivered in either zone
        (nw, ne, se, sw), at = P.ground(-119.98, 49.2, _block(-119.98, 49.2, epsg))
        assert abs(at[8, 8][0] + 119.98) < 0.004 and abs(at[8, 8][1] - 49.2) < 0.003
        assert nw[1] > sw[1] and ne[0] > nw[0] and abs((nw[1] - sw[1]) * 111.2 - 7.68) < 0.1


def test_places_never_draw_held_out_ground():
    from watchtower.lab import places as P
    _, at = P.ground(-120.5, 40.0, _block(-120.5, 40.0, 32610))
    x, y = at[2, 3]
    hide = P.hidden_cells(at, (8, 8), [(x, y, x, y)], [])
    assert (2, 3) in hide and (15, 15) not in hide and 1 < len(hide) < 16
    assert (8, 8) not in P.hidden_cells(at, (8, 8), [], [tuple(at[8, 8])])      # the open site's own cell stays


def test_live_league_code_is_the_code_that_was_locked():
    assert V.code_pin() == json.loads(V.PIN.read_text())["code_sha256"]


def test_exact_calibration_meets_the_budget_and_is_not_stricter_than_needed():
    from types import SimpleNamespace

    from watchtower.detectors import evaluate as E
    rng = np.random.default_rng(3)
    d = np.datetime64("2018-01-01") + 12 * np.arange(300)
    sc = [(SimpleNamespace(quiet_until=d[-1], kind="event"), d, np.exp(3 * rng.normal(size=300))) for _ in range(40)]
    thr, rate = E.calibrate_exact(sc, 0.02)
    assert 0.015 < rate <= 0.02
    assert rate >= sum(E.quiet_alarms(a, b, s.quiet_until, E.calibrate(sc, 0.02))[0] for s, a, b in sc) / (40 * 299 * 12 / 365.25)


def test_sealed_check_stops_a_file_that_shows_held_out_ground(tmp_path):
    import pytest

    from watchtower.lab import places as P
    doc = {"corners": [[-120.0, 40.0], [-119.91, 40.0], [-119.91, 39.931], [-120.0, 39.931]], "site_cell": [0, 0], "mm": [[1] * 256]}
    P.write(tmp_path / P.OUT / "a.json", doc)
    P.check_sealed(tmp_path, [], [(-119.0, 39.0)])
    with pytest.raises(RuntimeError):
        P.check_sealed(tmp_path, [], [(-119.95, 39.96)])
