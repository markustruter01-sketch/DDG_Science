import io

import pandas as pd

from watchtower.loaders import uglc

HEAD = "|".join(uglc.EXPECTED)
ROWS = [
    "POINT (1 2)|UGLC|1|A|x|v|Italy|10|2010/05/01|2010/05/01|slide|T|1|report|0|0|n|l",    # day, reliable -> A
    "POINT (1 2)|UGLC|2|A|x|v|Italy|10|2010/05/01|2010/05/20|slide|T|5|report|0|0|n|l",    # month -> B
    "POINT (1 2)|UGLC|3|B|x|v|Peru|10|1678/01/01|2023/12/31|slide|T|2|report|0|0|n|l",     # huge window -> D
    "POINT (1 2)|UGLC|4|B|x|v|Peru|10|2010/05/01|2010/05/01|slide|T|8|report|0|0|n|l",     # unreliable -> D
]


def test_summary_grades_and_breakdown():
    df = pd.read_csv(io.StringIO(HEAD + "\n" + "\n".join(ROWS)), sep="|", dtype=str, keep_default_na=False)
    s = uglc.summarise([df])
    assert s["rows"] == 4 and s["by_grade"] == {"A": 1, "B": 1, "D": 2}
    assert s["top_datasets"] == {"A": 2, "B": 2} and s["datasets"] == 2


def test_load_writes_summary_only(tmp_path, monkeypatch):
    monkeypatch.setattr(uglc, "require_loadable", lambda sid: None)
    r = uglc.load(tmp_path, fetch=lambda url: (HEAD + "\n" + "\n".join(ROWS)).encode())
    assert r["in_headline_count"] is False
    assert not (tmp_path / "labels").exists()
    assert (tmp_path / "summaries" / "uglc_points.json").exists()
