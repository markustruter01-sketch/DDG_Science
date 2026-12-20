"""Cube v2 loader: one 7.7 km block per site per radar date, kept as a 16x16 grid (watchtower.radar.tiles).

Sites: the same Grade A event sites as opera_disp_sites (same dates window), then the pilot GPS
stations. No ring points are read: the block is its own background. This is a NEW data product;
the suites of the first registered test (site minus four-point ring) are not changed by it.

Writes radar/tiles/F<frame>.csv.gz (one row per product and site, in order) and
radar/tiles/F<frame>.npz (arrays `displacement`, `short_wavelength`, `good`, one 16x16 grid per row,
same order; int16 tenths of a millimetre, -32768 = missing) and radar/tiles/progress.json.
"""

from __future__ import annotations

import io
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.loaders import opera_disp_s1 as pilot
from watchtower.loaders import opera_disp_sites as sites
from watchtower.loaders.opera_disp_s1 import SHORT_NAME, WORKERS, _write_csv_gz
from watchtower.radar import cmr
from watchtower.sources import require_loadable

SOURCE_ID = "opera_disp_s1"
OUT = Path("radar") / "tiles"
TIME_BUDGET_S = 40 * 60
COLUMNS = ["frame", "reference", "secondary", "version", "generated", "sta", "row", "col", "block_row", "block_col", "x0", "y0",
           "ionosphere_m", "solid_earth_tide_m", "component", "temporal_coherence"]
ARRAYS = {"displacement": "displacement", "short_wavelength": "short_wavelength_displacement", "good": "good"}


def read_tiles(g: dict, points: list[tuple[str, float, float]]) -> dict:
    """Worker: one product, the block at each point."""
    import h5py

    from watchtower.radar.remote import bytes_fetched, open_remote
    from watchtower.radar.tiles import read_tile

    t0 = time.time()
    f = open_remote(g["url"], pilot.BLOCK)
    rows = []
    try:
        with h5py.File(f, "r") as h:
            for sta, lon, lat in points:
                t = read_tile(h, lon, lat)
                if t is not None:
                    rows.append({"frame": g["frame"], "reference": g["ref"], "secondary": g["sec"], "version": g["version"],
                                 "generated": g["gen"], "sta": sta, **t})
    except Exception as e:
        raise RuntimeError(f"{type(e).__name__}: {e}") from None
    finally:
        nbytes = bytes_fetched(f)
        f.close()
    return {"name": g["name"], "frame": g["frame"], "rows": rows, "bytes": nbytes, "seconds": time.time() - t0}


def _load(base: Path, f: int):
    c, z = base / f"F{f}.csv.gz", base / f"F{f}.npz"
    if not c.exists():
        return pd.DataFrame(columns=COLUMNS), {k: np.zeros((0, 16, 16), np.uint8 if k == "good" else np.int16) for k in ARRAYS}
    with np.load(z) as d:
        return pd.read_csv(c, dtype={k: str for k in ("sta", "reference", "secondary", "version", "generated")}), {k: d[k] for k in ARRAYS}


def _save(base: Path, f: int, meta: pd.DataFrame, arrs: dict) -> None:
    order = np.argsort(meta[["reference", "secondary", "sta"]].agg("|".join, axis=1).to_numpy(), kind="stable")
    _write_csv_gz(meta.iloc[order][COLUMNS], base / f"F{f}.csv.gz")
    buf = io.BytesIO()
    np.savez_compressed(buf, **{k: v[order] for k, v in arrs.items()})
    (base / f"F{f}.npz").write_bytes(buf.getvalue())


def run_pool(tasks: list[tuple[dict, list]], reader, workers: int, budget_s: float):
    """Read (product, points) tasks in parallel, starting no new file after budget_s. One place for the worker loop.

    Returns (rows by frame, failures, products done, bytes fetched). A failed read is counted, never retried silently.
    """
    t0 = time.time()
    new: dict[int, list] = {}
    failures, done, nbytes = [], 0, 0
    with ProcessPoolExecutor(max_workers=workers) as ex:
        pending, it = {}, iter(tasks)
        while True:
            while len(pending) < workers * 2 and time.time() - t0 < budget_s:
                t = next(it, None)
                if t is None:
                    break
                pending[ex.submit(reader, t[0], t[1])] = t[0]
            if not pending:
                break
            fut = next(as_completed(pending))
            g = pending.pop(fut)
            try:
                res = fut.result()
                new.setdefault(res["frame"], []).extend(res["rows"])
                nbytes += res["bytes"] or 0
                done += 1
            except Exception as e:
                failures.append(f"{g['name']}: {e}"[:300])
    return new, failures, done, nbytes


