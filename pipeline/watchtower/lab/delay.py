"""Measurement (build-order step 4): how long after the satellite pass does NASA first list each DISP-S1 product?

v1 (20 Dec 2026) is VOID and kept on the record: it used the generation time of the latest stored version, and every
recent product we held had been re-made in one batch on 19-27 Nov 2026, so it measured that batch, not the wait.

v2: per pass (frame, secondary date), first availability = the earliest CMR insert date over every version NASA lists
(metadata only, no radar values). delay = that minus the pass time. Reported:
- recent: passes first listed in the last 30 days before the newest listing (how late products arrive now);
- by pass month over the last 12 months (history; NASA cleared backlogs in batches);
- censoring: passes from the last 30 days with no product listed yet are missing, so recent figures read low.
Frames: one per frame in radar/tiles/static.csv and radar/slow/static.csv. Run weekly (weekly workflow).
The registered delay for a detector test is chosen at its review, from this file; nothing is fixed here.
Output: results/experiments/delay_v2.json (and delay_v1.json marked VOID).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.radar import cmr

OUT_V1 = Path("results") / "experiments" / "delay_v1.json"
OUT = Path("results") / "experiments" / "delay_v2.json"
RECENT_DAYS = 30
VOID_V1 = ("VOID (20 Dec 2026): used the latest stored version's generation time; every recent product held had been "
           "re-made in one NASA batch on 19-27 Nov 2026, so this measured that batch, not the wait. See delay_v2.json.")


def void_v1(data_dir: Path) -> None:
    p = data_dir / OUT_V1
    if p.exists():
        d = json.loads(p.read_text())
        if d.get("status") != VOID_V1:
            d.update({"status": VOID_V1, "registered_delay_days": None})
            p.write_text(json.dumps(d, indent=1, sort_keys=True) + "\n")


def frame_points(data_dir: Path) -> dict[int, tuple[float, float]]:
    pts = {}
    for f in ("radar/tiles/static.csv", "radar/slow/static.csv"):
        p = data_dir / f
        if p.exists():
            for r in pd.read_csv(p, usecols=["frame", "lon", "lat"]).drop_duplicates("frame").itertuples():
                pts.setdefault(int(r.frame), (float(r.lon), float(r.lat)))
    return pts


def first_listed(granules: list[dict], frame: int) -> pd.DataFrame:
    rows = {}
    for g in granules:
        if g["frame"] != frame or not g.get("inserted"):
            continue
        k = g["sec"]
        ins = datetime.fromisoformat(g["inserted"].replace("Z", "+00:00"))
        rows[k] = min(rows.get(k, ins), ins)
    df = pd.DataFrame([{"frame": frame, "pass_time": datetime.strptime(k, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc),
                        "first_listed": v} for k, v in rows.items()])
    if len(df):
        df["delay_days"] = (df.first_listed - df.pass_time).dt.total_seconds() / 86400
    return df


def q(a: np.ndarray) -> dict:
    if not len(a):
        return {"passes": 0}
    p = np.percentile(a, [10, 50, 90])
    return {"passes": int(len(a)), "p10_days": round(float(p[0]), 1), "median_days": round(float(p[1]), 1),
            "p90_days": round(float(p[2]), 1), "max_days": round(float(a.max()), 1)}


def run(data_dir: Path, search=cmr.search, short_name: str | None = None) -> dict:
    from watchtower.loaders.opera_disp_s1 import SHORT_NAME
    void_v1(data_dir)
    parts, failed = [], []
    for f, (lon, lat) in sorted(frame_points(data_dir).items()):
        try:
            parts.append(first_listed(search(short_name or SHORT_NAME, (lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01)), f))
        except Exception as e:
            failed.append(f"F{f}: {type(e).__name__}: {e}"[:200])
    df = pd.concat([p for p in parts if len(p)], ignore_index=True) if any(len(p) for p in parts) else pd.DataFrame()
    doc = {"title": "How long after the satellite pass does NASA first list each radar product?", "kind": "measurement",
           "frames_queried": len(parts) + len(failed), "frames_failed": len(failed), "failures_sample": failed[:3]}
    if len(df):
        newest = df.first_listed.max()
        recent = df[df.first_listed >= newest - timedelta(days=RECENT_DAYS)]
        last12 = df[df.pass_time >= df.pass_time.max() - timedelta(days=365)]
        doc.update({"newest_listing": newest.strftime("%Y-%m-%d"),
                    "recent": {**q(recent.delay_days.to_numpy()), "window_days": RECENT_DAYS, "frames": int(recent.frame.nunique()),
                               "note": "products first listed in the last 30 days; passes not yet listed are missing, so this reads low"},
                    "last_12_months_by_pass_month": {k: q(g.delay_days.to_numpy()) for k, g in
                                                     last12.groupby(last12.pass_time.dt.strftime("%Y-%m"))},
                    "last_12_months_all": q(last12.delay_days.to_numpy())})
    doc["caveat"] = ("First CMR insert date over every listed version. A version NASA withdrew from the listing cannot be seen, "
                     "so a first availability could have been earlier. Metadata only; no radar values read.")
    p = data_dir / OUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc
