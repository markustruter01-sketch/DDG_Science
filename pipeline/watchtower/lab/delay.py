"""Measurement (build-order step 4): how long after the satellite pass is each DISP-S1 product made?

delay = NASA generation time minus pass time, per product, over every product already read. Reported for the
forward era (passes in the last 180 days before the newest pass read, made by NASA's routine processing) and,
for context only, for the whole archive (old passes were reprocessed in bulk, so their delay is not a real wait).
The registered delay for back-tests is the forward era's 90th percentile, rounded up to a whole day: a cautious figure.
Caveat: only the latest product version is read, so a first version may have been out earlier (delay over-stated).
Output: results/experiments/delay_v1.json.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from watchtower.radar.availability import product_times

OUT = Path("results") / "experiments" / "delay_v1.json"
FORWARD_DAYS = 180


def summary(days: np.ndarray) -> dict:
    if not len(days):
        return {"products": 0}
    q = np.percentile(days, [10, 50, 90])
    return {"products": int(len(days)), "p10_days": round(float(q[0]), 1), "median_days": round(float(q[1]), 1),
            "p90_days": round(float(q[2]), 1), "min_days": round(float(days.min()), 1), "max_days": round(float(days.max()), 1)}


def run(data_dir: Path) -> dict:
    t = product_times(data_dir).dropna(subset=["generated_time"])
    days = ((t.generated_time - t.pass_time).dt.total_seconds() / 86400).to_numpy(float)
    newest = t.pass_time.max() if len(t) else None
    fwd = (t.pass_time >= newest - np.timedelta64(FORWARD_DAYS, "D")).to_numpy() if len(t) else np.array([], bool)
    f = summary(days[fwd])
    doc = {"title": "How long after the satellite pass is each radar product made?", "kind": "measurement",
           "newest_pass_read": newest.strftime("%Y-%m-%d") if newest is not None else None,
           "forward_era": {**f, "window_days": FORWARD_DAYS,
                           "frames": int(t[fwd].frame.nunique()) if len(t) else 0},
           "whole_archive_context_only": summary(days),
           "registered_delay_days": int(math.ceil(f["p90_days"])) if f.get("products") else None,
           "caveat": "Latest product version only, so a first version may have been out earlier. Old passes were reprocessed "
                     "in bulk; their delay is not a real wait and is shown for context only."}
    p = data_dir / OUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc
