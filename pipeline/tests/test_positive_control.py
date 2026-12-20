"""Positive control: the check passes a slide that speeds up in 2023, fails flat ground, and the loader reads only what is missing."""

import json

import numpy as np
import pandas as pd

from watchtower.accuracy import positive_control as PC

SPEC = json.loads(open(__import__("pathlib").Path(__file__).resolve().parents[2] / "experiments/registered/pc-palos-verdes-v1.json").read())["spec"]
CELLS = [(1, 1), (1, 3), (3, 1), (3, 3)]   # the four points, all in one corner of one block


def _write(tmp, moving: bool, seed=0):
    from watchtower.loaders.opera_disp_tiles import _save
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2016-08-13", "2024-12-31", freq="12D")
    t = (dates - pd.Timestamp("2016-08-13")).days.to_numpy() / 365.25
    t23 = np.clip((dates - pd.Timestamp("2023-01-01")).days.to_numpy() / 365.25, 0, None)
    rows, disp, good = [], [], []
    for k, d in enumerate(dates):
        g = rng.normal(0, 1.5, (16, 16))
        if moving:
            for i, j in CELLS:
                g[i, j] += -20 * t[k] - 300 * t23[k]        # mm: slow before 2023, fast after
        grid = np.round(g * 10).astype(np.int16)
        for n, (i, j) in enumerate(CELLS):
            rows.append({"frame": 18904, "reference": "20160801T000000Z", "secondary": d.strftime("%Y%m%dT%H%M%SZ"), "version": "1.0",
                         "generated": "20250101T000000Z", "sta": f"pt{n + 1}", "row": 512 + i * 16 + 8, "col": 768 + j * 16 + 8,
                         "block_row": 512, "block_col": 768, "x0": 0.0, "y0": 0.0, "ionosphere_m": 0.0, "solid_earth_tide_m": 0.0,
                         "component": 1, "temporal_coherence": 0.9})
            disp.append(grid)
            good.append(np.full((16, 16), 200, np.uint8))
    base = tmp / "radar/control" / SPEC["id"]
    base.mkdir(parents=True)
    _save(base, 18904, pd.DataFrame(rows), {"displacement": np.stack(disp), "short_wavelength": np.stack(disp), "good": np.stack(good)})
    (base / "progress.json").write_text(json.dumps({"products_listed": len(dates), "reads_left": 0}))


def test_a_slide_that_speeds_up_in_2023_passes(tmp_path):
    _write(tmp_path, moving=True)
    r = PC.run(tmp_path, SPEC)
    assert r["verdict"] == "PASS" and r["points_passing"] == 4 and r["control_cells"] >= 20
    p = r["points"][0]
    assert p["A_moving_away"] and p["B_sped_up"] and p["C_beats_control"] and p["D_beats_placebo_years"]
    assert -25 < p["change"]["before"]["v"] < -15


def test_flat_ground_fails(tmp_path):
    _write(tmp_path, moving=False)
    assert PC.run(tmp_path, SPEC)["verdict"] == "FAIL"


def test_waits_until_every_read_is_done(tmp_path):
    base = tmp_path / "radar/control" / SPEC["id"]
    base.mkdir(parents=True)
    (base / "progress.json").write_text(json.dumps({"products_listed": 10, "reads_left": 2}))
    assert PC.ready(tmp_path, SPEC) == "radar reads left: 2"


def test_loader_reads_only_missing_products(tmp_path):
    from tests.test_disp_sites import fake_tiles
    from watchtower.loaders import opera_disp_control as L

    def g(sec):
        return {"frame": 18904, "ref": "20160801T000000Z", "sec": sec, "version": "1.0", "gen": "20250101T000000Z",
                "name": f"F18904_{sec}", "url": "x", "polygon": []}
    listing = [g("20170101T000000Z"), g("20230301T000000Z"), g("20250301T000000Z")]   # the last is outside the range
    rep = L.load(tmp_path, search=lambda *a, **k: listing, reader=fake_tiles, workers=1)
    c = rep["checks"][0]
    assert c["products_listed"] == 2 and c["product_reads"] == 2 and c["reads_left"] == 0
    assert L.load(tmp_path, search=lambda *a, **k: listing, reader=fake_tiles, workers=1)["checks"][0]["product_reads"] == 0
