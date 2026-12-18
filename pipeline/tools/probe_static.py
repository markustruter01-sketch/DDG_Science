"""Probe the OPERA DISP-S1-STATIC layers (look vectors) for one frame. Prints facts; changes nothing."""

from __future__ import annotations

import sys
import time

sys.path.insert(0, "pipeline")
from watchtower.fetch import clean_token, resolve_signed_url  # noqa: E402
from watchtower.radar import cmr  # noqa: E402
from watchtower.radar.remote import token  # noqa: E402


def main(lon: float, lat: float) -> None:
    import rasterio
    from pyproj import Transformer

    st = cmr.search("OPERA_L3_DISP-S1-STATIC_V1", (lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01), any_file=True)
    for s in st:
        print(s["name"])
        for u in s["urls"]:
            print("   ", u)
    s = st[0]
    for u in s["urls"]:
        if not u.endswith(".tif"):
            continue
        t0 = time.time()
        signed = resolve_signed_url(u, token())
        with rasterio.open("/vsicurl/" + signed) as r:
            xx, yy = Transformer.from_crs("EPSG:4326", r.crs, always_xy=True).transform(lon, lat)
            row, col = r.index(xx, yy)
            win = rasterio.windows.Window(col, row, 1, 1)
            vals = r.read(window=win)[:, 0, 0]
            print(f"{u.rsplit('/', 1)[1]}: crs {r.crs} shape {r.height}x{r.width} bands {r.count} dtypes {r.dtypes} "
                  f"nodata {r.nodata} descriptions {r.descriptions} tags {dict(list(r.tags().items())[:8])}")
            for b in range(1, r.count + 1):
                print(f"   band {b} tags {r.tags(b)}")
            print(f"   value at point: {vals}  ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main(float(sys.argv[1]), float(sys.argv[2]))
