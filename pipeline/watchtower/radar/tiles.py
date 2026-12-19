"""Cube v2: keep the whole block we already download, not nine pixels of it.

NASA's DISP-S1 layers are stored in 256x256-pixel gzip blocks (read from live files, 19 Dec 2026).
Reading any pixel downloads its whole block, about 7.7 km across. This reader takes the block that
holds the site and reduces it to a GRID x GRID table of medians over good pixels (each cell
CELL pixels = 480 m), for both the displacement layer and NASA's short-wavelength layer
(their own version with signals wider than 30 km removed). That gives a local background from
hundreds of pixels, a picture per date, and tilt across the site, at no extra download.

Nothing is filled: a cell with fewer than MIN_GOOD good pixels is missing.
"""

from __future__ import annotations

import numpy as np

from watchtower.radar import disp

BLOCK = 256
GRID = 16
CELL = BLOCK // GRID
MIN_GOOD = 26            # PROPOSED: a cell needs at least 10% of its 256 pixels good
NODATA = -32768
SCALE = 10.0             # stored as int16 tenths of a millimetre: range +-3.27 m, step 0.1 mm
GRID_LAYERS = ("displacement", "short_wavelength_displacement")


def cell_medians(a: np.ndarray, good: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(GRIDxGRID int16 medians in 0.1 mm, GRIDxGRID uint8 good-pixel counts capped at 255). a in metres."""
    h, w = a.shape
    out = np.full((GRID, GRID), NODATA, np.int16)
    cnt = np.zeros((GRID, GRID), np.uint8)
    for i in range(0, h, CELL):
        for j in range(0, w, CELL):
            g = good[i:i + CELL, j:j + CELL]
            n = int(g.sum())
            cnt[i // CELL, j // CELL] = min(n, 255)
            if n >= MIN_GOOD:
                v = np.median(a[i:i + CELL, j:j + CELL][g]) * 1000.0 * SCALE
                out[i // CELL, j // CELL] = int(np.clip(round(float(v)), -32767, 32767))
    return out, cnt


def read_tile(h, lon: float, lat: float) -> dict | None:
    """Reduce the block holding (lon, lat) in an open DISP-S1 file. None if the point is outside the grid."""
    x, y = h["x"][:], h["y"][:]
    wkt = h["spatial_ref"].attrs["crs_wkt"]
    wkt = wkt.decode() if isinstance(wkt, bytes) else wkt
    rc = disp.rowcol(x, y, wkt, lon, lat)
    if rc is None:
        return None
    r, c = rc
    r0, c0 = (r // BLOCK) * BLOCK, (c // BLOCK) * BLOCK
    sl = (slice(r0, min(r0 + BLOCK, len(y))), slice(c0, min(c0 + BLOCK, len(x))))
    mask = h["recommended_mask"][sl]
    out = {"row": r, "col": c, "block_row": r0, "block_col": c0, "x0": float(x[c0]), "y0": float(y[r0]), "pixel_m": float(abs(x[1] - x[0]))}
    for name in GRID_LAYERS:
        a = np.full((BLOCK, BLOCK), np.nan, np.float32)
        m = np.zeros((BLOCK, BLOCK), bool)
        blk = h[name][sl]
        a[: blk.shape[0], : blk.shape[1]] = blk
        m[: blk.shape[0], : blk.shape[1]] = (mask == 1) & np.isfinite(blk)
        g, cnt = cell_medians(a, m)
        out[name] = g
        if name == "displacement":
            out["good"] = cnt
    pt = lambda n: float(h[n][r, c])  # noqa: E731  one pixel, already inside the downloaded block
    out["ionosphere_m"], out["solid_earth_tide_m"] = pt("corrections/ionospheric_delay"), pt("corrections/solid_earth_tide")
    out["component"], out["temporal_coherence"] = int(h["connected_component_labels"][r, c]), pt("temporal_coherence")
    return out


def site_and_background(grid: np.ndarray, row: int, col: int, block_row: int, block_col: int, inner: int = 1, gap: int = 2):
    """(site value, background median, background cell count) in mm from one int16 grid.

    Site = median of the cells within `inner` cells of the site's cell (about 1.4 km square).
    Background = median of cells more than `gap` cells away. Missing cells are ignored.
    """
    g = np.where(grid == NODATA, np.nan, grid / SCALE)
    i, j = (row - block_row) // CELL, (col - block_col) // CELL
    ii, jj = np.indices(g.shape)
    d = np.maximum(np.abs(ii - i), np.abs(jj - j))
    near, far = g[d <= inner], g[d > gap]
    s = float(np.nanmedian(near)) if np.isfinite(near).any() else float("nan")
    b = float(np.nanmedian(far)) if np.isfinite(far).any() else float("nan")
    return s, b, int(np.isfinite(far).sum())