def merge(base: Path, store: dict, new: dict) -> int:
    """Append new rows to each frame's files (latest read wins on duplicates). Returns rows kept."""
    total = 0
    for f, rows in new.items():
        if not rows:
            continue
        meta, arrs = store[f] if f in store else _load(base, f)
        add = pd.DataFrame([{k: r[k] for k in COLUMNS} for r in rows], columns=COLUMNS)
        arrs = {k: np.concatenate([arrs[k], np.stack([r[src] for r in rows])]) for k, src in ARRAYS.items()}
        meta = pd.concat([meta, add], ignore_index=True)
        keep = ~meta.duplicated(["reference", "secondary", "sta"], keep="last").to_numpy()
        base.mkdir(parents=True, exist_ok=True)
        _save(base, f, meta[keep].reset_index(drop=True), {k: v[keep] for k, v in arrs.items()})
        total += int(keep.sum())
    return total


def load(out_dir: Path, search=cmr.search, reader=read_tiles, workers: int = WORKERS, budget_s: float = TIME_BUDGET_S) -> dict:
    require_loadable(SOURCE_ID)
    t0 = time.time()
    base = out_dir / OUT
    ev, _ = sites.event_sites(out_dir)
    listed: dict[int, dict] = {}
    for la, lo in sorted({(math.floor(a), math.floor(b)) for a, b in zip(ev.lat, ev.lon)}):
        for g in cmr.latest_versions(search(SHORT_NAME, (lo, la, lo + 1, la + 1))):
            listed.setdefault(g["frame"], {})[(g["ref"], g["sec"])] = g
    plon, plat = pilot.PILOT_POINT
    for g in cmr.latest_versions(search(SHORT_NAME, (plon - 0.01, plat - 0.01, plon + 0.01, plat + 0.01))):
        if g["frame"] in pilot.FRAMES:
            listed.setdefault(g["frame"], {})[(g["ref"], g["sec"])] = g
    frames = {f: sorted(d.values(), key=lambda g: (g["ref"], g["sec"])) for f, d in listed.items()}

    pp = out_dir / "radar" / "opera_disp_s1" / "progress.json"
    pilot_st = {int(f): [tuple(s) for s in v["stations"]] for f, v in json.loads(pp.read_text())["frames"].items()} if pp.exists() else {}

    tasks, store = [], {}
    for f, gs in frames.items():
        here = [s for s in ev.itertuples() if cmr.inside(s.lon, s.lat, gs[0]["polygon"])]
        if not here and f not in pilot_st:
            continue
        meta, arrs = store[f] = _load(base, f)
        have = set(zip(meta.reference, meta.secondary, meta.sta))
        for g in gs:
            ev_pts = [(s.label_id, s.lon, s.lat) for s in here
                      if sites.months(s.date, -sites.WINDOW_BEFORE_MONTHS) <= g["sec"] <= sites.months(s.date, sites.WINDOW_AFTER_MONTHS)
                      and (g["ref"], g["sec"], s.label_id) not in have]
            pl_pts = [(f"gps-{sta}", lo, la) for sta, lo, la in pilot_st.get(f, []) if (g["ref"], g["sec"], f"gps-{sta}") not in have]
            if ev_pts:
                tasks.append((0, g, ev_pts))      # event sites first
            if pl_pts:
                tasks.append((1, g, pl_pts))
    tasks.sort(key=lambda t: (t[0], t[1]["frame"], t[1]["sec"]))

    new, failures, done, nbytes = run_pool([(g, pts) for _, g, pts in tasks], reader, workers, budget_s - (time.time() - t0))
    rows_total = merge(base, store, new)
    left = len(tasks) - done
    base.mkdir(parents=True, exist_ok=True)
    (base / "progress.json").write_text(json.dumps({"reads_left": left, "frames": len(store), "grid": 16, "cell_m": 480,
                                                     "units": "int16 tenths of a millimetre; -32768 = missing"}, indent=1, sort_keys=True) + "\n")
    if failures and not done:
        raise RuntimeError(f"opera_disp_tiles: every product failed; first: {failures[0]}")
    return {"source_id": "opera_disp_tiles", "frames": len(store), "product_reads_this_run": done, "failed": len(failures),
            "product_reads_left": left, "megabytes_fetched": round(nbytes / 1e6, 1), "minutes": round((time.time() - t0) / 60, 1),
            "failures_sample": failures[:3]}
