"""Unified Global Landslide Catalogue (UGLC), point file. Summary only.

Licence CC BY-NC 4.0 (data paper, read 18 Dec 2026): an extra, never core (handoff D18),
and raw records are not re-shared. Cite doi:10.5281/zenodo.18643456.
Layout read from the live file on 18 Dec 2026: pipe-separated, columns
  WKT_GEOM | NEW DATASET | ID | OLD DATASET | OLD ID | VERSION | COUNTRY | ACCURACY | START DATE |
  END DATE | TYPE | PHYSICAL FACTORS | RELIABILITY | RECORD TYPE | FATALITIES | INJURIES | NOTES | LINK
Dates YYYY/MM/DD; RELIABILITY 1 (best) to 10; -99999 and ND mean unknown.

UGLC merges other inventories, some of which we load directly (e.g. the USGS one). Its records
are therefore summarised by original dataset and kept out of the headline label count until the
overlap is measured.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd

from watchtower.fetch import get
from watchtower.sources import require_loadable

SOURCE_ID = "uglc"
POINTS = "https://zenodo.org/api/records/18643456/files/UGLC_point.csv/content"
EXPECTED = ["WKT_GEOM", "NEW DATASET", "ID", "OLD DATASET", "OLD ID", "VERSION", "COUNTRY", "ACCURACY",
            "START DATE", "END DATE", "TYPE", "PHYSICAL FACTORS", "RELIABILITY", "RECORD TYPE",
            "FATALITIES", "INJURIES", "NOTES", "LINK"]
CONFIRMED_RELIABILITY = 5  # 1 best .. 10 worst; at or better than this counts as confirmed. PROPOSED.


def grade(start: pd.Series, end: pd.Series, reliability: pd.Series) -> pd.Series:
    width = (end - start).dt.days
    g = pd.Series("D", index=start.index)
    ok = start.notna() & end.notna()
    g[ok & (width <= 1)] = "A"
    g[ok & (width > 1) & (width <= 31)] = "B"
    g[ok & (width > 31) & (width <= 366)] = "C"
    g[~(reliability.between(1, CONFIRMED_RELIABILITY))] = "D"
    return g


def summarise(chunks) -> dict:
    by_grade, by_dataset, by_country = {}, {}, {}
    rows = bad_geom = 0
    for df in chunks:
        if list(df.columns) != EXPECTED:
            raise RuntimeError(f"{SOURCE_ID}: columns changed: {list(df.columns)}")
        rows += len(df)
        bad_geom += int((~df["WKT_GEOM"].astype(str).str.startswith("POINT (")).sum())
        start = pd.to_datetime(df["START DATE"], format="%Y/%m/%d", errors="coerce")
        end = pd.to_datetime(df["END DATE"], format="%Y/%m/%d", errors="coerce")
        g = grade(start, end, pd.to_numeric(df["RELIABILITY"], errors="coerce"))
        for d, k in ((by_grade, g), (by_dataset, df["OLD DATASET"]), (by_country, df["COUNTRY"])):
            for key, n in k.value_counts().items():
                d[str(key)] = d.get(str(key), 0) + int(n)
    if bad_geom:
        raise RuntimeError(f"{SOURCE_ID}: {bad_geom} rows without a point geometry")
    top = lambda d, n: dict(sorted(d.items(), key=lambda kv: -kv[1])[:n])
    return {"rows": rows, "by_grade": dict(sorted(by_grade.items())), "datasets": len(by_dataset),
            "top_datasets": top(by_dataset, 40), "top_countries": top(by_country, 25)}


def load(out_dir: Path, fetch=get) -> dict:
    require_loadable(SOURCE_ID)
    raw = fetch(POINTS)
    chunks = pd.read_csv(io.BytesIO(raw), sep="|", dtype=str, keep_default_na=False, chunksize=200_000)
    summary = summarise(chunks)
    out = out_dir / "summaries" / f"{SOURCE_ID}_points.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=1, sort_keys=True))
    return {"source_id": SOURCE_ID, "rows": summary["rows"], "by_grade": summary["by_grade"],
            "datasets": summary["datasets"], "in_headline_count": False}
