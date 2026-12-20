"""Radar at the slow-mover TRAINING sites (split slow-v1, watchtower.suites.slow) for the registered question slow-sight-v1.

Part A, allowed before the question is locked (no movement values): NASA's DISP-S1-STATIC geometry at every
(frame, site) pair, and the frame chosen per site by the rule in watchtower.accuracy.slow_sight.choose_frames.
Part B, only once experiments/registered/slow-sight-v1.json exists: cube v2 tiles at each site in its chosen frame,
for every product whose secondary date lies in the registration's range. Held-out sites are never read here.

Writes radar/slow/static.csv, radar/slow/frames.json, radar/slow/F<frame>.csv.gz + .npz, radar/slow/progress.json.
Same NASA product and licence as opera_disp_s1 (CC BY 4.0).
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from watchtower.accuracy import slow_sight
from watchtower.loaders.opera_disp_s1 import SHORT_NAME, WORKERS
from watchtower.loaders.opera_disp_static import COLUMNS as STATIC_COLUMNS
from watchtower.loaders.opera_disp_tiles import _load, merge, read_tiles, run_pool
from watchtower.radar import cmr
from watchtower.radar.static import read_static
from watchtower.sources import require_loadable
from watchtower.suites import slow

SOURCE_ID = "opera_disp_s1"
OUT = Path("radar") / "slow"
REG_DIR = Path(__file__).resolve().parents[3] / "experiments" / "registered"
TIME_BUDGET_S = 40 * 60


def listing(sites: pd.DataFrame, search=cmr.search) -> dict[int, list[dict]]:
    """frame -> latest-version products (metadata only), for frames holding at least one site."""
    listed: dict[int, dict] = {}
    for la, lo in sorted({(int(a // 1), int(b // 1)) for a, b in zip(sites.lat, sites.lon)}):
        for g in cmr.latest_versions(search(SHORT_NAME, (lo, la, lo + 1, la + 1))):
            listed.setdefault(g["frame"], {})[(g["ref"], g["sec"])] = g
    return {f: sorted(d.values(), key=lambda g: (g["ref"], g["sec"])) for f, d in listed.items()}


def part_a(out_dir: Path, sites: pd.DataFrame, frames: dict, search, static_reader, workers: int) -> dict:
    path = out_dir / OUT / "static.csv"
    have = pd.read_csv(path, dtype={"sta": str}) if path.exists() else pd.DataFrame(columns=STATIC_COLUMNS)
    done = set(zip(have.frame.astype(int), have.sta))
    todo = {}
    for f, gs in frames.items():
        pts = [(s.name, s.lon, s.lat) for s in sites.itertuples() if cmr.inside(s.lon, s.lat, gs[0]["polygon"])
               and (f, s.name) not in done]
        if pts:
            todo[f] = pts
    rows, failures = [], []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(static_reader, f, pts, (pts[0][1] - 0.01, pts[0][2] - 0.01, pts[0][1] + 0.01, pts[0][2] + 0.01),
                          search): f for f, pts in todo.items()}
        for fut in as_completed(futs):
            try:
                rows += fut.result()
            except Exception as e:
                failures.append(f"F{futs[fut]}: {type(e).__name__}: {e}"[:300])
    st = pd.concat([have, pd.DataFrame(rows, columns=STATIC_COLUMNS)], ignore_index=True).drop_duplicates(["frame", "sta"], keep="last")
    path.parent.mkdir(parents=True, exist_ok=True)
    st.sort_values(["frame", "sta"])[STATIC_COLUMNS].to_csv(path, index=False)
    counts = {f: sum(1 for g in gs if slow_sight.FIRST <= g["sec"][:8] <= slow_sight.LAST) for f, gs in frames.items()}
    choice = slow_sight.choose_frames(st, counts)
    (out_dir / OUT / "frames.json").write_text(json.dumps(choice, indent=1, sort_keys=True) + "\n")
    return {"static_sites_read": len(rows), "static_failed_frames": len(failures), "static_failures_sample": failures[:3],
            "sites_with_a_frame": len(choice["by_site"]), "chosen_frames": len(choice["product_reads_by_frame"]),
            "product_reads_planned": sum(choice["product_reads_by_frame"].values())}


def part_b(out_dir: Path, frames: dict, reader, workers: int, budget_s: float) -> dict:
    choice = json.loads((out_dir / OUT / "frames.json").read_text())
    want: dict[int, list] = {}
    for name, c in choice["by_site"].items():
        want.setdefault(int(c["frame"]), []).append((name, c["lon"], c["lat"]))
    base, tasks, store = out_dir / OUT, [], {}
    for f, pts in want.items():
        meta, arrs = store[f] = _load(base, f)
        have = set(zip(meta.reference, meta.secondary, meta.sta))
        for g in frames.get(f, []):
            if slow_sight.FIRST <= g["sec"][:8] <= slow_sight.LAST:
                todo = [p for p in pts if (g["ref"], g["sec"], p[0]) not in have]
                if todo:
                    tasks.append((g, todo))
    tasks.sort(key=lambda t: (t[0]["frame"], t[0]["sec"]))
    new, failures, done, nbytes = run_pool(tasks, reader, workers, budget_s)
    merge(base, store, new)
    left = len(tasks) - done
    (base / "progress.json").write_text(json.dumps({"reads_left": left, "frames": len(store), "grid": 16, "cell_m": 480,
                                                     "units": "int16 tenths of a millimetre; -32768 = missing"}, indent=1, sort_keys=True) + "\n")
    if failures and not done:
        raise RuntimeError(f"opera_disp_slow: every product failed; first: {failures[0]}")
    return {"product_reads_this_run": done, "product_reads_left": left, "failed": len(failures),
            "megabytes_fetched": round(nbytes / 1e6, 1), "failures_sample": failures[:3]}


def load(out_dir: Path, search=cmr.search, reader=read_tiles, static_reader=read_static, workers: int = WORKERS,
         budget_s: float = TIME_BUDGET_S, reg_dir: Path = REG_DIR) -> dict:
    require_loadable(SOURCE_ID)
    t0 = time.time()
    if not (out_dir / slow.CONTEXT).exists():
        return {"source_id": "opera_disp_slow", "skipped": "slow-mover inventory not loaded yet"}
    sites = slow.sites(out_dir, "train")
    frames = listing(sites, search)
    rep = {"source_id": "opera_disp_slow", "train_sites": len(sites), "frames_listed": len(frames),
           **part_a(out_dir, sites, frames, search, static_reader, workers)}
    if (reg_dir / f"{slow_sight.ID}.json").exists():
        rep.update(part_b(out_dir, frames, reader, workers, budget_s - (time.time() - t0)))
    else:
        rep["movement_reads"] = f"not started: {slow_sight.ID} is not locked"
    rep["minutes"] = round((time.time() - t0) / 60, 1)
    return rep
