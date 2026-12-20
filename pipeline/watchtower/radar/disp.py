"""Reading OPERA DISP-S1 values at points, and rebasing them into one continuous series.

Layout read from a live granule on 19 Dec 2026 (frame 16942): layers displacement,
recommended_mask, temporal_coherence on a 30 m UTM grid, 256x256 gzip chunks.
displacement is metres along the line of sight; positive = apparent motion towards the satellite.
Each granule is relative to its reference date and to a reference pixel
(corrections/reference_point attributes). Masks: recommended_mask 1 = good, 0 = bad, 255 = no data.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

HALF = 1  # 3x3 window around the station's pixel


def rowcol(x: np.ndarray, y: np.ndarray, crs_wkt: str, lon: float, lat: float) -> tuple[int, int] | None:
    from pyproj import CRS, Transformer

    t = Transformer.from_crs("EPSG:4326", CRS.from_wkt(crs_wkt), always_xy=True)
    xx, yy = t.transform(lon, lat)
    dx, dy = x[1] - x[0], y[1] - y[0]
    c, r = int(round((xx - x[0]) / dx)), int(round((yy - y[0]) / dy))
    if HALF <= r < len(y) - HALF and HALF <= c < len(x) - HALF:
        return r, c
    return None


def window_stats(disp: np.ndarray, mask: np.ndarray | None) -> tuple[float, float, int]:
    """(median of good pixels, centre pixel, count of good pixels). Nothing is filled."""
    good = np.isfinite(disp) if mask is None else (np.isfinite(disp) & (mask == 1))
    centre = float(disp[HALF, HALF]) if np.isfinite(disp[HALF, HALF]) else math.nan
    n = int(good.sum())
    return (float(np.median(disp[good])) if n else math.nan), centre, n


def rebase(refs: list[str], values: list[float], secs: list[str] | None = None) -> list[float]:
    """Chain products whose reference date moves forward into one series relative to the first date.

    Same rule as NASA's opera-utils rebase_timeseries: when the reference date changes, add the last
    value seen under the old reference. Checked on live data: each new reference date equals the
    previous product's secondary date. If secs is given and that does not hold (a product is
    missing at the join), or the joining value is missing, everything after stays missing rather
    than guessed. Input must be sorted by (reference, secondary).
    """
    out, offset, prev, prev_sec, current, broken = [], 0.0, 0.0, None, refs[0] if refs else None, False
    for i, (ref, v) in enumerate(zip(refs, values)):
        if ref != current:
            if secs is not None and ref != prev_sec:
                broken = True
            offset += prev
            current = ref
        prev = v
        prev_sec = secs[i] if secs is not None else None
        out.append(math.nan if broken else v + offset)
    return out


def rebase_segments(refs: list[str], values: list[float], secs: list[str] | None = None) -> tuple[list[float], list[int]]:
    """Like rebase, but a missing join starts a new segment instead of ending the series.

    Within a segment values are chained exactly as rebase does. Across a missing join the offset
    between segments is unknown, so it is not guessed: the next segment restarts from its own
    reference date and gets a new segment number. Speeds and changes may be fitted within segments
    (one unknown offset per segment); values from different segments must never be subtracted.
    rebase (and every registered test that used it) is unchanged.
    """
    out, seg, offset, prev, prev_sec, sid = [], [], 0.0, 0.0, None, 0
    current = refs[0] if refs else None
    for i, (ref, v) in enumerate(zip(refs, values)):
        if ref != current:
            if (secs is None or ref == prev_sec) and math.isfinite(prev):
                offset += prev
            else:
                offset, sid = 0.0, sid + 1
            current = ref
        prev = v
        prev_sec = secs[i] if secs is not None else None
        out.append(v + offset if math.isfinite(v) else math.nan)
        seg.append(sid)
    return out, seg


def station_series(df: pd.DataFrame) -> pd.DataFrame:
    """One frame's raw product rows -> chained, tide-corrected line-of-sight series in metres, per station.

    Tide correction: subtract the product's solid_earth_tide layer, as the product's own notes instruct.
    """
    out = []
    for sta, g in df.sort_values(["reference", "secondary"]).groupby("sta", sort=True):
        v = (g["disp_good_median_m"] - g["solid_earth_tide_m"]).to_list()
        chained = rebase(g["reference"].to_list(), v, g["secondary"].to_list())
        out.append(pd.DataFrame({"sta": sta, "date": pd.to_datetime(g["secondary"], format="%Y%m%dT%H%M%SZ"),
                                 "los_m": chained}))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["sta", "date", "los_m"])
