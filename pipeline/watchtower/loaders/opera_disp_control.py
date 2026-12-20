"""Radar for registered positive-control checks (idea positive-control-published-case): cube v2 tiles at the points a
check's registration names, for every product of its frame in its date range. Read only after the check is locked.

Writes radar/control/<check id>/F<frame>.csv.gz + .npz (same layout as radar/tiles) and progress.json.
Same NASA product and licence as opera_disp_s1 (CC BY 4.0).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from watchtower.experiments import registry as experiments
from watchtower.loaders.opera_disp_s1 import SHORT_NAME, WORKERS
from watchtower.loaders.opera_disp_tiles import _load, merge, read_tiles, run_pool
from watchtower.radar import cmr
from watchtower.sources import require_loadable

SOURCE_ID = "opera_disp_s1"
IDEA = "positive-control-published-case"
REG_DIR = Path(__file__).resolve().parents[3] / "experiments" / "registered"
OUT = Path("radar") / "control"
TIME_BUDGET_S = 30 * 60
FIRST, LAST = "20160801", "20241231"   # the registration's product range (secondary dates), as written in its suite_set


def point_ids(spec: dict) -> list[tuple[str, float, float]]:
    return [(f"pt{i + 1}", lon, lat) for i, (lon, lat) in enumerate(spec["thresholds"]["points"])]


def load(out_dir: Path, search=cmr.search, reader=read_tiles, workers: int = WORKERS, budget_s: float = TIME_BUDGET_S,
         reg_dir: Path = REG_DIR) -> dict:
    require_loadable(SOURCE_ID)
    t0 = time.time()
    report = []
    for p in sorted(reg_dir.glob("*.json")):
        reg = experiments.load(reg_dir, p.stem)   # raises if a registration was changed after locking
        spec = reg["spec"]
        if spec["idea"] != IDEA:
            continue
        frame, pts = int(spec["thresholds"]["frame"]), point_ids(spec)
        base = out_dir / OUT / spec["id"]
        lons, lats = [x for _, x, _ in pts], [y for _, _, y in pts]
        listed = [g for g in cmr.latest_versions(search(SHORT_NAME, (min(lons) - 0.01, min(lats) - 0.01, max(lons) + 0.01, max(lats) + 0.01)))
                  if g["frame"] == frame and FIRST <= g["sec"][:8] <= LAST]
        meta, _ = store = _load(base, frame)
        have = set(zip(meta.reference, meta.secondary, meta.sta))
        tasks = [(g, [q for q in pts if (g["ref"], g["sec"], q[0]) not in have]) for g in listed]
        tasks = [t for t in tasks if t[1]]
        new, failures, done, nbytes = run_pool(tasks, reader, workers, budget_s - (time.time() - t0))
        merge(base, {frame: store}, new)
        base.mkdir(parents=True, exist_ok=True)
        left = len(tasks) - done
        (base / "progress.json").write_text(json.dumps({"check": spec["id"], "frame": frame, "points": pts, "products_listed": len(listed),
                                                         "reads_left": left, "failed_this_run": len(failures)}, indent=1) + "\n")
        report.append({"check": spec["id"], "frame": frame, "products_listed": len(listed), "product_reads": done,
                       "failed": len(failures), "reads_left": left, "megabytes_fetched": round(nbytes / 1e6, 1),
                       "failures_sample": failures[:3]})
        if listed == []:
            raise RuntimeError(f"opera_disp_control: NASA lists no product for frame {frame} at {spec['id']}'s points")
    return {"source_id": "opera_disp_control", "checks": report, "minutes": round((time.time() - t0) / 60, 1)}
