"""NASA's DISP-S1-STATIC layers at a set of points: look direction, layover/shadow, and terrain.

One static product per frame, three GeoTIFFs on the same 30 m grid as the displacement files
(layout read live on 18 Dec 2026, probe run 50393742938):
- *_line_of_sight_enu.tif: 3 float32 bands, east/north/up of the unit vector from ground to satellite, nodata 0;
- *_layover_shadow_mask.tif: uint8, 0 = not masked, 1 shadow, 2 layover, 3 both, 255 fill;
- *_dem.tif: float16 heights in metres (NASA's own DEM for the frame).
Reads are small windows over signed storage links; whole files are never downloaded.
"""

from __future__ import annotations

import math

import numpy as np

from watchtower.radar import cmr

STATIC_NAME = "OPERA_L3_DISP-S1-STATIC_V1"
SUFFIXES = {"los": "_line_of_sight_enu.tif", "mask": "_layover_shadow_mask.tif", "dem": "_dem.tif"}
DEM_HALF = 2   # PROPOSED: slope from a 5 x 5 pixel (150 m) plane fit around the point


def slope_aspect(dem: np.ndarray, pixel_m: float) -> tuple[float, float]:
    """(slope degrees, aspect degrees clockwise from north, the way the slope faces) from a plane fit.

    dem rows run north to south (row 0 is north), columns west to east. NaN if any cell is missing.
    """
    z = np.asarray(dem, float)
    if not np.isfinite(z).all():
        return math.nan, math.nan
    rows, cols = np.indices(z.shape)
    east, north = cols.ravel() * pixel_m, -rows.ravel() * pixel_m
    (dzde, dzdn, _), *_ = np.linalg.lstsq(np.column_stack([east, north, np.ones_like(east)]), z.ravel(), rcond=None)
    slope = math.degrees(math.atan(math.hypot(dzde, dzdn)))
    aspect = math.degrees(math.atan2(-dzde, -dzdn)) % 360 if (dzde or dzdn) else math.nan
    return slope, aspect


def static_urls(frame: int, bbox, search=cmr.search) -> dict:
    st = [g for g in search(STATIC_NAME, bbox, any_file=True) if f"_F{frame:05d}_" in g["name"]]
    if not st:
        raise RuntimeError(f"no static layers listed for frame {frame}")
    urls = {k: next((u for u in st[0]["urls"] if u.endswith(s)), None) for k, s in SUFFIXES.items()}
    if not all(urls.values()):
        raise RuntimeError(f"frame {frame} static files changed: {st[0]['urls']}")
    return urls


def read_static(frame: int, points, bbox, search=cmr.search) -> list[dict]:
    """One row per (sta, lon, lat): los_east/north/up, layover_shadow, dem_m, slope_deg, aspect_deg (None if missing)."""
    import rasterio
    from pyproj import Transformer

    from watchtower.fetch import resolve_signed_url
    from watchtower.radar.remote import token

    urls, tok = static_urls(frame, bbox, search), token()
    out = {sta: {"frame": frame, "sta": sta, "lon": lon, "lat": lat} for sta, lon, lat in points}
    for kind, url in urls.items():
        with rasterio.open("/vsicurl/" + resolve_signed_url(url, tok)) as r:
            tr = Transformer.from_crs("EPSG:4326", r.crs, always_xy=True)
            north_up = r.transform.e < 0
            for sta, lon, lat in points:
                row, col = r.index(*tr.transform(lon, lat))
                o = out[sta]
                if kind == "dem":
                    w = rasterio.windows.Window(col - DEM_HALF, row - DEM_HALF, 2 * DEM_HALF + 1, 2 * DEM_HALF + 1)
                    z = r.read(1, window=w, boundless=True, fill_value=np.nan).astype(float)
                    z = z if north_up else z[::-1]
                    s, a = slope_aspect(z, abs(r.transform.a))
                    c = z[DEM_HALF, DEM_HALF]
                    o.update(dem_m=_f(c, 1), slope_deg=_f(s, 1), aspect_deg=_f(a, 1))
                    continue
                v = r.read(window=rasterio.windows.Window(col, row, 1, 1), boundless=True, fill_value=r.nodata or 0)[:, 0, 0]
                if kind == "los":
                    for n, x in zip(("los_east", "los_north", "los_up"), v):
                        o[n] = None if x == r.nodata else round(float(x), 6)
                else:
                    o["layover_shadow"] = None if v[0] == r.nodata else int(v[0])
    return list(out.values())


def _f(x, n):
    return round(float(x), n) if np.isfinite(x) else None
