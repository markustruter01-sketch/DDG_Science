from datetime import datetime, timezone

import pandas as pd
import pytest

from watchtower.loaders import usgs_earthquakes as Q

CSV = ("time,latitude,longitude,depth,mag,magType,nst,gap,dmin,rms,net,id,updated,place,type,horizontalError,"
       "depthError,magError,magNst,status,locationSource,magSource\n"
       "{y}-03-01T00:00:00.000Z,1.0,2.0,10,5.1,mww,,,,,us,us{y}a,x,Somewhere,earthquake,,,,,reviewed,us,us\n")


def test_years_joined_and_deduped(tmp_path, monkeypatch):
    monkeypatch.setattr(Q, "require_loadable", lambda sid: None)
    r = Q.load(tmp_path, fetch=lambda url: CSV.format(y=url.split("starttime=")[1][:4]).encode(),
               now=datetime(2016, 6, 1, tzinfo=timezone.utc))
    assert r["events"] == 3 and r["by_year"] == {"2014": 1, "2015": 1, "2016": 1}
    assert len(pd.read_csv(tmp_path / "context" / "usgs_earthquakes_m45.csv.gz")) == 3


def test_query_cap_stops_the_load(tmp_path, monkeypatch):
    monkeypatch.setattr(Q, "require_loadable", lambda sid: None)
    monkeypatch.setattr(Q, "QUERY_CAP", 1)
    with pytest.raises(RuntimeError, match="query cap"):
        Q.load(tmp_path, fetch=lambda url: CSV.format(y=2014).encode(), now=datetime(2014, 6, 1, tzinfo=timezone.utc))
