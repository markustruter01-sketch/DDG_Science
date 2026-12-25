"""Raw-radar pilot, step 2: our own processing against NASA's finished 30 m product, on the open pilot slides, July 2016 to Sept 2018."""
import gzip
import json
import subprocess
import zipfile
from pathlib import Path

import numpy as np

subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", "data", "https://github.com/markustruter01-sketch/DDG_Science", "/tmp/data"], check=True)
import pandas as pd  # noqa: E402
from pyproj import Transformer  # noqa: E402

from watchtower.lab import fine_sight as M  # noqa: E402
from watchtower.lab.places import closed_ground  # noqa: E402
from watchtower.loaders import opera_disp_fine as F  # noqa: E402
from watchtower.radar import own as O  # noqa: E402
from watchtower.radar.disp import rebase_segments  # noqa: E402
from watchtower.suites import slow  # noqa: E402

D = Path("/tmp/data")
zipfile.ZipFile("earlier/code.zip").extractall(".")
rings = {q["properties"]["name"]: q["geometry"]["coordinates"] for q in
         json.loads(gzip.decompress((D / "context/usgs_slow_landslides.geojson.gz").read_bytes()))["features"]}
_, pts = closed_ground(D)
frames = json.loads((D / "radar/slow/frames.json").read_text())["by_site"]


def nasa(site, sign, first, last):
    with np.load(D / F.OUT / f"F{frames[site]['frame']}.npz") as z:
        refs, secs = z["ref"].astype(str).tolist(), z["sec"].astype(str).tolist()
        v = M.series(M.table(z, site), 0, "headline", sign)
    sv, sid = (np.array(q, float) for q in rebase_segments(refs, v.tolist(), secs))
    d = np.array([np.datetime64(f"{s[:4]}-{s[4:6]}-{s[6:8]}") for s in secs])
    m = (d >= first) & (d <= last) & np.isfinite(sv)
    if m.sum() < 8:
        return np.nan, np.nan, int(m.sum())
    k = sid[m] == pd.Series(sid[m]).mode()[0]
    return (*O.line(d[m][k], sv[m][k]), int(k.sum()))


rows = []
for p in sorted(Path("pilot").glob("*.npz")):
    s = p.stem
    assert not slow.held_out(s)
    with np.load(p) as q:
        z = q["re"].astype(np.float32) + 1j * q["im"].astype(np.float32)
        d = np.array([np.datetime64(f"{t[:4]}-{t[4:6]}-{t[6:]}") for t in q["date"].astype(str)])
        x, y, los, t = q["x"], q["y"], float(q["los"]), Transformer.from_crs(4326, int(q["epsg"]), always_xy=True)
    cx, cy = O.cells(x, y)
    every, shut, me = (np.zeros((len(cy), len(cx)), bool) for _ in range(3))
    lo, la = np.array(rings[s][0])[0, :2]
    for n, rr in rings.items():
        if abs(rr[0][0][0] - lo) < .15 and abs(rr[0][0][1] - la) < .15:
            m = F.raster([np.column_stack(t.transform(*np.asarray(r, float)[:, :2].T)) for r in rr], cx, cy)
            every |= m
            if slow.held_out(n):
                shut |= m
            if n == s:
                me = m
    me &= ~shut
    for a, b in pts:
        if abs(a - lo) < .1 and abs(b - la) < .1:
            px, py = t.transform(a, b)
            every |= np.hypot(cx[None] - px, cy[:, None] - py) < 500
    ordinary = ~F.grow(every, 1)
    shapes = [(me, O.ring_of(me, ordinary, F.grow))]
    ii, jj = np.nonzero(me)
    rng, taken = np.random.default_rng(5), F.grow(every, 3)
    for _ in range(20000):                                   # still-ground copies; big slides use a corner of themselves
        if len(shapes) == 9:
            break
        k = rng.integers(len(ii))
        near = (np.abs(ii - ii[k]) < 8) & (np.abs(jj - jj[k]) < 8)
        a, b = ii[near] + rng.integers(-ii[near].min(), me.shape[0] - ii[near].max()), jj[near] + rng.integers(-jj[near].min(), me.shape[1] - jj[near].max())
        if len(a) >= 20 and not taken[a, b].any():
            m = np.zeros_like(me)
            m[a, b] = True
            taken |= m
            shapes.append((m, O.ring_of(m, ordinary, F.grow)))
    r = O.measure(z, d, shapes)
    o, c = r[0], [q for q in r[1:] if np.isfinite(q["speed"])]
    nv, ne, nn = nasa(s, los, d[0], d[-1])
    rows.append({"site": s, "cells": int(me.sum()), "passes": len(d), "own": o["speed"], "own_se": o["speed_se"], "nasa": nv, "nasa_se": ne, "nasa_n": nn,
                 "coh": np.nanmedian(o["coh"]), "coh_ring": np.nanmedian(o["coh_ring"]), "misfit": o["misfit"], "ambig": o["ambiguous"],
                 "controls": len(c), "ctl_rms": float(np.sqrt(np.mean([q["speed"] ** 2 for q in c]))) if c else np.nan,
                 "reached": str(d[np.isfinite(o["position"])][-1]) if np.isfinite(o["position"]).any() else "-"})
t = pd.DataFrame(rows)
for line in t.round(2).to_string().splitlines():
    print("OWN", line)
