"""One small file per watched place for the 3D view: how each 480 m cell of its 7.7 km block moved, quarter by quarter.

results/places.json lists every place on the globe. results/places/<id>.json holds the movement, only for places already opened:
the training half of slow-v1 and the training side of heldout-v1. Held-out event sites are listed as locked, with no movement.
Movement is the cell minus its block's background, along the satellite's line of sight, in mm (positive = towards it), as in
slow_sight.site_series. A cell is drawn on its longest unbroken piece only, with zero at that piece's first five dates; a piece that
starts more than 180 days after the block's usual start is left empty, because its zero would not compare.
A picture of published values. It adds no result.

Held-out ground is never drawn (handoff D60; audit of 24 Dec 2026): a block around an open place can also cover slides of the
held-out half of slow-v1, or held-out event sites. Every cell within HIDE_M of one of those is left empty. The place's own
watched cell is kept: it belongs to the open site.
"""

from __future__ import annotations

import gzip
import json
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight as S
from watchtower.radar.tiles import CELL, GRID

INDEX, OUT = Path("results") / "places.json", Path("results") / "places"
LATE_START_DAYS = 180
MIN_DATES = 12
HIDE_M = 500
WORD = {"observable": "see", "thin": "thin", "blind": "blind"}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def movement(ss: dict) -> tuple[list[str], list[list]] | None:
    """Quarter labels and, per quarter, the 256 cell values (row by row, north-west first) as whole mm or None."""
    q = ss["dates"].astype("datetime64[M]").astype(int) // 3
    first, val = {}, {}
    for c, (v, seg) in ss["cells"].items():
        ok = np.isfinite(v)
        if ok.sum() < MIN_DATES:
            continue
        ids, n = np.unique(seg[ok], return_counts=True)
        k = np.nonzero(ok & (seg == ids[n.argmax()]))[0]
        if len(k) < MIN_DATES:
            continue
        first[c] = ss["dates"][k[0]].astype(int)
        val[c] = (q[k], v[k] - v[k[:5]].mean())
    if not val:
        return None
    usual = np.median(list(first.values()))
    val = {c: x for c, x in val.items() if first[c] - usual <= LATE_START_DAYS}
    qs = np.unique(np.concatenate([x[0] for x in val.values()]))
    grid = np.full((len(qs), GRID, GRID), np.nan)
    for (i, j), (qq, v) in val.items():
        for u in np.unique(qq):
            grid[np.searchsorted(qs, u), i, j] = np.median(v[qq == u])
    names = [str(np.datetime64(int(u) * 3, "M")) for u in qs]
    return names, [[None if not np.isfinite(x) else int(round(x)) for x in g.ravel()] for g in grid]


def corners(lon: float, lat: float, ss: dict) -> list[list[float]]:
    """Longitude and latitude of the block's outer corners: north-west, north-east, south-east, south-west. The block is square in
    the product's UTM grid, taken here as the site's own UTM zone."""
    from pyproj import Transformer
    zone = int((lon + 180) // 6) + 1
    epsg = (32600 if lat >= 0 else 32700) + zone
    x0, y0 = Transformer.from_crs(4326, epsg, always_xy=True).transform(lon, lat)
    west = x0 - (ss["col"] - ss["block_col"] + 0.5) * 30
    north = y0 + (ss["row"] - ss["block_row"] + 0.5) * 30
    side = GRID * CELL * 30
    back = Transformer.from_crs(epsg, 4326, always_xy=True)
    return [[round(c, 5) for c in back.transform(west + a * side, north - b * side)] for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]


def hidden_cells(lon: float, lat: float, ss: dict, boxes: list[tuple], points: list[tuple]) -> set[tuple[int, int]]:
    """Cells within HIDE_M of a held-out slide's outline box or of a held-out event site."""
    near = [b for b in boxes if b[0] - 0.12 <= lon <= b[2] + 0.12 and b[1] - 0.12 <= lat <= b[3] + 0.12]
    near += [(x, y, x, y) for x, y in points if abs(x - lon) <= 0.12 and abs(y - lat) <= 0.12]
    out = set()
    for c in ss["cells"]:
        if near and c != tuple(ss["site_cell"]):
            lo, la = S.cell_lonlat(lon, lat, ss, c[0], c[1], ss["pixel_m"])
            if min(S.bbox_distance_m(lo, la, b) for b in near) < HIDE_M:
                out.add(c)
    return out


def _read(paths: list[Path]):
    """Rows and grids of the files that exist; own = the row comes from the first (historic) file."""
    metas, grids = [], []
    for k, p in enumerate(paths):
        if p.exists():
            m = pd.read_csv(p, dtype={c: str for c in ("sta", "reference", "secondary", "generated", "version")})
            with np.load(p.with_name(p.name.replace(".csv.gz", ".npz"))) as z:
                grids.append(z["displacement"])
            metas.append(m.assign(own=k == 0))
    meta = pd.concat(metas, ignore_index=True)
    return meta, np.concatenate(grids), meta.own.to_numpy()


def write(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, separators=(",", ":"), sort_keys=True, ensure_ascii=False) + "\n")


