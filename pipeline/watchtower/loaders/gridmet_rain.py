"""Daily rain at every slow slide, from gridMET (about 4 km, contiguous US, CC0, no login). Build plan 2, WP3.

Used in place of NASA IMERG: finer squares, and IMERG's archive refused our token on 25 Dec 2026 (it needs an extra approval on the
owner's account). Rain is not ground movement, so held-out slides are included; nothing about how they moved is read.
The files store tenths of a millimetre; scale, offset and fill are read from each file, never assumed.
Reads whole years once, then only the current and the previous year (recent days are revised for a while).

Writes context/rain/cells.csv (slide -> grid cell) and context/rain/daily.npz (day, cell, mm: int16 tenths of a mm, -1 missing).
"""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.fetch import get
from watchtower.sources import require_loadable

SOURCE_ID = "gridmet"
URL = "https://www.northwestknowledge.net/metdata/data/pr_{year}.nc"
FIRST_YEAR = 2015
OUT = Path("context") / "rain"
SLIDES = Path("context") / "usgs_slow_landslides.csv"
MAX_CELL_DEG = 0.03                 # a slide further than this from a cell centre is outside the grid
MAX_MM = 700.0                      # more rain in a day than this means the units were misread


def read_year(raw: bytes, lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(days as datetime64, mm [day, slide], cell row, cell column); NaN where missing or off the grid."""
    import h5py
    with h5py.File(io.BytesIO(raw), "r") as h:
        v = h["precipitation_amount"]
        a = {k: np.ravel(v.attrs[k])[0] for k in ("scale_factor", "add_offset", "_FillValue")}
        units = v.attrs["units"].decode() if isinstance(v.attrs["units"], bytes) else str(v.attrs["units"])
        since = h["day"].attrs["units"].decode() if isinstance(h["day"].attrs["units"], bytes) else str(h["day"].attrs["units"])
        if units != "mm" or not since.startswith("days since 1900-01-01"):
            raise ValueError(f"gridMET changed its units: rain {units!r}, day {since!r}")
        glat, glon = h["lat"][:], h["lon"][:]
        i, j = np.abs(glat[None] - lat[:, None]).argmin(1), np.abs(glon[None] - lon[:, None]).argmin(1)
        off = (np.abs(glat[i] - lat) > MAX_CELL_DEG) | (np.abs(glon[j] - lon) > MAX_CELL_DEG)
        r0, r1, c0, c1 = i.min(), i.max() + 1, j.min(), j.max() + 1
        blk = v[:, r0:r1, c0:c1]
        got = blk[:, i - r0, j - c0].astype(float)
        got = np.where(got == a["_FillValue"], np.nan, got * a["scale_factor"] + a["add_offset"])
        got[:, off] = np.nan
        days = np.datetime64("1900-01-01") + np.round(h["day"][:]).astype(int)
    return days, got, i, j


def checks(days: np.ndarray, mm: np.ndarray) -> dict:
    d = np.diff(days).astype(int)
    out = {"days": len(days), "first": str(days[0]), "last": str(days[-1]), "missing_days": int((d - 1).sum()), "repeated_days": int((d < 1).sum()),
           "empty_share": round(float((mm < 0).mean()), 4), "wettest_day_mm": float(mm.max()) / 10, "mean_mm_a_year": round(float(mm[mm >= 0].mean()) / 10 * 365.25)}
    if out["missing_days"] or out["repeated_days"] or out["wettest_day_mm"] > MAX_MM or (mm < -1).any():
        raise ValueError(f"gridMET rain failed its checks: {out}")
    return out


def load(out_dir: Path, fetch=get, today: date | None = None) -> dict:
    require_loadable(SOURCE_ID)
    today = today or date.today()
    s = pd.read_csv(out_dir / SLIDES)
    s = s[s.lat.notna()].reset_index(drop=True)
    base = out_dir / OUT
    old_days, old = np.array([], "datetime64[D]"), None
    if (base / "daily.npz").exists() and list(pd.read_csv(base / "cells.csv").name) == list(s.name):
        with np.load(base / "daily.npz") as z:
            old_days, old = z["day"], z["mm"]
        cells = pd.read_csv(base / "cells.csv")
    years = [y for y in range(FIRST_YEAR, today.year + 1) if old is None or y >= today.year - 1]
    parts, days = [], []
    for y in years:
        d, mm, i, j = read_year(fetch(URL.format(year=y), 600), s.lat.to_numpy(float), s.lon.to_numpy(float))
        if old is None and not parts:
            key = pd.Series(list(zip(i, j)))
            code, first = pd.factorize(key)[0], ~key.duplicated().to_numpy()
            cells = pd.DataFrame({"name": s.name, "cell": code})
        elif not parts:
            first = ~cells.cell.duplicated().to_numpy()
        use = d < np.datetime64(today)
        a = mm[use][:, first]
        parts.append(np.where(np.isfinite(a), np.round(a * 10), -1).astype(np.int16))
        days.append(d[use].astype("datetime64[D]"))
    day, mm = np.concatenate(days), np.concatenate(parts)
    if old is not None:
        keep = old_days < day[0]
        day, mm = np.concatenate([old_days[keep], day]), np.concatenate([old[keep], mm])
    empty = (mm < 0).all(1)                      # the current year's file holds blank days to its end
    while len(day) and empty[len(day) - 1]:
        day, mm = day[:-1], mm[:-1]
    rep = checks(day, mm)
    base.mkdir(parents=True, exist_ok=True)
    cells.to_csv(base / "cells.csv", index=False)
    np.savez_compressed(base / "daily.npz", day=day, mm=mm)
    return {"source_id": "gridmet_rain", "slides": len(cells), "grid_cells": int(mm.shape[1]), "years_read": years, **rep}
