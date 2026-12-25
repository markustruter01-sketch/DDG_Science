"""NASA's coregistered radar images (OPERA CSLC-S1), read in small windows, for our own movement processing (plan 3, "raw radar").

Each file is one Sentinel-1 burst on a fixed map grid (5 m east, 10 m north), one complex number a cell. Geometry and terrain phase are
already removed by NASA, so the phase difference of two dates is movement plus air plus noise. Unlike the finished product, no date is
ever estimated together with a later one. Same licence and archive host as DISP-S1.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

import numpy as np

from watchtower.fetch import USER_AGENT

SHORT_NAME = "OPERA_L2_CSLC-S1_V1"
NAME = re.compile(r"OPERA_L2_CSLC-S1_(?P<burst>T\d{3}-\d{6}-IW\d)_(?P<date>\d{8}T\d{6}Z)_(?P<gen>\d{8}T\d{6}Z)_(?P<sat>S1\w)_VV_v(?P<version>[\d.]+)")
CMR = "https://cmr.earthdata.nasa.gov/search/granules.umm_json?"
BLOCK = 256 * 1024


def search(lon: float, lat: float) -> list[dict]:
    """Latest version of every burst image over a point (names, dates and links only)."""
    best, after = {}, None
    q = CMR + urllib.parse.urlencode({"short_name": SHORT_NAME, "point": f"{lon},{lat}", "page_size": 2000})
    while True:
        with urllib.request.urlopen(urllib.request.Request(q, headers={"User-Agent": USER_AGENT, **({"CMR-Search-After": after} if after else {})}), timeout=120) as r:
            items, after = json.load(r)["items"], r.headers.get("CMR-Search-After")
        for i in items:
            m = NAME.match(i["umm"]["GranuleUR"])
            url = next((x["URL"] for x in i["umm"].get("RelatedUrls", []) if x["URL"].startswith("https") and x["URL"].endswith(".h5")), None)
            if m and url:
                g = {**m.groupdict(), "name": i["umm"]["GranuleUR"], "url": url}
                k = (g["burst"], g["date"][:8])
                if k not in best or (g["version"], g["gen"]) > (best[k]["version"], best[k]["gen"]):
                    best[k] = g
        if not items or not after:
            return sorted(best.values(), key=lambda g: (g["burst"], g["date"]))


def matching_burst(images: list[dict], pass_dates: set[str]) -> str | None:
    """The burst flown on the given pass dates (YYYYMMDD), so both products look from the same side."""
    n: dict = {}
    for g in images:
        n[g["burst"]] = n.get(g["burst"], 0) + (g["date"][:8] in pass_dates)
    b = max(sorted(n), key=n.get, default=None)
    return b if b and n[b] else None


def read_window(g: dict, box: tuple[float, float, float, float]) -> dict:
    """box: lon/lat bounds (west, south, east, north). The complex window and its map coordinates."""
    import h5py
    from pyproj import Transformer

    from watchtower.radar.remote import bytes_fetched, open_remote
    f = open_remote(g["url"], BLOCK)
    try:
        with h5py.File(f, "r") as h:
            x, y = h["data/x_coordinates"][:], h["data/y_coordinates"][:]
            epsg = int(np.ravel(h["data/projection"].attrs.get("spatial_epsg", h["data/projection"][()]))[0]) if "data/projection" in h else None
            t = Transformer.from_crs(4326, epsg, always_xy=True)
            px, py = t.transform(np.array([box[0], box[2], box[0], box[2]]), np.array([box[1], box[1], box[3], box[3]]))
            c = np.nonzero((x >= px.min()) & (x <= px.max()))[0]
            r = np.nonzero((y >= py.min()) & (y <= py.max()))[0]
            if len(c) < 20 or len(r) < 20:
                raise RuntimeError("window outside this burst")
            z = h["data/VV"][r[0]:r[-1] + 1, c[0]:c[-1] + 1]
            return {"name": g["name"], "date": g["date"][:8], "z": z, "x": x[c], "y": y[r], "epsg": epsg, "bytes": bytes_fetched(f)}
    finally:
        f.close()
