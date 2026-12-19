"""Suites from cube v2 tiles: each site against the background of its own 7.7 km block.

Series = (median of the cells within `inner` cells of the site) minus (median of cells more than
two cells away), per radar date, chained across ministacks. The background comes from up to ~230
cells instead of four ring points. Event, quiet and synthetic kinds and the held-out split are the
same as watchtower.suites.factory; only the recipe for the series differs.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.radar.disp import rebase
from watchtower.radar.tiles import site_and_background
from watchtower.suites.factory import MIN_EPOCHS, QUIET_GAP_DAYS, Series, split, synthetic

TILES = Path("radar") / "tiles"
MIN_BACKGROUND_CELLS = 20   # PROPOSED: a date needs this many background cells to count


def tile_series(data_dir: Path, inner: int = 0, layer: str = "displacement") -> list[Series]:
    sites = json.loads((data_dir / "radar" / "opera_disp_sites" / "progress.json").read_text())["sites"]
    pilot = json.loads((data_dir / "radar" / "opera_disp_s1" / "progress.json").read_text())["frames"]
    gps = {f"gps-{s}": (la, lo) for fp in pilot.values() for s, lo, la in fp["stations"]}
    out = []
    for c in sorted((data_dir / TILES).glob("F*.csv.gz")):
        frame = int(c.name[1:].split(".")[0])
        meta = pd.read_csv(c, dtype={k: str for k in ("sta", "reference", "secondary")})
        with np.load(c.with_name(c.name.replace(".csv.gz", ".npz"))) as z:
            grids = z[layer]
        vals = np.full(len(meta), np.nan)
        for i, (r, cc, br, bc) in enumerate(zip(meta.row, meta.col, meta.block_row, meta.block_col)):
            s, b, n = site_and_background(grids[i], r, cc, br, bc, inner=inner)
            if n >= MIN_BACKGROUND_CELLS:
                vals[i] = s - b
        meta = meta.assign(v=vals)
        for sta, g in meta.groupby("sta", sort=True):
            g = g.sort_values(["reference", "secondary"])
            ch = np.array(rebase(g.reference.to_list(), g.v.to_list(), g.secondary.to_list()))
            ok = np.isfinite(ch)
            if ok.sum() < MIN_EPOCHS:
                continue
            d = pd.to_datetime(g.secondary[ok], format="%Y%m%dT%H%M%SZ").values.astype("datetime64[D]")
            if sta in gps:
                la, lo = gps[sta]
                out.append(Series(f"{sta}@{frame}", "quiet", "none", la, lo, frame, d, ch[ok], quiet_until=d[-1]))
            elif sta in sites:
                info = sites[sta]
                ev = np.datetime64(info["date"])
                out.append(Series(sta, "event", info["hazard"], info["lat"], info["lon"], frame, d, ch[ok], event_date=ev,
                                  quiet_until=ev - np.timedelta64(QUIET_GAP_DAYS, "D"), meta={"type": info["type"]}))
    return out


def suites(data_dir: Path, inner: int = 0, layer: str = "displacement") -> tuple[list[Series], list[Series]]:
    train, held = split(tile_series(data_dir, inner, layer))
    return train + synthetic(train), held + synthetic(held)