def run(data_dir: Path) -> dict:
    from watchtower.suites.split import held_out
    from watchtower.suites.tiles import TILES
    th = json.loads((S.REG_DIR / f"{S.ID}.json").read_text())["spec"]["thresholds"]
    index, jobs = [], {}
    choice = json.loads((data_dir / th["frame_choice_file"]).read_text())["by_site"]
    gj = json.loads(gzip.decompress((data_dir / "context" / "usgs_slow_landslides.geojson.gz").read_bytes()))
    rings = {f["properties"]["name"]: f["geometry"]["coordinates"] for f in gj["features"] if f["geometry"]}
    from watchtower.suites import slow as slow_split
    inv = pd.read_csv(data_dir / S.CONTEXT).set_index("name")
    shut = inv[[slow_split.held_out(n) for n in inv.index] & inv.min_lon.notna().to_numpy()]
    boxes = [(r.min_lon, r.min_lat, r.max_lon, r.max_lat) for r in shut.itertuples()]
    points, hidden = [], 0
    for r in pd.read_csv(data_dir / "results" / f"{S.ID}.sites.csv").itertuples():
        i = inv.loc[r.site]
        p = {"id": slug(r.site), "kind": "slow landslide", "title": f"Slow landslide {r.site}", "lat": round(i.lat, 4), "lon": round(i.lon, 4),
             "class": "see" if r.usable else "thin" if r.usable_dates > 0 else "blind", "locked": False, "area_m2": int(i.area_m2)}
        index.append(p)
        c = choice.get(r.site)
        if c and c.get("site_cell") is not None and r.usable_dates > 0:
            jobs.setdefault(("slow", int(c["frame"])), []).append((r.site, p, c["lon"], c["lat"], tuple(c["site_cell"]), rings.get(r.site)))
    for _, r in pd.read_csv(data_dir / "results" / "observability" / "events.csv").iterrows():
        locked = r["split"] != "training" or held_out(r.lat, r.lon, str(r.date))      # both must say it is open
        kind = "volcano" if r.hazard == "volcano" else "landslide"
        p = {"id": slug(r.site), "kind": kind, "title": str(r.type) if kind == "volcano" else str(r.type).capitalize(), "date": str(r.date)[:10],
             "lat": round(r.lat, 4), "lon": round(r.lon, 4), "class": WORD[r["class"]], "locked": bool(locked)}
        index.append(p)
        if locked:
            points.append((float(r.lon), float(r.lat)))
        if not locked and pd.notna(r.best_frame):
            jobs.setdefault(("event", int(r.best_frame)), []).append((r.site, p, r.lon, r.lat, None, None))
    made = 0
    for (src, f), todo in sorted(jobs.items()):
        roots = (Path("radar") / "slow", Path("radar") / "live") if src == "slow" else (TILES,)
        paths = [data_dir / d / f"F{f}.csv.gz" for d in roots]
        if not paths[0].exists():
            continue
        meta, grids, own = _read(paths)
        for site, p, lon, lat, cell, ring in todo:
            m = meta[(meta.sta == site) & own]
            if m.empty:
                continue
            # live radar is read once per block, under one slide's name: take the block's rows, keep this site's own pixel
            b = m.iloc[0]
            more = meta[~own & (meta.block_row == b.block_row) & (meta.block_col == b.block_col)]
            m = pd.concat([m, more.assign(row=b.row, col=b.col, sta=site)])
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ss = S.site_series(m, grids, th, cell)
            hide = hidden_cells(lon, lat, ss, boxes, points)
            hidden += len(hide)
            ss["cells"] = {c: v for c, v in ss["cells"].items() if c not in hide}
            mv = movement(ss)
            if mv is None:
                continue
            write(data_dir / OUT / f"{p['id']}.json", {**p, "frame": f, "corners": corners(lon, lat, ss), "site_cell": list(ss["site_cell"]),
                                                       "quarters": mv[0], "mm": mv[1], "radar_to": str(ss["dates"][-1]),
                                                       "outline": [[[round(x, 5), round(y, 5)] for x, y in q] for q in ring] if ring else None})
            i, j = ss["site_cell"]
            here = [q[i * GRID + j] for q in mv[1] if q[i * GRID + j] is not None]
            p.update(movement=True, moved_mm=here[-1] if here else None)
            made += 1
    write(data_dir / INDEX, index)
    return {"places": len(index), "with_movement": made, "locked": sum(p["locked"] for p in index),
            "cells_hidden_as_held_out": hidden}
