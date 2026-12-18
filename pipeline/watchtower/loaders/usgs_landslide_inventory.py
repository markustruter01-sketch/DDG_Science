"""USGS Landslide Inventories across the United States, version 3 (Feb 2025), as event labels.

Licence: CC0 1.0 (release page read 18 Dec 2026); USGS asks to be credited.
Cite: doi:10.5066/P14AJF8I. Layout read from the live CSV zip on 18 Dec 2026:
  columns fid, USGS_ID, Date_Min, Date_Max, Fatalities, Confidence, LS_Type, Inventory,
          Inv_URL, Info_Source, Notes, Lat_N, Lon_W   (Lon_W holds signed degrees, west negative)
  Date_Min only = date known to the day; Date_Min and Date_Max = a window.
  Confidence: 1 possible, 2 probable, 3 likely, 5 moderate, 8 high (existence/extent, not field accuracy).
Polygons are given as centroids. The same landslide can appear in both files; kept apart by kind.
"""

from __future__ import annotations

import gzip
import io
import json
import zipfile
from pathlib import Path

import pandas as pd

from watchtower.checks import require_pass, run_checks
from watchtower.fetch import get
from watchtower.labels import COLUMNS
from watchtower.sources import require_loadable

SOURCE_ID = "usgs_landslide_inventory"
CSV_ZIP = ("https://www.sciencebase.gov/catalog/file/get/671eef1fd34ed0f827ea9f12"
           "?f=__disk__24%2F9f%2Fae%2F249fae3baf51aaf4c1bc9e02a6d69ac6ff276ffd")
MEMBERS = {"point": "US_Landslide_v3_csv/us_ls_v3_point.csv", "polygon": "US_Landslide_v3_csv/us_ls_v3_poly.csv"}
EXPECTED = ["fid", "USGS_ID", "Date_Min", "Date_Max", "Fatalities", "Confidence", "LS_Type", "Inventory",
            "Inv_URL", "Info_Source", "Notes", "Lat_N", "Lon_W"]
CONFIRMED = 3  # "likely" or better counts as a confirmed event. PROPOSED.


def grade(dmin: pd.Series, dmax: pd.Series, conf: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Precision from the date window; grade D if undated, window over a year, or below CONFIRMED."""
    width = (dmax - dmin).dt.days
    precision = pd.Series("none", index=dmin.index)
    precision[dmin.notna() & (dmax.isna() | (width <= 1))] = "day"
    precision[dmin.notna() & dmax.notna() & (width > 1) & (width <= 31)] = "month"
    precision[dmin.notna() & dmax.notna() & (width > 31) & (width <= 366)] = "year"
    g = precision.map({"day": "A", "month": "B", "year": "C"}).fillna("D")
    g[conf.fillna(0) < CONFIRMED] = "D"
    return precision, g


def to_labels(df: pd.DataFrame, kind: str) -> pd.DataFrame:
    dmin = pd.to_datetime(df["Date_Min"], format="%Y/%m/%d %H:%M:%S", errors="coerce")
    dmax = pd.to_datetime(df["Date_Max"], format="%Y/%m/%d %H:%M:%S", errors="coerce")
    conf = pd.to_numeric(df["Confidence"], errors="coerce")
    precision, g = grade(dmin, dmax, conf)
    out = pd.DataFrame({
        "label_id": "usgsls-" + df["USGS_ID"].astype(str),
        "source_id": SOURCE_ID,
        "hazard": "landslide",
        "kind": f"landslide_{kind}",
        "site_ref": df["Inventory"].astype(str),
        "site_name": df["LS_Type"].fillna("").astype(str),
        "lat": pd.to_numeric(df["Lat_N"], errors="coerce").round(5),
        "lon": pd.to_numeric(df["Lon_W"], errors="coerce").round(5),
        "start_year": dmin.dt.year.astype("Int64"),
        "start_month": dmin.dt.month.where(precision.isin(["day", "month"])).astype("Int64"),
        "start_day": dmin.dt.day.where(precision == "day").astype("Int64"),
        "precision": precision,
        "grade": g,
        "note": "confidence " + conf.astype("Int64").astype(str),
    })
    return out[COLUMNS]


def _write_gz_csv(df: pd.DataFrame, path: Path) -> None:
    """Gzip with a fixed timestamp so unchanged data gives a byte-identical file (no needless commits)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = df.to_csv(index=False).encode("utf-8")
    with open(path, "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", mtime=0, filename="") as gz:
        gz.write(raw)


def load(out_dir: Path, fetch=get) -> dict:
    require_loadable(SOURCE_ID)
    z = zipfile.ZipFile(io.BytesIO(fetch(CSV_ZIP)))
    checks_dir = out_dir / "checks"
    checks_dir.mkdir(parents=True, exist_ok=True)
    parts, report = [], {"source_id": SOURCE_ID}
    for kind, member in MEMBERS.items():
        df = pd.read_csv(z.open(member), dtype=str, keep_default_na=False, na_values=[""])
        if list(df.columns) != EXPECTED:
            raise RuntimeError(f"{SOURCE_ID} {kind}: columns changed: {list(df.columns)}")
        prev_path = checks_dir / f"{SOURCE_ID}_{kind}.json"
        previous = json.loads(prev_path.read_text()) if prev_path.exists() else None
        rep = require_pass(run_checks(df, SOURCE_ID, key=["USGS_ID"], numeric_cols=["Lat_N", "Lon_W", "Confidence"],
                                      previous=previous))
        lat, lon = pd.to_numeric(df["Lat_N"]), pd.to_numeric(df["Lon_W"])
        bad = int((~lat.between(-90, 90) | ~lon.between(-180, 180)).sum())
        if bad:
            raise RuntimeError(f"{SOURCE_ID} {kind}: {bad} coordinates outside the globe")
        labels = to_labels(df, kind)
        parts.append(labels)
        prev_path.write_text(json.dumps(rep.to_dict(), indent=1, sort_keys=True))
        report[f"{kind}_rows_in"] = len(df)
        report[f"{kind}_labels_out"] = len(labels)
        report[f"{kind}_by_grade"] = labels["grade"].value_counts().sort_index().to_dict()
        report[f"{kind}_east_of_greenwich"] = int((lon > 0).sum())
    allp = pd.concat(parts).sort_values("label_id").reset_index(drop=True)
    _write_gz_csv(allp, out_dir / "labels" / f"{SOURCE_ID}.csv.gz")
    report["labels_out"] = len(allp)
    return report
