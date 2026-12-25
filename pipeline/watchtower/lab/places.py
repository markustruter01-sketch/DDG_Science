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
PIXEL_M = 30
WORD = {"observable": "see", "thin": "thin", "blind": "blind"}


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def steady(dates: np.ndarray, cells: dict) -> tuple[np.ndarray, dict]:
    """Quarter numbers and, per cell with one long enough unbroken record, its {quarter: median mm since its start}."""
    q = dates.astype("datetime64[M]").astype(int) // 3
    first, val = {}, {}
    for c, (v, seg) in cells.items():
        ok = np.isfinite(v)
        if ok.sum() < MIN_DATES:
            continue
        ids, n = np.unique(seg[ok], return_counts=True)
        k = np.nonzero(ok & (seg == ids[n.argmax()]))[0]
        if len(k) < MIN_DATES:
            continue
        first[c] = dates[k[0]].astype(int)
        val[c] = (q[k], v[k] - v[k[:5]].mean())
    usual = np.median(list(first.values())) if first else 0
    val = {c: {int(u): float(np.median(v[qq == u])) for u in np.unique(qq)} for c, (qq, v) in val.items() if first[c] - usual <= LATE_START_DAYS}
    return np.array(sorted({u for x in val.values() for u in x}), int), val


def quarter_name(u: int) -> str:
    return str(np.datetime64(int(u) * 3, "M"))


def movement(ss: dict) -> tuple[list[str], list[list]] | None:
    """Quarter labels and, per quarter, the 256 cell values (row by row, north-west first) as whole mm or None."""
    qs, val = steady(ss["dates"], ss["cells"])
    if not val:
        return None
    return ([quarter_name(u) for u in qs],
            [[None if (x := val.get((i, j), {}).get(int(u))) is None else int(round(x)) for i in range(GRID) for j in range(GRID)] for u in qs])


def ground(lon: float, lat: float, row) -> tuple[list[list[float]], np.ndarray]:
    """The block on the map, from the product's own grid coordinates: outer corners (north-west, north-east, south-east,
    south-west) and the lon, lat of all GRID x GRID cell centres. The files do not name their UTM zone, so it is the zone, of the
    site's and its two neighbours, that puts the site on the pixel the reader chose. (Until 24 Dec 2026 the site's own zone was
    assumed, which put blocks near a zone edge up to about 380 m off.)"""
    from pyproj import Transformer
    px, py = row.x0 + (row.col - row.block_col) * PIXEL_M, row.y0 - (row.row - row.block_row) * PIXEL_M
    own = int((lon + 180) // 6) + 1
    best = None
    for z in (own, own - 1, own + 1):
        epsg = (32600 if lat >= 0 else 32700) + (z - 1) % 60 + 1
        x, y = Transformer.from_crs(4326, epsg, always_xy=True).transform(lon, lat)
        d = float(np.hypot(x - px, y - py))
        if best is None or d < best[0]:
            best = (d, epsg)
    if best[0] > 2 * PIXEL_M:
        raise RuntimeError(f"no UTM zone puts {lon}, {lat} on its pixel (closest {best[0]:.0f} m)")
    back = Transformer.from_crs(best[1], 4326, always_xy=True)
    west, north, side = row.x0 - PIXEL_M / 2, row.y0 + PIXEL_M / 2, GRID * CELL * PIXEL_M
    out = [[round(c, 5) for c in back.transform(west + a * side, north - b * side)] for a, b in ((0, 0), (1, 0), (1, 1), (0, 1))]
    i, j = (np.indices((GRID, GRID)) + 0.5) * CELL * PIXEL_M
    return out, np.stack(back.transform(west + j, north - i), axis=-1)


def hidden_cells(at: np.ndarray, site_cell: tuple[int, int], boxes: list[tuple], points: list[tuple]) -> set[tuple[int, int]]:
    """Cells whose centre is within HIDE_M of a held-out slide's outline box or of a held-out event site, except the site's own."""
    (x0, y0), (x1, y1) = at.reshape(-1, 2).min(0) - 0.02, at.reshape(-1, 2).max(0) + 0.02
    near = [b for b in boxes + [(x, y, x, y) for x, y in points] if b[0] <= x1 and b[2] >= x0 and b[1] <= y1 and b[3] >= y0]
    return {(i, j) for i in range(GRID) for j in range(GRID)
            if (i, j) != tuple(site_cell) and near and min(S.bbox_distance_m(*at[i, j], b) for b in near) < HIDE_M}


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


def check_sealed(data_dir: Path, boxes: list[tuple], points: list[tuple]) -> None:
    """Read back every published file and stop the run if one shows held-out ground (audit 24 Dec 2026). Works from the file's own
    corners, not from the masking code, with 10% slack for the corner interpolation."""
    shut = np.array(boxes + [(x, y, x, y) for x, y in points], float).reshape(-1, 4)
    ij = (np.indices((GRID, GRID)) + 0.5) / GRID
    for f in sorted((data_dir / OUT).glob("*.json")):
        p = json.loads(f.read_text())
        nw, ne, _, sw = np.array(p["corners"])
        at = nw + ij[1][..., None] * (ne - nw) + ij[0][..., None] * (sw - nw)
        has = np.array([[v is not None for v in q] for q in p["mm"]]).any(0).reshape(GRID, GRID)
        has[tuple(p["site_cell"])] = False
        lo, la = at[has].T if has.any() else (np.array([]), np.array([]))
        for x0, y0, x1, y1 in shut[(shut[:, 0] < nw[0] + 0.12) & (shut[:, 2] > nw[0] - 0.02) & (shut[:, 1] < nw[1] + 0.02) & (shut[:, 3] > nw[1] - 0.12)]:
            dx = np.maximum(np.maximum(x0 - lo, lo - x1), 0) * S.M_PER_DEG * np.cos(np.radians(la))
            dy = np.maximum(np.maximum(y0 - la, la - y1), 0) * S.M_PER_DEG
            if (np.hypot(dx, dy) < 0.9 * HIDE_M).any():
                raise RuntimeError(f"{f.name} shows held-out ground; not published")


def event_is_locked(r) -> bool:
    """A row of results/observability/events.csv. Both records of the split must say it is open."""
    from watchtower.suites.split import held_out
    return bool(r["split"] != "training" or held_out(r["lat"], r["lon"], str(r["date"])))


def closed_ground(data_dir: Path) -> tuple[list[tuple], list[tuple]]:
    """Everything held out: slide outline boxes (lon, lat) and event sites (lon, lat)."""
    from watchtower.suites.slow import held_out
    inv = pd.read_csv(data_dir / S.CONTEXT)
    boxes = [(r.min_lon, r.min_lat, r.max_lon, r.max_lat) for r in inv.itertuples() if held_out(r.name) and pd.notna(r.min_lon)]
    ev = pd.read_csv(data_dir / "results" / "observability" / "events.csv")
    return boxes, [(float(r["lon"]), float(r["lat"])) for _, r in ev.iterrows() if event_is_locked(r)]


def write(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, separators=(",", ":"), sort_keys=True, ensure_ascii=False) + "\n")


