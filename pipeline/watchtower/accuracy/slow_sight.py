"""Registered question slow-sight-v1: of the slow landslides USGS mapped as moving, how many does our chain see moving?

This file holds the frame rule (used before lock, geometry only) and, once locked, the check itself.
The rules are in experiments/drafts/slow-sight-v1.json (then experiments/registered/); this code follows them.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

ID = "slow-sight-v1"
FIRST, LAST = "20160701", "20261130"     # secondary dates read, inclusive (fixed in the registration)
GOOD_GEOMETRY = 0.2                       # share of downslope motion seen; below it the site is reported, not judged


def downslope_los(los_enu: tuple[float, float, float], slope_deg: float, aspect_deg: float) -> float:
    """Signed share of downslope motion along the line of sight (positive = towards the satellite), -1..1."""
    if not all(np.isfinite([*los_enu, slope_deg, aspect_deg])):
        return math.nan
    s, a = math.radians(slope_deg), math.radians(aspect_deg)
    d = (math.sin(a) * math.cos(s), math.cos(a) * math.cos(s), -math.sin(s))
    n = math.sqrt(sum(x * x for x in los_enu)) or math.nan
    return sum(x * y for x, y in zip(d, los_enu)) / n


def choose_frames(static: pd.DataFrame, products: dict[int, int]) -> dict:
    """Per site: the frame that sees the most downslope motion, from NASA's geometry layers only (no movement values).
    Candidates: no layover or shadow at the site, a look vector, slope and aspect, and at least one product in range.
    Ties: more products in range, then the lower frame number."""
    by_site, none = {}, {}
    for sta, g in static.groupby("sta"):
        best = None
        for r in g.itertuples():
            n = int(products.get(int(r.frame), 0))
            if n < 1 or r.layover_shadow != 0 or pd.isna(r.layover_shadow):
                continue
            p = downslope_los((r.los_east, r.los_north, r.los_up), r.slope_deg, r.aspect_deg)
            if not np.isfinite(p):
                continue
            key = (abs(p), n, -int(r.frame))
            if best is None or key > best[0]:
                best = (key, {"frame": int(r.frame), "lon": float(r.lon), "lat": float(r.lat), "downslope_los": round(p, 4),
                              "geometry": "judged" if abs(p) >= GOOD_GEOMETRY else "poor (reported, not judged)",
                              "products": n})
        if best:
            by_site[sta] = best[1]
        else:
            none[sta] = "no frame without layover or shadow, with a look vector, terrain and products in range"
    reads: dict[str, int] = {}
    for c in by_site.values():
        reads[str(c["frame"])] = c["products"]
    return {"rule": "max |downslope share along line of sight|; ties: more products, lower frame", "first": FIRST, "last": LAST,
            "by_site": dict(sorted(by_site.items())), "no_frame": none, "product_reads_by_frame": dict(sorted(reads.items())),
            "geometry_counts": pd.Series([c["geometry"] for c in by_site.values()]).value_counts().to_dict() if by_site else {}}
