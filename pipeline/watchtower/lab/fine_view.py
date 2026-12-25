"""The 30 m squares inside each open slide's outline, for the 3D page (build plan 2, WP1).

One file per slide, results/places-fine/<id>.json: movement since the start, per quarter, of every 30 m pixel inside the outline,
minus the 60-500 m ring of ordinary ground. A slide of more than MAX_CELLS pixels is drawn in larger squares (size_m says so).
The reader never stores a pixel that lies inside a held-out slide, so none can appear here. Made once: the 30 m read is frozen.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.lab import fine_sight as M
from watchtower.lab.places import quarter_name, slug, steady, write
from watchtower.loaders import opera_disp_fine as F
from watchtower.radar.disp import rebase_segments

OUT = Path("results") / "places-fine"
MAX_CELLS = 900


def slide(z, name: str, lay: dict, block: tuple[int, int], dates, refs, secs) -> dict | None:
    """lay: a layout from opera_disp_fine.layouts. block: the 7.7 km square of the 3D page, cells are counted from its corner."""
    px = z[name + "_p"].astype(float)
    px[px == F.NODATA] = np.nan
    ring = M.table(z, name)[:, 0, F.FEATURES.index("disp_ring")]
    rel = (px - ring[:, None]) / 10.0
    ii, jj = np.asarray(lay["pixels"][0]) + lay["window"][0] - block[0], np.asarray(lay["pixels"][1]) + lay["window"][2] - block[1]
    k = 1
    while len(set(zip(ii // k, jj // k))) > MAX_CELLS:
        k += 1
    where: dict = {}
    for n, c in enumerate(zip((ii // k).tolist(), (jj // k).tolist())):
        where.setdefault(c, []).append(n)
    cells = {}
    for c, n in where.items():
        v = rel[:, n]
        ok = np.isfinite(v).sum(1) * 2 >= len(n)
        s = np.full(len(v), np.nan)
        s[ok] = np.nanmedian(v[ok], axis=1)
        sv, sid = rebase_segments(refs, s.tolist(), secs)
        cells[c] = (np.array(sv, float), np.array(sid, int))
    qs, val = steady(dates, cells)
    if not val:
        return None
    keys = sorted(val)
    return {"id": slug(name), "size_px": k, "size_m": 30 * k, "rows": [c[0] for c in keys], "cols": [c[1] for c in keys],
            "quarters": [quarter_name(u) for u in qs],
            "mm": [[None if (x := val[c].get(int(u))) is None else int(round(x)) for c in keys] for u in qs]}


def run(data_dir: Path) -> dict:
    if F.left(data_dir):
        return {"status": "waiting for the 30 m read"}
    choice = json.loads((data_dir / F.SLOW / "frames.json").read_text())["by_site"]
    made = 0
    for f, sites in F.layouts(data_dir).items():
        with np.load(data_dir / F.OUT / f"F{f}.npz") as z:
            refs, secs = z["ref"].astype(str).tolist(), z["sec"].astype(str).tolist()
            dates = pd.to_datetime(pd.Series(secs), format="%Y%m%dT%H%M%SZ").values.astype("datetime64[D]")
            for name, lay in sites.items():
                c = choice[name]
                if name + "_p" not in z.files or c.get("block_row") is None:
                    continue
                doc = slide(z, name, lay, (c["block_row"], c["block_col"]), dates, refs, secs)
                if doc:
                    write(data_dir / OUT / f"{doc['id']}.json", doc)
                    made += 1
    return {"slides_drawn_at_30_m": made}
