import io
import zipfile

import pandas as pd

from watchtower.loaders import usgs_landslide_inventory as L
from watchtower.status import counters

HEAD = ",".join(L.EXPECTED)
ROWS = [
    '"1",pt1,2014/04/18 00:00:00,,,"5",Rockfall,AK DOT,u,,n,61.70,-149.23',             # day, confirmed -> A
    '"2",pt2,2011/08/02 00:00:00,2011/08/20 00:00:00,,"8",Slide,X,u,,n,40.0,-120.0',     # 18-day window -> B
    '"3",pt3,2005/01/01 00:00:00,2005/12/31 00:00:00,,"3",Slide,X,u,,n,40.0,-120.0',     # year window -> C
    '"4",pt4,,,,"8",Slide,X,u,,n,40.0,-120.0',                                          # undated -> D
    '"5",pt5,2014/04/18 00:00:00,,,"1",Slide,X,u,,n,13.4,144.7',                         # possible only -> D (Guam, east)
]


def _zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(L.MEMBERS["point"], HEAD + "\n" + "\n".join(ROWS) + "\n")
        z.writestr(L.MEMBERS["polygon"], HEAD + "\n" + ROWS[0].replace("pt1", "ply1") + "\n")
    return buf.getvalue()


def test_grades(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "require_loadable", lambda sid: None)
    r = L.load(tmp_path, fetch=lambda url: _zip())
    assert r["point_by_grade"] == {"A": 1, "B": 1, "C": 1, "D": 2} and r["labels_out"] == 6
    assert r["point_east_of_greenwich"] == 1
    out = pd.read_csv(tmp_path / "labels" / "usgs_landslide_inventory.csv.gz").set_index("label_id")
    assert out.loc["usgsls-pt2", "start_day"] != out.loc["usgsls-pt2", "start_day"]  # NaN: day not claimed
    assert out.loc["usgsls-pt1", "start_day"] == 18
    c = counters(tmp_path)
    assert c["labels"] == 6 and c["labelsGradeA"] == 2


def test_file_is_byte_identical_on_rerun(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "require_loadable", lambda sid: None)
    L.load(tmp_path, fetch=lambda url: _zip())
    a = (tmp_path / "labels" / "usgs_landslide_inventory.csv.gz").read_bytes()
    L.load(tmp_path, fetch=lambda url: _zip())
    assert (tmp_path / "labels" / "usgs_landslide_inventory.csv.gz").read_bytes() == a
