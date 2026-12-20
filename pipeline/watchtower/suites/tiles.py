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

from watchtower.radar.disp import rebase, rebase_segments
from watchtower.radar.tiles import CELL, site_and_background
from watchtower.suites.factory import MIN_EPOCHS, QUIET_GAP_DAYS, Series, split, synthetic

TILES = Path("radar") / "tiles"
MIN_BACKGROUND_CELLS = 20   # PROPOSED: a date needs this many background cells to count


def tile_rows(data_dir: Path, inner: int = 0, layer: str = "displacement"):
    """Yield (frame, sta, rows) for every site in every tile file, with every product kept.

    rows: one per product, sorted by (reference, secondary), with the site cell's good-pixel count,
    site and background values (mm), background cell count, the date's value `v` (site minus
    background, NaN when the background has too few cells) and `chained` (after ministack
    chaining; NaN after a missing join), plus `seg_value` and `segment` (rebase_segments: a missing
    join starts a new segment instead of ending the series). The single source for tile series and
    observability.
    """
    for c in sorted((data_dir / TILES).glob("F*.csv.gz")):
        frame = int(c.name[1:].split(".")[0])
        meta = pd.read_csv(c, dtype={k: str for k in ("sta", "reference", "secondary", "generated", "version")})
        with np.load(c.with_name(c.name.replace(".csv.gz", ".npz"))) as z:
            grids, good = z[layer], z["good"]
        n = len(meta)
        site, bg, nbg, sgood = np.full(n, np.nan), np.full(n, np.nan), np.zeros(n, int), np.zeros(n, int)
        for i, (r, cc, br, bc) in enumerate(zip(meta.row, meta.col, meta.block_row, meta.block_col)):
            site[i], bg[i], nbg[i] = site_and_background(grids[i], r, cc, br, bc, inner=inner)
            sgood[i] = int(good[i][(r - br) // CELL, (cc - bc) // CELL])
        meta = meta.assign(site_good=sgood, site_mm=site, bg_mm=bg, bg_n=nbg,
                           v=np.where(nbg >= MIN_BACKGROUND_CELLS, site - bg, np.nan))
        for sta, g in meta.groupby("sta", sort=True):
            g = g.sort_values(["reference", "secondary"])
            refs, vals, secs = g.reference.to_list(), g.v.to_list(), g.secondary.to_list()
            sv, sid = rebase_segments(refs, vals, secs)
            yield frame, sta, g.assign(chained=rebase(refs, vals, secs), seg_value=sv, segment=sid)


def tile_series(data_dir: Path, inner: int = 0, layer: str = "displacement", chain: str = "continuous") -> list[Series]:
    """chain="continuous" (the recipe of the tests already run): stop at the first broken join.
    chain="segments": keep later data with Series.segment set; a detector using it must fit one offset per segment."""
    sites = json.loads((data_dir / "radar" / "opera_disp_sites" / "progress.json").read_text())["sites"]
    pilot = json.loads((data_dir / "radar" / "opera_disp_s1" / "progress.json").read_text())["frames"]
    gps = {f"gps-{s}": (la, lo) for fp in pilot.values() for s, lo, la in fp["stations"]}
    out = []
    for frame, sta, g in tile_rows(data_dir, inner, layer):
        ch = (g.chained if chain == "continuous" else g.seg_value).to_numpy(float)
        sg = g.segment.to_numpy(int) if chain == "segments" else None
        ok = np.isfinite(ch)
        if ok.sum() < MIN_EPOCHS:
            continue
        d = pd.to_datetime(g.secondary[ok], format="%Y%m%dT%H%M%SZ").values.astype("datetime64[D]")
        if sta in gps:
            la, lo = gps[sta]
            out.append(Series(f"{sta}@{frame}", "quiet", "none", la, lo, frame, d, ch[ok], quiet_until=d[-1],
                              segment=None if sg is None else sg[ok]))
        elif sta in sites:
            info = sites[sta]
            ev = np.datetime64(info["date"])
            out.append(Series(sta, "event", info["hazard"], info["lat"], info["lon"], frame, d, ch[ok], event_date=ev,
                              quiet_until=ev - np.timedelta64(QUIET_GAP_DAYS, "D"), meta={"type": info["type"]},
                              segment=None if sg is None else sg[ok]))
    return out


def suites(data_dir: Path, inner: int = 0, layer: str = "displacement") -> tuple[list[Series], list[Series]]:
    train, held = split(tile_series(data_dir, inner, layer))
    return train + synthetic(train), held + synthetic(held)
