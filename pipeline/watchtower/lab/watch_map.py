"""One small file for the globe: where the radar can see and where it is blind. Joins two published results; adds nothing new.

Each point is [lat, lon, class], class: "see" (enough usable radar), "thin" (some, too little) or "blind".
Event sites: the observability rating. Slow slides: slow-sight-v1 (usable by its registered rule = see; radar reads but too few
usable dates = thin; none at all = blind).
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

OUT = Path("results") / "watch-map.json"


def run(data_dir: Path) -> dict:
    ev = pd.read_csv(data_dir / "results" / "observability" / "events.csv")
    word = {"observable": "see", "thin": "thin", "blind": "blind"}
    pts = {"events": [[round(r.lat, 2), round(r.lon, 2), word[r["class"]]] for _, r in ev.iterrows()]}
    sl = pd.read_csv(data_dir / "results" / "slow-sight-v1.sites.csv").merge(
        pd.read_csv(data_dir / "context" / "usgs_slow_landslides.csv")[["name", "lat", "lon"]], left_on="site", right_on="name")
    pts["slides"] = [[round(r.lat, 2), round(r.lon, 2), "see" if r.usable else "thin" if r.usable_dates > 0 else "blind"] for r in sl.itertuples()]
    allp = pts["events"] + pts["slides"]
    doc = {**pts, "counts": {c: sum(p[2] == c for p in allp) for c in ("see", "thin", "blind")}}
    (data_dir / OUT).write_text(json.dumps(doc, separators=(",", ":"), sort_keys=True) + "\n")
    return doc["counts"]
