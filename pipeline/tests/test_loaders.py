import json
from datetime import datetime, timezone

import pandas as pd

from watchtower.loaders import smithsonian_gvp, usgs_hans
from watchtower.status import counters

ERUPTIONS = pd.DataFrame({
    "Volcano_Number": [352020, 352020, 352020, 999999],
    "Volcano_Name": ["Guagua Pichincha"] * 3 + ["Nowhere"],
    "Eruption_Number": [1, 2, 3, 4],
    "Activity_Type": ["Confirmed Eruption", "Confirmed Eruption", "Uncertain Eruption", "Confirmed Eruption"],
    "StartDateYearModifier": [None, None, None, None],
    "StartDateYear": [1999, 1660, 1500, -4850],
    "StartDateYearUncertainty": [None, None, None, 1350],
    "StartDateMonth": [9, 10, 0, 0],
    "StartDateDay": [26, 0, 0, 0],
})
VOLCANOES = pd.DataFrame({"Volcano_Number": [352020], "Volcano_Name": ["Guagua Pichincha"],
                          "Latitude": [-0.171], "Longitude": [-78.598]})


def test_gvp_grades_and_places():
    out = smithsonian_gvp.to_labels(ERUPTIONS, VOLCANOES).set_index("label_id")
    assert out.loc["gvp-1", ["precision", "grade"]].tolist() == ["day", "A"]
    assert out.loc["gvp-2", ["precision", "grade"]].tolist() == ["month", "B"]
    assert out.loc["gvp-2", "start_day"] is pd.NA                 # day 0 means unknown, never filled
    assert out.loc["gvp-3", "grade"] == "D"                       # not confirmed
    assert out.loc["gvp-4", "grade"] == "D"                       # year uncertainty given
    assert pd.isna(out.loc["gvp-4", "lat"])                       # no place found: left empty
    assert out.loc["gvp-1", "lat"] == -0.171 and out.loc["gvp-1", "lon"] == -78.598


def test_hans_history_builds_forward(tmp_path, monkeypatch):
    calls = [[{"vnum": "311120", "volcano_name": "Great Sitkin", "obs_abbr": "avo", "alert_level": "WATCH",
               "color_code": "ORANGE", "notice_identifier": "N1", "sent_utc": "2026-12-11 20:56:26"}]]
    calls.append(calls[0] + [{**calls[0][0], "vnum": "332010", "volcano_name": "Kilauea", "notice_identifier": "N2"}])
    feed = iter(calls)
    monkeypatch.setattr(usgs_hans, "get", lambda url: json.dumps(next(feed)).encode())
    monkeypatch.setattr(usgs_hans, "require_loadable", lambda sid: None)
    t = datetime(2026, 12, 18, tzinfo=timezone.utc)
    assert usgs_hans.load(tmp_path, t)["new_notices_recorded"] == 1
    assert usgs_hans.load(tmp_path, t)["new_notices_recorded"] == 1   # only the new notice is added
    hist = pd.read_csv(tmp_path / "official" / "usgs_elevated_history.csv")
    assert len(hist) == 2


def test_counters_count_label_rows(tmp_path):
    (tmp_path / "labels").mkdir()
    smithsonian_gvp.to_labels(ERUPTIONS, VOLCANOES).to_csv(tmp_path / "labels" / "x.csv", index=False)
    assert counters(tmp_path)["labels"] == 4 and counters(tmp_path)["series"] == 0
