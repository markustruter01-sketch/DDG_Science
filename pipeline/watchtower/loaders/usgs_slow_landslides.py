"""USGS slow-moving landslides near the U.S. West Coast, mapped from ALOS and ALOS-2 radar, 2007-2019, as context.

Cite: Xu, Y., et al., doi:10.5066/P9OY7FZK (ScienceBase item 5f7c952382ce1d74e7db53c3). Public domain (USGS release).
Layout read from the live file on 20 Dec 2026 (probe-disp run 50568336621):
  wcSlides_polygons.zip holds a shapefile wcSlides.* in WGS84 degrees, POLYGONZ, 706 records,
  fields Name, Area, Flag, Comments (all text). Flag: 1 ALOS only, 2 ALOS-2 only, 3 both, 4 rock glacier.
These are known slow movers (moving in 2007-2019), not dated failures: context for the step-3 question, never labels.
Some records carry an empty shape (no outline): they are kept with blank position and counted as no_outline.
Writes context/usgs_slow_landslides.csv (one row per polygon) and context/usgs_slow_landslides.geojson.gz (outlines).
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
from watchtower.sources import require_loadable

SOURCE_ID = "usgs_slow_landslides"
ITEM = "https://www.sciencebase.gov/catalog/item/5f7c952382ce1d74e7db53c3?format=json"
ZIP_NAME = "wcSlides_polygons.zip"
FIELDS = ["Name", "Area", "Flag", "Comments"]
FLAGS = {"1": "ALOS", "2": "ALOS-2", "3": "both", "4": "rock glacier"}
BOX = (-126.0, 32.0, -116.0, 50.0)            # West Coast; anything outside means the file changed


def ring_centroid(pts: list[tuple[float, float]]) -> tuple[float, float, float]:
    """Area-weighted centroid of one ring in degrees (small polygons, so flat maths is fine). Returns x, y, signed area."""
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        c = x0 * y1 - x1 * y0
        a += c
        cx += (x0 + x1) * c
        cy += (y0 + y1) * c
    if abs(a) < 1e-18:
        xs, ys = zip(*pts)
        return sum(xs) / len(xs), sum(ys) / len(ys), 0.0
    return cx / (3 * a), cy / (3 * a), a / 2


def outline(shape) -> tuple[list[list[list[float]]], float, float]:
    """Rings (2D, 6 dp) and the centroid of the largest ring."""
    bounds = list(shape.parts) + [len(shape.points)]
    rings, best = [], (0.0, 0.0, -1.0)
    for i, j in zip(bounds[:-1], bounds[1:]):
        pts = [(float(x), float(y)) for x, y in shape.points[i:j]]
        rings.append([[round(x, 6), round(y, 6)] for x, y in pts])
        x, y, a = ring_centroid(pts)
        if abs(a) > best[2]:
            best = (x, y, abs(a))
    return rings, best[1], best[0]


def _write_gz(raw: bytes, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", mtime=0, filename="") as gz:
        gz.write(raw)


def read(z: zipfile.ZipFile) -> tuple[pd.DataFrame, list]:
    import shapefile
    r = shapefile.Reader(shp=io.BytesIO(z.read("wcSlides.shp")), shx=io.BytesIO(z.read("wcSlides.shx")),
                         dbf=io.BytesIO(z.read("wcSlides.dbf")))
    fields = [f[0] for f in r.fields[1:]]
    if fields != FIELDS:
        raise RuntimeError(f"{SOURCE_ID}: fields changed: {fields}")
    if "WGS_1984" not in z.read("wcSlides.prj").decode("ascii", "replace"):
        raise RuntimeError(f"{SOURCE_ID}: projection is no longer WGS84")
    rows, feats = [], []
    for sr in r.iterShapeRecords():
        rec = {k: (str(v).strip() if v is not None else "") for k, v in sr.record.as_dict().items()}
        if sr.shape.shapeType == shapefile.NULL or not sr.shape.points:     # kept, with no position; counted in the report
            rows.append({**rec, "lat": None, "lon": None, "min_lon": None, "min_lat": None, "max_lon": None,
                         "max_lat": None, "rings": 0})
            continue
        rings, lat, lon = outline(sr.shape)
        x0, y0, x1, y1 = sr.shape.bbox
        rows.append({**rec, "lat": round(lat, 5), "lon": round(lon, 5), "min_lon": round(x0, 5), "min_lat": round(y0, 5),
                     "max_lon": round(x1, 5), "max_lat": round(y1, 5), "rings": len(rings)})
        feats.append({"type": "Feature", "properties": {"name": rec["Name"]},
                      "geometry": {"type": "Polygon", "coordinates": rings}})
    return pd.DataFrame(rows), feats


def load(out_dir: Path, fetch=get) -> dict:
    require_loadable(SOURCE_ID)
    item = json.loads(fetch(ITEM))
    url = next(f["url"] for f in item["files"] if f.get("name") == ZIP_NAME)
    df, feats = read(zipfile.ZipFile(io.BytesIO(fetch(url))))
    checks_dir = out_dir / "checks"
    checks_dir.mkdir(parents=True, exist_ok=True)
    prev_path = checks_dir / f"{SOURCE_ID}.json"
    previous = json.loads(prev_path.read_text()) if prev_path.exists() else None
    rep = require_pass(run_checks(df[FIELDS], SOURCE_ID, key=["Name"], numeric_cols=["Area", "Flag"], previous=previous))
    bad_flag = int((~df["Flag"].isin(FLAGS)).sum())
    placed = df["lat"].notna()
    outside = int((placed & (~df["lon"].between(BOX[0], BOX[2]) | ~df["lat"].between(BOX[1], BOX[3]))).sum())
    if bad_flag or outside:
        raise RuntimeError(f"{SOURCE_ID}: {bad_flag} unknown flags, {outside} outlines outside the West Coast box")
    out = pd.DataFrame({"name": df["Name"], "flag": df["Flag"].astype(int), "seen_by": df["Flag"].map(FLAGS),
                        "area_m2": pd.to_numeric(df["Area"]).round(0).astype("Int64"), "comments": df["Comments"],
                        "lat": df["lat"], "lon": df["lon"], "min_lat": df["min_lat"], "min_lon": df["min_lon"],
                        "max_lat": df["max_lat"], "max_lon": df["max_lon"], "rings": df["rings"]}
                       ).sort_values("name").reset_index(drop=True)
    ctx = out_dir / "context"
    ctx.mkdir(parents=True, exist_ok=True)
    (ctx / f"{SOURCE_ID}.csv").write_text(out.to_csv(index=False))
    feats.sort(key=lambda f: f["properties"]["name"])
    _write_gz(json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")).encode(),
              ctx / f"{SOURCE_ID}.geojson.gz")
    prev_path.write_text(json.dumps(rep.to_dict(), indent=1, sort_keys=True))
    return {"source_id": SOURCE_ID, "rows_in": len(df), "rows_out": len(out),
            "by_flag": out["seen_by"].value_counts().sort_index().to_dict(),
            "no_outline": int((out["rings"] == 0).sum()), "multi_ring": int((out["rings"] > 1).sum()), "area_m2_median": int(out["area_m2"].median())}
