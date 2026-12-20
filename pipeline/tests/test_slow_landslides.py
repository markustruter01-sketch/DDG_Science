import gzip
import io
import json
import zipfile

import pytest
import shapefile

from watchtower.loaders import usgs_slow_landslides as L


def _zip(records, fields=("Name", "Area", "Flag", "Comments"), prj='GEOGCS["GCS_WGS_1984"]'):
    shp, shx, dbf = io.BytesIO(), io.BytesIO(), io.BytesIO()
    w = shapefile.Writer(shp=shp, shx=shx, dbf=dbf, shapeType=shapefile.POLYGONZ)
    for f in fields:
        w.field(f, "C", 254)
    for rings, rec in records:
        w.polyz(rings) if rings else w.null()
        w.record(*rec)
    w.close()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for ext, b in (("shp", shp), ("shx", shx), ("dbf", dbf)):
            z.writestr(f"wcSlides.{ext}", b.getvalue())
        z.writestr("wcSlides.prj", prj)
    return out.getvalue()


SQUARE = [[[-123.0, 41.0, 0], [-123.0, 41.01, 0], [-122.99, 41.01, 0], [-122.99, 41.0, 0], [-123.0, 41.0, 0]]]


def _fetch(blob):
    item = {"files": [{"name": L.ZIP_NAME, "url": "zip"}]}
    return lambda url: json.dumps(item).encode() if url == L.ITEM else blob


def test_loads_outlines_centroids_and_flags(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "require_loadable", lambda sid: None)
    blob = _zip([(SQUARE, ["wc1", "104066", "2", "ALOS2 captured only (2015-2019)"]),
                 (SQUARE, ["wc2", "5000", "4", "rock glacier"]), (None, ["wc3", "7", "1", ""])])
    rep = L.load(tmp_path, fetch=_fetch(blob))
    assert rep["rows_in"] == rep["rows_out"] == 3 and rep["no_outline"] == 1
    assert rep["by_flag"] == {"ALOS": 1, "ALOS-2": 1, "rock glacier": 1}
    import pandas as pd
    df = pd.read_csv(tmp_path / "context" / "usgs_slow_landslides.csv")
    assert df.loc[0, "lat"] == pytest.approx(41.005) and df.loc[0, "lon"] == pytest.approx(-122.995)
    gj = json.loads(gzip.decompress((tmp_path / "context" / "usgs_slow_landslides.geojson.gz").read_bytes()))
    assert df.loc[2, "lat"] != df.loc[2, "lat"]                   # blank, not invented
    assert len(gj["features"]) == 2 and len(gj["features"][0]["geometry"]["coordinates"][0][0]) == 2


def test_refuses_a_changed_file(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "require_loadable", lambda sid: None)
    with pytest.raises(RuntimeError, match="fields changed"):
        L.load(tmp_path, fetch=_fetch(_zip([(SQUARE, ["wc1", "1", "2"])], fields=("Name", "Area", "Flag"))))
    with pytest.raises(RuntimeError, match="WGS84"):
        L.load(tmp_path, fetch=_fetch(_zip([(SQUARE, ["wc1", "1", "2", ""])], prj="PROJCS[UTM]")))
    with pytest.raises(RuntimeError, match="unknown flags"):
        L.load(tmp_path, fetch=_fetch(_zip([(SQUARE, ["wc1", "1", "9", ""])])))


def test_split_is_fixed_by_name_and_drops_rock_glaciers(tmp_path):
    import pandas as pd

    from watchtower.suites import slow
    (tmp_path / "context").mkdir()
    rows = [{"name": f"wc{i}", "flag": 4 if i == 0 else 3, "lat": 40.0 if i != 1 else None, "lon": -123.0,
             "area_m2": 1, "seen_by": "both"} for i in range(200)]
    pd.DataFrame(rows).to_csv(tmp_path / "context" / "usgs_slow_landslides.csv", index=False)
    tr, ho = slow.sites(tmp_path, "train"), slow.sites(tmp_path, "heldout")
    assert len(tr) + len(ho) == 198 and not set(tr.name) & set(ho.name)
    assert slow.held_out("wc312") == slow.held_out("wc312") and 60 < len(ho) < 140


def test_frame_choice_uses_geometry_only_and_skips_layover():
    import pandas as pd

    from watchtower.accuracy.slow_sight import choose_frames, downslope_los
    # east-facing 30 degree slope moves east and down: seen from the west it moves away strongly, from the east barely
    assert downslope_los((-0.6, 0.0, 0.8), 30, 90) == pytest.approx(-0.92, abs=0.01)
    assert downslope_los((0.6, 0.0, 0.8), 30, 90) == pytest.approx(0.12, abs=0.01)
    st = pd.DataFrame([
        {"frame": 1, "sta": "wc1", "lon": -123, "lat": 41, "los_east": 0.6, "los_north": 0, "los_up": 0.8, "layover_shadow": 0, "dem_m": 1, "slope_deg": 30, "aspect_deg": 90},
        {"frame": 2, "sta": "wc1", "lon": -123, "lat": 41, "los_east": -0.6, "los_north": 0, "los_up": 0.8, "layover_shadow": 0, "dem_m": 1, "slope_deg": 30, "aspect_deg": 90},
        {"frame": 3, "sta": "wc1", "lon": -123, "lat": 41, "los_east": 0.0, "los_north": 1, "los_up": 0.0, "layover_shadow": 1, "dem_m": 1, "slope_deg": 30, "aspect_deg": 90},
        {"frame": 2, "sta": "wc2", "lon": -123, "lat": 41, "los_east": -0.6, "los_north": 0, "los_up": 0.8, "layover_shadow": 1, "dem_m": 1, "slope_deg": 30, "aspect_deg": 90},
    ])
    c = choose_frames(st, {1: 10, 2: 300, 3: 300})
    assert c["by_site"]["wc1"]["frame"] == 2 and abs(c["by_site"]["wc1"]["downslope_los"]) > 0.2
    assert "wc2" in c["no_frame"] and c["product_reads_by_frame"] == {str(c["by_site"]["wc1"]["frame"]): c["by_site"]["wc1"]["products"]}
