import hashlib
import json

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight as S


def _store(tmp_path, n_sites=3, speed=-30.0, seed=0):
    rng = np.random.default_rng(seed)
    (tmp_path / "radar" / "slow").mkdir(parents=True)
    (tmp_path / "context").mkdir()
    secs = pd.date_range("2017-01-05", "2022-12-31", freq="12D")
    rows, grids, inv, by = [], [], [], {}
    for k in range(n_sites):
        name, lon, lat = f"wc{k}", -123.0 + k * 0.5, 41.0
        by[name] = {"frame": 9, "lon": lon, "lat": lat, "downslope_los": -0.8, "geometry": "judged", "products": len(secs),
                    "coverage": 0.9, "site_cell": [8, 8], "block_row": 0, "block_col": 0}
        inv.append({"name": name, "flag": 3, "seen_by": "both" if k else "ALOS-2", "area_m2": 1e5 * (k + 1), "comments": "",
                    "lat": lat, "lon": lon, "min_lat": lat - 0.001, "min_lon": lon - 0.001, "max_lat": lat + 0.001,
                    "max_lon": lon + 0.001, "rings": 1})
        for d in secs:
            t = (d - secs[0]).days / 365.25
            g = rng.normal(0, 1.5, (16, 16))
            g[8, 8] += speed * t
            rows.append({"frame": 9, "reference": "20170105T000000Z", "secondary": d.strftime("%Y%m%dT000000Z"), "version": "1.0",
                         "generated": "20250101T000000Z", "sta": name, "row": 8 * 16 + 3, "col": 8 * 16 + 3, "block_row": 0,
                         "block_col": 0, "x0": 0.0, "y0": 0.0})
            grids.append(np.round(g * 10).astype(np.int16))
    pd.DataFrame(rows).to_csv(tmp_path / "radar" / "slow" / "F9.csv.gz", index=False)
    np.savez(tmp_path / "radar" / "slow" / "F9.npz", displacement=np.stack(grids), good=np.full((len(grids), 16, 16), 200, np.uint8))
    fj = json.dumps({"by_site": by}).encode()
    (tmp_path / "radar" / "slow" / "frames.json").write_bytes(fj)
    pd.DataFrame(inv).to_csv(tmp_path / "context" / "usgs_slow_landslides.csv", index=False)
    spec = json.load(open(S.REG_DIR.parent / "drafts" / "slow-sight-v1.json"))
    spec["thresholds"]["frame_choice_sha256"] = hashlib.sha256(fj).hexdigest()
    return spec


def test_moving_site_seen_quiet_controls_not(tmp_path):
    spec = _store(tmp_path)
    r = S.run(tmp_path, spec)
    assert r["judged_usable_sites"] == 3 and r["S_seen_share"] == 1.0 and r["one_site_per_block"]["sites"] == 1
    assert r["C_control_share"] < 0.05 and r["verdict"] == "INSUFFICIENT"        # 3 sites < 30: too few to judge
    site = next(x for x in r["sites"] if x["site"] == "wc0")
    assert abs(site["speed_mm_yr"] + 30) < 1.5 and site["controls_usable"] > 150


def test_wrong_direction_is_not_seen_and_changed_frame_file_refused(tmp_path):
    spec = _store(tmp_path, speed=+30.0)
    r = S.run(tmp_path, spec)
    assert r["S_seen_share"] == 0.0
    spec["thresholds"]["frame_choice_sha256"] = "0" * 64
    import pytest
    with pytest.raises(RuntimeError, match="changed after"):
        S.run(tmp_path, spec)


def test_usable_rule_and_sign_test():
    th = json.load(open(S.REG_DIR.parent / "drafts" / "slow-sight-v1.json"))["thresholds"]
    d = np.array(pd.date_range("2019-01-01", periods=40, freq="12D").values.astype("datetime64[D]"))
    st = S.series_stats(d, np.zeros(40), np.zeros(40, int), th)
    assert st["usable"] is False and "usable dates" in st["reason"]
    assert S.sign_test_p(np.array([1.0] * 10)) == 2 ** -10
    assert S.sign_test_p(np.array([1.0, -1.0, 0.0])) == 0.75