def run(data_dir: Path) -> dict:
    from watchtower.suites.tiles import TILES
    th = json.loads((S.REG_DIR / f"{S.ID}.json").read_text())["spec"]["thresholds"]
    index, jobs = [], {}
    choice = json.loads((data_dir / th["frame_choice_file"]).read_text())["by_site"]
    gj = json.loads(gzip.decompress((data_dir / "context" / "usgs_slow_landslides.geojson.gz").read_bytes()))
    rings = {f["properties"]["name"]: f["geometry"]["coordinates"] for f in gj["features"] if f["geometry"]}
    inv = pd.read_csv(data_dir / S.CONTEXT).set_index("name")
    (boxes, points), hidden = closed_ground(data_dir), 0
    for r in pd.read_csv(data_dir / "results" / f"{S.ID}.sites.csv").itertuples():
        i = inv.loc[r.site]
        p = {"id": slug(r.site), "kind": "slow landslide", "title": f"Slow landslide {r.site}", "lat": round(i.lat, 4), "lon": round(i.lon, 4),
             "class": "see" if r.usable else "thin" if r.usable_dates > 0 else "blind", "locked": False, "area_m2": int(i.area_m2)}
        index.append(p)
        c = choice.get(r.site)
        if c and c.get("site_cell") is not None and r.usable_dates > 0:
            jobs.setdefault(("slow", int(c["frame"])), []).append((r.site, p, c["lon"], c["lat"], tuple(c["site_cell"]), rings.get(r.site)))
    for _, r in pd.read_csv(data_dir / "results" / "observability" / "events.csv").iterrows():
        locked = event_is_locked(r)
        kind = "volcano" if r.hazard == "volcano" else "landslide"
        p = {"id": slug(r.site), "kind": kind, "title": str(r.type) if kind == "volcano" else str(r.type).capitalize(), "date": str(r.date)[:10],
             "lat": round(r.lat, 4), "lon": round(r.lon, 4), "class": WORD[r["class"]], "locked": bool(locked)}
        index.append(p)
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
            outer, at = ground(lon, lat, b)
            hide = hidden_cells(at, ss["site_cell"], boxes, points)
            hidden += len(hide)
            ss["cells"] = {c: v for c, v in ss["cells"].items() if c not in hide}
            mv = movement(ss)
            if mv is None:
                continue
            write(data_dir / OUT / f"{p['id']}.json", {**p, "frame": f, "corners": outer, "site_cell": list(ss["site_cell"]),
                                                       "quarters": mv[0], "mm": mv[1], "radar_to": str(ss["dates"][-1]),
                                                       "outline": [[[round(x, 5), round(y, 5)] for x, y in q] for q in ring] if ring else None})
            i, j = ss["site_cell"]
            here = [q[i * GRID + j] for q in mv[1] if q[i * GRID + j] is not None]
            p.update(movement=True, moved_mm=here[-1] if here else None)
            made += 1
    check_sealed(data_dir, boxes, points)
    write(data_dir / INDEX, index)
    return {"places": len(index), "with_movement": made, "locked": sum(p["locked"] for p in index),
            "cells_hidden_as_held_out": hidden}
