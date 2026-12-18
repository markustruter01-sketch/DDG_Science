"""USGS earthquake catalogue, magnitude 4.5 and above, worldwide, from 2014. Context only (no prediction).

USGS data are US public domain; USGS asks to be credited. The API returns at most
20,000 events per query (registry limit), so we ask one calendar year at a time and
stop if a year comes close to that cap rather than silently losing events.
"""

from __future__ import annotations

import gzip
import io
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from watchtower.checks import require_pass, run_checks
from watchtower.fetch import get
from watchtower.sources import require_loadable

SOURCE_ID = "usgs_earthquakes"
QUERY = ("https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&orderby=time-asc"
         "&minmagnitude=4.5&starttime={start}&endtime={end}")
FIRST_YEAR = 2014  # Sentinel-1 era. PROPOSED.
QUERY_CAP = 20000
KEEP = ["time", "latitude", "longitude", "depth", "mag", "magType", "id", "place", "type", "status"]


def load(out_dir: Path, fetch=get, now: datetime | None = None) -> dict:
    require_loadable(SOURCE_ID)
    now = now or datetime.now(timezone.utc)
    years = []
    for y in range(FIRST_YEAR, now.year + 1):
        df = pd.read_csv(io.BytesIO(fetch(QUERY.format(start=f"{y}-01-01", end=f"{y + 1}-01-01"))))
        if len(df) >= QUERY_CAP:
            raise RuntimeError(f"{SOURCE_ID}: {y} returned {len(df)} events, at the query cap; split the query")
        years.append(df)
    df = pd.concat(years, ignore_index=True)
    missing = [c for c in KEEP if c not in df.columns]
    if missing:
        raise RuntimeError(f"{SOURCE_ID}: columns missing: {missing}")
    df = df[KEEP].drop_duplicates("id", keep="last").sort_values(["time", "id"]).reset_index(drop=True)
    rep = require_pass(run_checks(df, SOURCE_ID, key=["id"], date_col="time",
                                  numeric_cols=["latitude", "longitude", "depth", "mag"]))
    out = out_dir / "context" / f"{SOURCE_ID}_m45.csv.gz"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", mtime=0, filename="") as gz:
        gz.write(df.to_csv(index=False).encode("utf-8"))
    return {"source_id": SOURCE_ID, "events": len(df), "first": rep.date_min, "last": rep.date_max,
            "by_year": df["time"].str[:4].value_counts().sort_index().to_dict(), "check_reviews": rep.reviews}
