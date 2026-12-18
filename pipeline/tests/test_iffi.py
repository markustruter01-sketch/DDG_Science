import json
from datetime import datetime, timedelta, timezone

from watchtower.loaders import iffi


def test_event_dates():
    assert iffi.events("1997-01-03,1984--,1996-05-") == [("1997-01-03", "day"), ("1984", "year"), ("1996-05", "month")]
    assert iffi.events(" ") == []


def _page(start, n, more):
    return json.dumps({"features": [{"attributes": {"objectid": i, "idfrana": str(i), "regione": "Veneto",
                                                    "movimento": "Colamento lento", "attivita": "Attivo",
                                                    "data": "2000-01-02" if i % 2 else " "},
                                     "geometry": {"x": 11.0, "y": 45.0}} for i in range(start, start + n)],
                       "exceededTransferLimit": more}).encode()


def test_pages_until_short_page_and_weekly_refresh(tmp_path, monkeypatch):
    monkeypatch.setattr(iffi, "require_loadable", lambda sid: None)
    monkeypatch.setattr(iffi, "PAGE", 2)
    pages = iter([_page(0, 2, True), _page(2, 2, True), _page(4, 1, False)])
    t = datetime(2026, 12, 18, tzinfo=timezone.utc)
    r = iffi.load(tmp_path, fetch=lambda url: next(pages), now=t, pause=0)
    assert r["landslides"] == 5 and r["labels_by_grade"] == {"A": 2, "B": 0, "C": 0, "D": 3}
    assert r["slow_and_active"] == 5 and r["outside_italy_box"] == 0
    again = iffi.load(tmp_path, fetch=lambda url: (_ for _ in ()).throw(AssertionError("no fetch")), now=t + timedelta(days=1))
    assert "skipped" in again