def test_rule_changes_from_review():
    th = json.load(open(S.REG_DIR.parent / "drafts" / "slow-sight-v1.json"))["thresholds"]
    # R3: a slide that speeds up (Palos Verdes point 2 shape) is seen; the draft's 3 SE rule missed it
    st = {"usable": True, "speed_mm_yr": -10.3, "se_mm_yr": 4.1, "yearly_mm_yr": [-4.3, -2.9, -11.7, -9.3, -11.3, -9.3, -33.3, -31.2]}
    assert S.seen(st, -1, th) and not S.seen_3se(st, -1, th)
    st2 = {**st, "yearly_mm_yr": [-4, 3, -11, 2, -11, 1, -33, 4]}               # right sign in 4 of 8 years: not seen
    assert not S.seen(st2, -1, th) and not S.seen_any_sign(st2, th)
    # R4: exact binomial
    assert S.binom_upper_p(3, 3, 0.5) == 0.125 and S.binom_upper_p(0, 5, 0.1) == 1.0
    # S1: NaN never reaches JSON
    assert S.clean({"a": float("nan"), "b": [np.float64("inf"), 1.0]}) == {"a": None, "b": [None, 1.0]}


def test_coverage_counts_pixels_inside_the_outline():
    from pyproj import CRS
    wkt = CRS.from_epsg(32610).to_wkt()
    from pyproj import Transformer
    t = Transformer.from_crs("EPSG:32610", "EPSG:4326", always_xy=True)
    x = 500000 + 30.0 * np.arange(512)          # pixel centres, 30 m
    y = 4500000 - 30.0 * np.arange(512)
    # a square covering exactly cell (2, 3): rows 32..47, cols 48..63, edges half a pixel outside the centres
    x0, x1, y0, y1 = x[48] - 15, x[63] + 15, y[47] - 15, y[32] + 15
    ring = [list(t.transform(a, b)) for a, b in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))]
    cov = S.cell_coverage([ring], wkt, x, y, 0, 0)
    assert abs(cov[2, 3] - 1.0) < 1e-9 and np.nansum(cov) - cov[2, 3] < 0.07
    assert S.best_cell(cov, 0, 0)[:2] == (2, 3)


def test_loader_freezes_files_after_lock(tmp_path, monkeypatch):
    from watchtower.loaders import opera_disp_slow as L
    (tmp_path / "context").mkdir()
    pd.DataFrame([{"name": "wc1", "flag": 3, "lat": 41.0, "lon": -123.0, "area_m2": 1, "seen_by": "both"}]).to_csv(
        tmp_path / "context" / "usgs_slow_landslides.csv", index=False)
    (tmp_path / "radar" / "slow").mkdir(parents=True)
    (tmp_path / "radar" / "slow" / "frames.json").write_text(json.dumps({"by_site": {}}))
    (tmp_path / "radar" / "slow" / "listing.json").write_text(json.dumps({}))
    reg = tmp_path / "reg"
    reg.mkdir()
    (reg / "slow-sight-v1.json").write_text("{}")
    before = (tmp_path / "radar" / "slow" / "frames.json").read_bytes()
    boom = lambda *a, **k: (_ for _ in ()).throw(AssertionError("listing must not be searched after lock"))  # noqa: E731
    import watchtower.loaders.opera_disp_slow as mod
    monkeypatch.setattr(mod, "require_loadable", lambda sid: None)
    monkeypatch.setattr(mod, "JOBS", {"slow-sight-v1": mod.JOBS["slow-sight-v1"]})
    rep = L.load(tmp_path, search=boom, reg_dir=reg, workers=1)
    assert rep["jobs"]["slow-sight-v1"]["product_reads_left"] == 0 and (tmp_path / "radar" / "slow" / "frames.json").read_bytes() == before


def test_frame_grids_saved_once_and_failures_reported(tmp_path):
    from watchtower.loaders import opera_disp_slow as L
    calls = []

    def reader(g):
        calls.append(g["frame"])
        if g["frame"] == 2:
            raise RuntimeError("502")
        return {"x": np.arange(3.0), "y": np.arange(3.0), "wkt": "W"}
    frames = {f: [{"frame": f, "sec": "20200101T000000Z"}] for f in (1, 2)}
    h, bad = L.frame_grids(tmp_path, [1, 2], frames, reader)
    assert set(h) == {1} and len(bad) == 1 and bad[0].startswith("F2")
    h2, bad2 = L.frame_grids(tmp_path, [1], frames, reader)
    assert calls.count(1) == 1 and h2[1]["wkt"] == "W" and not bad2


def test_shards_balance_products_and_cover_every_frame(tmp_path):
    from watchtower.loaders import opera_disp_slow as L
    (tmp_path / "radar" / "slow").mkdir(parents=True)
    lst = {str(f): [{}] * n for f, n in zip(range(10), (400, 300, 300, 200, 100, 100, 50, 50, 10, 10))}
    (tmp_path / "radar" / "slow" / "listing.json").write_text(json.dumps(lst))
    sh = L.shards(tmp_path, 4)
    assert sorted(sum(sh, [])) == list(range(10)) and len(sh) == 4
    loads = [sum(len(lst[str(f)]) for f in g) for g in sh]
    assert max(loads) - min(loads) <= 100
