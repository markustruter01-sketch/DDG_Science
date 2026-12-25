"""Audit, 26 Dec 2026. Exploratory, OPEN training slides only, nothing registered, nothing published.
Question: does averaging a whole outline (radar/own.measure) hide a faster-moving core? For each slide: the outline's speed as measured,
against the speeds of its single 30 m cells (3 x 3 smoothed), and the same cell speeds on its still-ground copies (the noise)."""
import json
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", "data", "https://github.com/markustruter01-sketch/DDG_Science", "/tmp/data"], check=True)
import pandas as pd  # noqa: E402

from watchtower.lab import own_sight as W  # noqa: E402
from watchtower.lab.places import closed_ground  # noqa: E402
from watchtower.loaders import opera_cslc as C  # noqa: E402
from watchtower.radar import own as O  # noqa: E402
from watchtower.suites import slow  # noqa: E402

SITES = "wc459 wc016 wc457 wc528 wc033 wc447 wc609 wc472 wc508 wc335 wc292 wc350 wc473 wc474 wc475 wc108 wc565".split()


def box(a):
    p = np.pad(a, 1)
    return sum(p[i:i + a.shape[0], j:j + a.shape[1]] for i in range(3) for j in range(3)) / 9


def cell_speeds(d, pr, mm):
    """mm [pair, cell] -> (speed of every cell in mm a year, share of its pass-to-pass steps near the 14 mm limit)."""
    n = len(d)
    a = np.zeros((len(pr), n - 1))
    for k, (i, j) in enumerate(pr):
        a[k, i:j] = 1
    adj = {i: k for k, (i, j) in enumerate(pr) if j == i + 1}
    if len(adj) < n - 1:
        return None
    est = np.stack([mm[adj[c]] for c in range(n - 1)])
    mm = mm + O.CYCLE * np.round((a @ est - mm) / O.CYCLE)
    pos = np.vstack([np.zeros(mm.shape[1]), np.cumsum(np.linalg.lstsq(a, mm, rcond=None)[0], 0)])
    t = (d - d[0]).astype(float) / 365.25
    t = t - t.mean()
    return (t[:, None] * (pos - pos.mean(0))).sum(0) / (t ** 2).sum(), (np.abs(est) > 0.35 * O.CYCLE).mean(0)


if __name__ == "__main__":
    D = Path("/tmp/data")
    assert not any(slow.held_out(s) for s in SITES)
    inv = pd.read_csv(D / "context/usgs_slow_landslides.csv").set_index("name")
    rings, closed = W.outlines(D), closed_ground(D)[1]
    frames = json.loads((D / "radar/slow/frames.json").read_text())["by_site"]
    listing = json.loads((D / "radar/slow/listing.json").read_text())
    q = lambda v, p: float(np.percentile(v, p)) if len(v) else float("nan")  # noqa: E731
    with ProcessPoolExecutor(12) as ex:
        for s in SITES:
            try:
                r, f = inv.loc[s], frames[s]
                m, k = 2500 / 111200, np.cos(np.radians(r.lat))
                im = C.search(r.lon, r.lat)
                b = C.matching_burst(im, {g["sec"][:8] for g in listing[str(f["frame"])]})
                mine = [g for g in im if g["burst"] == b and W.FIRST <= g["date"][:8] <= W.LAST]
                z, d, a, _ = W.read_site(s, mine, (r.min_lon - m / k, r.min_lat - m, r.max_lon + m / k, r.max_lat + m), ex)
                shapes = W.lay_out(s, a["x"], a["y"], a["epsg"], rings, closed)["shapes"]
                me, ring = shapes[0]
                still = np.zeros_like(me)
                for c, _ in shapes[1:]:
                    still |= c
                sign = float(np.sign(f["downslope_los"]))
                whole = O.measure(z, d, shapes[:1])[0]
                pr = O.pairs(d)
                power = np.stack([O.multilook(np.abs(x) ** 2) for x in z])
                mm, coh = np.zeros((len(pr), *me.shape), np.float32), np.zeros(me.shape)
                for n, (i, j) in enumerate(pr):
                    u, c = O.interferogram(z[i], z[j], power[i], power[j])
                    ref = (u[ring] * c[ring] ** 2).sum()
                    mm[n] = -np.angle(box(u * c) * np.conj(ref)) * O.MM
                    coh += box(c) / len(pr)
                out = {}
                for name, mask in (("slide", me), ("still", still)):
                    got = cell_speeds(d, pr, mm[:, mask].astype(float))
                    if got is None:
                        raise RuntimeError("a gap of over 60 days")
                    v, near = got[0] * sign, got[1]
                    ok = coh[mask] >= W.MIN_COH
                    out[name] = (v[ok], near[ok], float(ok.mean()), v, coh[mask])
                v, near, share, allv, cc = out["slide"]
                n0 = out["still"][0]
                bar = q(n0, 98)
                print("CELL", json.dumps({"site": s, "passes": len(d), "cells": int(me.sum()), "clear_share": round(share, 2),
                                          "outline_speed": round(whole["speed"] * sign, 1), "cells_mean": round(float(v.mean()), 1) if len(v) else None,
                                          "cells_median": round(q(v, 50), 1), "cells_p90": round(q(v, 90), 1), "cells_p98": round(q(v, 98), 1),
                                          "near_limit_in_fast_cells": round(float(near[v >= q(v, 90)].mean()), 2) if len(v) else None,
                                          "still_cells": int(len(n0)), "still_median": round(q(n0, 50), 1), "still_p90": round(q(n0, 90), 1), "still_p98": round(bar, 1),
                                          "slide_cells_beyond_still_p98": round(float((v > bar).mean()), 2) if len(v) else None,
                                          "fuzzy_cells_speed_median": round(q(allv[cc < W.MIN_COH], 50), 1)}), flush=True)
            except Exception as e:
                print("CELL", json.dumps({"site": s, "failed": f"{type(e).__name__}: {e}"[:200]}), flush=True)
