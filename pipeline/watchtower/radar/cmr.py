"""NASA CMR search for OPERA granules, grouped by frame."""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

from watchtower.fetch import USER_AGENT

CMR = "https://cmr.earthdata.nasa.gov/search/granules.umm_json"
NAME = re.compile(r"OPERA_L3_DISP-S1_IW_F(?P<frame>\d{5})_VV_(?P<ref>\d{8}T\d{6}Z)_(?P<sec>\d{8}T\d{6}Z)"
                  r"_v(?P<version>[\d.]+)_(?P<gen>\d{8}T\d{6}Z)")


def _polygon(umm: dict) -> list[tuple[float, float]]:
    geo = umm.get("SpatialExtent", {}).get("HorizontalSpatialDomain", {}).get("Geometry", {})
    if geo.get("GPolygons"):
        return [(p["Longitude"], p["Latitude"]) for p in geo["GPolygons"][0]["Boundary"]["Points"]]
    r = geo["BoundingRectangles"][0]
    w, e, s, n = r["WestBoundingCoordinate"], r["EastBoundingCoordinate"], r["SouthBoundingCoordinate"], r["NorthBoundingCoordinate"]
    return [(w, s), (e, s), (e, n), (w, n), (w, s)]


def search(short_name: str, bbox: tuple[float, float, float, float], fetch=None, any_file: bool = False) -> list[dict]:
    """All granules intersecting bbox (west, south, east, north), following CMR's search-after paging."""
    out, after = [], None
    q = urllib.parse.urlencode({"short_name": short_name, "bounding_box": ",".join(map(str, bbox)), "page_size": 2000})
    while True:
        headers = {"User-Agent": USER_AGENT, **({"CMR-Search-After": after} if after else {})}
        if fetch:
            body, after_next = fetch(f"{CMR}?{q}", headers)
        else:
            with urllib.request.urlopen(urllib.request.Request(f"{CMR}?{q}", headers=headers), timeout=120) as r:
                body, after_next = r.read(), r.headers.get("CMR-Search-After")
        items = json.loads(body).get("items", [])
        for it in items:
            u = it["umm"]
            urls = [x["URL"] for x in u.get("RelatedUrls", []) if x.get("Type") == "GET DATA"
                    and x["URL"].startswith("https") and (any_file or x["URL"].endswith(".nc"))]
            m = NAME.match(u["GranuleUR"])
            if any_file:
                out.append({"name": u["GranuleUR"], "url": urls[0] if urls else None, "urls": urls})
            elif m and urls:
                ins = next((d["Date"] for d in u.get("ProviderDates", []) if d.get("Type") == "Insert"), None)
                out.append({**m.groupdict(), "frame": int(m["frame"]), "name": u["GranuleUR"], "url": urls[0],
                            "polygon": _polygon(u), "inserted": ins})
        if not items or not after_next:
            return out
        after = after_next


def latest_versions(granules: list[dict]) -> list[dict]:
    """One granule per (frame, reference, secondary): highest version, then newest generation."""
    best = {}
    for g in granules:
        k = (g["frame"], g["ref"], g["sec"])
        if k not in best or (g["version"], g["gen"]) > (best[k]["version"], best[k]["gen"]):
            best[k] = g
    return sorted(best.values(), key=lambda g: (g["frame"], g["ref"], g["sec"]))


def inside(lon: float, lat: float, poly: list[tuple[float, float]]) -> bool:
    """Ray casting point-in-polygon (lon/lat; fine for frames that do not cross the date line)."""
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit
