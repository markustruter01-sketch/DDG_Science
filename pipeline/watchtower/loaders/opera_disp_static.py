"""Viewing geometry and terrain at every cube v2 site, from NASA's DISP-S1-STATIC layers (watchtower.radar.static).

Same NASA product family and licence as the displacement files (source opera_disp_s1, CC BY 4.0).
Read once per frame and site; later runs read only sites not yet in the file.
Writes radar/tiles/static.csv. Used by the observability rating.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from watchtower.radar import cmr
from watchtower.radar.static import read_static
from watchtower.sources import require_loadable

SOURCE_ID = "opera_disp_s1"
OUT = Path("radar") / "tiles" / "static.csv"
COLUMNS = ["frame", "sta", "lon", "lat", "los_east", "los_north", "los_up", "layover_shadow", "dem_m", "slope_deg", "aspect_deg"]
WORKERS = 6


def points(data_dir: Path) -> dict[int, list[tuple[str, float, float]]]:
    """frame -> [(sta, lon, lat)] for every site in the tile files."""
    sites = json.loads((data_dir / "radar" / "opera_disp_sites" / "progress.json").read_text())["sites"]
    pp = data_dir / "radar" / "opera_disp_s1" / "progress.json"
    pilot = json.loads(pp.read_text())["frames"] if pp.exists() else {}
    where = {k: (v["lon"], v["lat"]) for k, v in sites.items()}
    where.update({f"gps-{s}": (lo, la) for fp in pilot.values() for s, lo, la in fp["stations"]})
    out = {}
    for c in sorted((data_dir / "radar" / "tiles").glob("F*.csv.gz")):
        frame = int(c.name[1:].split(".")[0])
        stas = sorted(set(pd.read_csv(c, usecols=["sta"], dtype={"sta": str}).sta))
        out[frame] = [(s, *where[s]) for s in stas if s in where]
    return out


def load(out_dir: Path, search=cmr.search, reader=read_static, workers: int = WORKERS) -> dict:
    require_loadable(SOURCE_ID)
    path = out_dir / OUT
    have = pd.read_csv(path, dtype={"sta": str}) if path.exists() else pd.DataFrame(columns=COLUMNS)
    done = set(zip(have.frame.astype(int), have.sta))
    todo = {f: [p for p in pts if (f, p[0]) not in done] for f, pts in points(out_dir).items()}
    todo = {f: pts for f, pts in todo.items() if pts}
    rows, failures = [], []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {}
        for f, pts in todo.items():
            lon, lat = pts[0][1], pts[0][2]
            futs[ex.submit(reader, f, pts, (lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01), search)] = f
        for fut in as_completed(futs):
            try:
                rows += fut.result()
            except Exception as e:
                failures.append(f"F{futs[fut]}: {type(e).__name__}: {e}"[:300])
    out = pd.concat([have, pd.DataFrame(rows, columns=COLUMNS)], ignore_index=True).drop_duplicates(["frame", "sta"], keep="last")
    path.parent.mkdir(parents=True, exist_ok=True)
    out.sort_values(["frame", "sta"])[COLUMNS].to_csv(path, index=False)
    if failures and not rows and todo:
        raise RuntimeError(f"opera_disp_static: every frame failed; first: {failures[0]}")
    left = sum(len(p) for f, p in todo.items()) - len(rows)
    return {"source_id": "opera_disp_static", "frames_read": len(todo) - len(failures), "sites_read": len(rows),
            "sites_left": left, "failed_frames": len(failures), "failures_sample": failures[:3]}
