"""Radar at the slow-mover sites (split slow-v1, watchtower.suites.slow), one job per registered question (JOBS below).
Written for slow-sight-v1 (training half); slow-speedup-v1 reads the held-out half by the same steps once it is locked.

Part A, allowed before the question is locked (no movement values): NASA's DISP-S1-STATIC geometry at every
(frame, site) pair, the frame chosen per site by watchtower.accuracy.slow_sight.choose_frames, each cell's slide cover
from one product's x/y coordinates and CRS (review R1), and the frozen product list radar/slow/listing.json (review R5).
Once the registration exists, part A never runs again.
Part B, only once experiments/registered/slow-sight-v1.json exists: cube v2 tiles at each site in its chosen frame,
for every product whose secondary date lies in the registration's range. Held-out sites are read only by the question
that names them.

Writes radar/slow/static.csv, radar/slow/frames.json, radar/slow/F<frame>.csv.gz + .npz, radar/slow/progress.json.
Same NASA product and licence as opera_disp_s1 (CC BY 4.0).
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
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
# One entry per registered question on slow movers: which half it reads and where. "geometry_ok": may part A (geometry and
# product list, no movement values) run before the question locks? For the held-out half only after Fable's review says so.
JOBS = {"slow-sight-v1": {"half": "train", "root": OUT, "geometry_ok": True},
        "slow-speedup-v1": {"half": "heldout", "root": Path("radar") / "slow_heldout",
                            "geometry_ok": True}}   # cleared by the review of 23 Dec 2026}


def listing(sites: pd.DataFrame, search=cmr.search) -> dict[int, list[dict]]:
    """frame -> latest-version products (metadata only), for frames holding at least one site."""
    listed: dict[int, dict] = {}
    for la, lo in sorted({(int(a // 1), int(b // 1)) for a, b in zip(sites.lat, sites.lon)}):
        for g in cmr.latest_versions(search(SHORT_NAME, (lo, la, lo + 1, la + 1))):
            listed.setdefault(g["frame"], {})[(g["ref"], g["sec"])] = g
    return {f: sorted(d.values(), key=lambda g: (g["ref"], g["sec"])) for f, d in listed.items()}


def part_a(out_dir: Path, sites: pd.DataFrame, frames: dict, search, static_reader, workers: int,
           header_reader=None, root: Path = OUT) -> dict:
    header_reader = header_reader or read_header
    path = out_dir / root / "static.csv"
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
    cov_fail = add_coverage(out_dir, choice, frames, header_reader)
    listing = {str(f): [{k: g[k] for k in ("name", "url", "frame", "ref", "sec", "version", "gen")}
                        for g in frames[int(f)] if slow_sight.FIRST <= g["sec"][:8] <= slow_sight.LAST]
               for f in choice["product_reads_by_frame"]}
    (out_dir / root / "frames.json").write_text(json.dumps(choice, indent=1, sort_keys=True) + "\n")
    (out_dir / root / "listing.json").write_text(json.dumps(listing, indent=1, sort_keys=True) + "\n")
    cov = [c["coverage"] for c in choice["by_site"].values() if c.get("coverage") is not None]
    return {"static_sites_read": len(rows), "static_failed_frames": len(failures), "static_failures_sample": failures[:3],
            "sites_with_a_frame": len(choice["by_site"]), "chosen_frames": len(choice["product_reads_by_frame"]),
            "product_reads_planned": sum(len(v) for v in listing.values()), "coverage_failed_frames": cov_fail,
            "sites_coverage_at_least_half": sum(1 for c in cov if c >= slow_sight.MIN_COVERAGE)}


def read_header(g: dict, tries: int = 4, wait_s: float = 20.0) -> dict:
    """Grid only: pixel-centre x and y and the CRS of one product. No displacement layer is opened.
    NASA answered 502 for 24 of 43 frames on 22 Dec 2026 while 19 worked; transient errors are retried with a wait,
    and a frame that still fails is reported, never given a made-up cover."""
    import h5py

    from watchtower.radar.remote import open_remote
    last = None
    for k in range(tries):
        try:
            f = open_remote(g["url"], 256 * 1024)
            try:
                with h5py.File(f, "r") as h:
                    wkt = h["spatial_ref"].attrs["crs_wkt"]
                    return {"x": h["x"][:], "y": h["y"][:], "wkt": wkt.decode() if isinstance(wkt, bytes) else wkt}
            finally:
                f.close()
        except Exception as e:
            last = e
            time.sleep(wait_s * (k + 1))
    raise last


GRIDS = OUT / "grids"     # a frame's pixel grid never changes: read once, kept (speed-up, 22 Dec 2026)


def frame_grids(out_dir: Path, wanted: list[int], frames: dict, header_reader, workers: int = 12) -> tuple[dict, list[str]]:
    """Grid (x, y, CRS) per frame: from the saved copy if there is one, else read, all missing frames at once."""
    from concurrent.futures import ThreadPoolExecutor

    d = out_dir / GRIDS
    hdr, todo, failed = {}, [], []
    for f in wanted:
        p = d / f"F{f}.npz"
        if p.exists():
            with np.load(p) as z:
                hdr[f] = {"x": z["x"], "y": z["y"], "wkt": str(z["wkt"])}
        else:
            todo.append(f)

    def one(f):
        g = next(g for g in frames[f] if slow_sight.FIRST <= g["sec"][:8] <= slow_sight.LAST)
        return f, header_reader(g)

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(todo) or 1))) as ex:
        futs = [ex.submit(one, f) for f in todo]
        for fut, f in zip(futs, todo):
            try:
                _, h = fut.result()
                hdr[f] = h
                d.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(d / f"F{f}.npz", x=h["x"], y=h["y"], wkt=np.array(h["wkt"]))
            except Exception as e:
                failed.append(f"F{f}: {type(e).__name__}: {e}"[:200])
    return hdr, failed


def add_coverage(out_dir: Path, choice: dict, frames: dict, header_reader=read_header) -> list[str]:
    """Review R1: per site, the block holding its centroid in the chosen frame, each cell's slide cover, and the site cell."""
    import gzip

    from watchtower.radar.disp import rowcol
    from watchtower.radar.tiles import BLOCK, CELL
    gj = json.loads(gzip.decompress((out_dir / "context" / "usgs_slow_landslides.geojson.gz").read_bytes()))
    rings = {ft["properties"]["name"]: ft["geometry"]["coordinates"] for ft in gj["features"]}
    hdr, failed = frame_grids(out_dir, sorted({c["frame"] for c in choice["by_site"].values()}), frames, header_reader)
    for name, c in choice["by_site"].items():
        h = hdr.get(c["frame"])
        rc = rowcol(h["x"], h["y"], h["wkt"], c["lon"], c["lat"]) if h else None
        if rc is None:
            c.update(coverage=None, site_cell=None, block_row=None, block_col=None,
                     coverage_note="no grid header" if not h else "outside grid")
            continue
        r0, c0 = (rc[0] // BLOCK) * BLOCK, (rc[1] // BLOCK) * BLOCK
        cov = slow_sight.cell_coverage(rings[name], h["wkt"], h["x"], h["y"], r0, c0)
        ci, cj = (rc[0] - r0) // CELL, (rc[1] - c0) // CELL
        i, j, v = slow_sight.best_cell(cov, ci, cj)
        c.update(coverage=v, site_cell=[i, j], centroid_cell=[ci, cj],
                 centroid_cell_coverage=round(float(cov[ci, cj]), 4) if np.isfinite(cov[ci, cj]) else None,
                 block_row=int(r0), block_col=int(c0))
    choice["coverage_rule"] = "share of 30 m pixel centres inside the outline; site cell = highest share, tie nearest centroid cell"
    return failed


def part_b(out_dir: Path, reader, workers: int, budget_s: float, only_frames: list[int] | None = None,
           root: Path = OUT) -> dict:
    """Review R5: read exactly the frozen list in radar/slow/listing.json, nothing else. Failed reads count as left.
    only_frames: one shard of the parallel read (workflow slow-read.yml). budget_s 0 reads nothing and just counts
    what is left over every frame (the merge step uses that to write an honest progress.json)."""
    choice = json.loads((out_dir / root / "frames.json").read_text())
    listing = json.loads((out_dir / root / "listing.json").read_text())
    want: dict[int, list] = {}
    for name, c in choice["by_site"].items():
        if only_frames is None or int(c["frame"]) in only_frames:
            want.setdefault(int(c["frame"]), []).append((name, c["lon"], c["lat"]))
    base, tasks, store = out_dir / root, [], {}
    for f, pts in want.items():
        meta, arrs = store[f] = _load(base, f)
        have = set(zip(meta.reference, meta.secondary, meta.sta))
        for g in listing[str(f)]:
            todo = [p for p in pts if (g["ref"], g["sec"], p[0]) not in have]
            if todo:
                tasks.append((g, todo))
    tasks.sort(key=lambda t: (t[0]["frame"], t[0]["sec"]))
    new, failures, done, nbytes = run_pool(tasks, reader, workers, budget_s) if budget_s > 0 else ({}, [], 0, 0)
    merge(base, store, new)
    left = len(tasks) - done
    if only_frames is not None:      # a shard: the merge step writes progress.json over all frames
        return {"frames": sorted(want), "product_reads_this_run": done, "product_reads_left": left, "failed": len(failures),
                "megabytes_fetched": round(nbytes / 1e6, 1), "failures_sample": failures[:3]}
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
    rep = {"source_id": "opera_disp_slow", "jobs": {}}
    for qid, job in JOBS.items():
        root = job["root"]
        if (reg_dir / f"{qid}.json").exists():       # review R5: once locked, frames.json and listing.json are frozen
            # movement reads run in parallel in the "Slow movers read" workflow; here we only count what is left
            r = {**part_b(out_dir, reader, workers, 0, root=root), "movement_reads": "by workflow slow-read.yml"}
        elif job["geometry_ok"]:
            sites = slow.sites(out_dir, job["half"])
            frames = listing(sites, search)
            r = {"sites": len(sites), "frames_listed": len(frames),
                 **part_a(out_dir, sites, frames, search, static_reader, workers, root=root),
                 "movement_reads": f"not started: {qid} is not locked"}
        else:
            r = {"skipped": "not locked, and geometry not cleared by review: nothing read"}
        rep["jobs"][qid] = r
    rep["minutes"] = round((time.time() - t0) / 60, 1)
    return rep


def shards(out_dir: Path, n: int = 20, root: Path = OUT) -> list[list[int]]:
    """Split the chosen frames into n groups of about equal product count (largest first, greedy)."""
    listing = json.loads((out_dir / root / "listing.json").read_text())
    groups = [[0, []] for _ in range(min(n, len(listing)))]
    for f, gs in sorted(listing.items(), key=lambda kv: -len(kv[1])):
        g = min(groups, key=lambda x: x[0])
        g[0] += len(gs)
        g[1].append(int(f))
    return [sorted(g[1]) for g in groups if g[1]]


def open_jobs(out_dir: Path, reg_dir: Path = REG_DIR) -> list[dict]:
    """Shards still to read, for every locked question whose result does not exist yet."""
    out = []
    for qid, job in JOBS.items():
        if ((reg_dir / f"{qid}.json").exists() and (out_dir / job["root"] / "listing.json").exists()
                and not (out_dir / "results" / f"{qid}.json").exists()):
            out += [{"root": str(job["root"]), "frames": f} for f in shards(out_dir, 20, job["root"])]
    return out
