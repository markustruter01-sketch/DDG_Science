import gzip
import json

import pandas as pd

from watchtower.loaders import opera_disp_s1 as L

POLY = [(-119.5, 36.5), (-117.5, 36.5), (-117.5, 38.0), (-119.5, 38.0), (-119.5, 36.5)]


def _g(sec, ref="20160707T015033Z", gen="20250617T175432Z", ver="1.0", frame=16942):
    return {"frame": frame, "ref": ref, "sec": sec, "version": ver, "gen": gen, "polygon": POLY,
            "name": f"OPERA_L3_DISP-S1_IW_F{frame}_VV_{ref}_{sec}_v{ver}_{gen}", "url": "https://example.invalid/x.nc"}


def fake_reader(g, stations):
    return {"name": g["name"], "frame": g["frame"], "meta": {"orbit_pass_direction": "Ascending", "track_number": 64},
            "bytes": 10, "seconds": 0.1,
            "rows": [{"frame": g["frame"], "reference": g["ref"], "secondary": g["sec"], "version": g["version"],
                      "generated": g["gen"], "sta": s, "row": 1, "col": 1, "disp_good_median_m": 0.01,
                      "disp_centre_m": 0.01, "good_pixels": 9, "temporal_coherence": 0.9,
                      "solid_earth_tide_m": -0.001, "ref_row": 5, "ref_col": 6} for s, _, _ in stations]}


def fake_los(frame, stations, bbox):
    return [{"frame": frame, "sta": s, "los_east": -0.6, "los_north": -0.1, "los_up": 0.79, "layover_shadow": 0}
            for s, _, _ in stations]


def _data(tmp_path):
    (tmp_path / "catalogues").mkdir()
    (tmp_path / "summaries").mkdir()
    pd.DataFrame({"sta": ["P311", "FAR1", "BAD1"], "lat": [37.18, 10.0, 37.0], "lon": [-118.52, 10.0, -118.0],
                  "num_solutions": [5000, 6000, 7000]}).to_csv(tmp_path / "catalogues/ngl_gps_stations.csv", index=False)
    pd.DataFrame({"sta": ["P311", "FAR1", "BAD1"], "passed": [True, True, False]}).to_csv(
        tmp_path / "summaries/ngl_gps_series_checks.csv", index=False)


def test_reads_only_new_products_and_keeps_station_set(tmp_path):
    _data(tmp_path)
    listing = [_g("20170115T015033Z"), _g("20170127T015033Z")]
    rep = L.load(tmp_path, search=lambda *a, **k: listing, reader=fake_reader, los_reader=fake_los, workers=1)
    assert rep["products_read_this_run"] == 2 and rep["products_failed_this_run"] == 0
    df = pd.read_csv(tmp_path / "radar/opera_disp_s1/F16942.csv.gz", dtype={"sta": str})
    assert list(df.columns) == L.COLUMNS and set(df.sta) == {"P311"} and len(df) == 2  # outside frame and failed checks excluded
    prog = json.loads((tmp_path / "radar/opera_disp_s1/progress.json").read_text())
    assert prog["frames"]["16942"]["holes"] == 0 and prog["frames"]["16942"]["geometry"]["track_number"] == 64
    assert prog["frames"]["16942"]["products_read"] == 2 and prog["frames"]["16942"]["stations"][0][0] == "P311"

    ser = json.loads((tmp_path / "radar/opera_disp_s1/series.json").read_text())
    assert ser["frames"]["16942"]["dates"] == ["2017-01-15", "2017-01-27"]
    assert ser["frames"]["16942"]["stations"]["P311"]["mm"] == [11.0, 11.0]  # 0.01 m minus a -0.001 m tide
    los = pd.read_csv(tmp_path / "radar/opera_disp_s1/los.csv")
    assert list(los.columns) == L.LOS_COLUMNS and len(los) == 1
    rep2 = L.load(tmp_path, search=lambda *a, **k: listing, reader=fake_reader, los_reader=fake_los, workers=1)
    assert rep2["products_read_this_run"] == 0

    # NASA reprocesses one product: only that one is read again, and the old row is replaced.
    listing[1] = _g("20170127T015033Z", gen="20260101T000000Z")
    rep3 = L.load(tmp_path, search=lambda *a, **k: listing, reader=fake_reader, los_reader=fake_los, workers=1)
    assert rep3["products_read_this_run"] == 1
    df = pd.read_csv(tmp_path / "radar/opera_disp_s1/F16942.csv.gz", dtype={"generated": str})
    assert len(df) == 2 and "20260101T000000Z" in set(df.generated)


def test_output_is_byte_identical_for_same_data(tmp_path):
    _data(tmp_path)
    listing = [_g("20170115T015033Z")]
    L.load(tmp_path, search=lambda *a, **k: listing, reader=fake_reader, los_reader=fake_los, workers=1)
    a = (tmp_path / "radar/opera_disp_s1/F16942.csv.gz").read_bytes()
    L.load(tmp_path, search=lambda *a, **k: listing, reader=fake_reader, los_reader=fake_los, workers=1)
    assert (tmp_path / "radar/opera_disp_s1/F16942.csv.gz").read_bytes() == a
    assert gzip.decompress(a).startswith(b"frame,reference")
