import json

import pandas as pd

from watchtower.loaders import opera_disp_sites as S
from tests.test_disp_loader import POLY, _g, fake_reader


def _labels(tmp_path):
    (tmp_path / "labels").mkdir()
    pd.DataFrame({"label_id": ["ls-1", "ls-2", "ls-3"], "grade": ["A", "A", "A"], "site_name": ["Debris Slide", "Rockfall", "slide"],
                  "lat": [37.1, 37.2, 37.1], "lon": [-118.5, -118.4, -118.5], "start_year": [2019, 2019, 2019],
                  "start_month": [6, 6, 6], "start_day": [1, 1, 1]}).to_csv(tmp_path / "labels/usgs_landslide_inventory.csv.gz", index=False)
    pd.DataFrame({"label_id": ["gvp-1"], "grade": ["A"], "site_name": ["Old"], "lat": [37.0], "lon": [-118.0],
                  "start_year": [-8230], "start_month": [1], "start_day": [1]}).to_csv(tmp_path / "labels/smithsonian_gvp_eruptions.csv", index=False)


def test_selects_slow_types_dedupes_and_reads_site_plus_ring(tmp_path):
    _labels(tmp_path)
    listing = [_g("20190115T015033Z"), _g("20140101T000000Z"), _g("20190701T015033Z")]
    rep = S.load(tmp_path, search=lambda *a, **k: listing, reader=fake_reader, workers=1)
    assert rep["sites_selected"] == 1  # rockfall dropped, duplicate point+day dropped, BCE eruption dropped
    df = pd.read_csv(tmp_path / "radar/opera_disp_sites/F16942.csv.gz", dtype={"sta": str})
    assert set(df.secondary) == {"20190115T015033Z", "20190701T015033Z"}  # 2014 product is outside the window
    assert sorted(df.sta.unique()) == ["ls-1", "ls-1~E", "ls-1~N", "ls-1~S", "ls-1~W"]
    prog = json.loads((tmp_path / "radar/opera_disp_sites/progress.json").read_text())
    assert prog["sites"]["ls-1"]["frames"] == [16942]
    assert S.load(tmp_path, search=lambda *a, **k: listing, reader=fake_reader, workers=1)["product_reads_this_run"] == 0
