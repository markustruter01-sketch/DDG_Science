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


def rebase(refs: list[str], values: list[float]) -> list[float]:
    """Chain products whose reference date moves forward into one series relative to the first date.

    Same rule as NASA's opera-utils rebase_timeseries (propagate policy): when the reference date
    changes, add the last value seen under the old reference. A gap there makes everything after it
    missing, rather than guessing. Input must be sorted by (reference, secondary).
    """
    out, offset, prev, current = [], 0.0, 0.0, refs[0] if refs else None
    for ref, v in zip(refs, values):
        if ref != current:
            offset += prev
            current = ref
        prev = v
        out.append(v + offset)
    return out
