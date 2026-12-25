"""Sharp eyes (build plan 2, WP1): NASA's 30 m pixels inside each slide outline, TRAINING half only.

The 480 m tiles average a slide with the still ground around it. Here every radar pass is measured inside the mapped outline
itself, against a ring of ordinary ground RING_M wide around it. The same measurement is made on up to CONTROLS copies of the
same shape, moved to ordinary ground in the same blocks at least CONTROL_KM from every mapped slide (either half) and every
held-out event site. Sites, frames and products are exactly those of slow-sight-v1 (radar/slow/frames.json, listing.json).
No value is ever taken from inside another mapped slide, and no held-out slide is measured.

Writes radar/fine/layout.json (where every shape sits) and per frame radar/fine/F<frame>.npz:
  ref, sec                the passes, in order
  <slide>_f [pass, shape, feature]   int16, FEATURES below; shape 0 is the slide, the rest are its controls
  <slide>_p [pass, pixel]            int16 tenths of a mm, displacement of each outline pixel (raw, not minus the ring)
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight
from watchtower.loaders import opera_disp_s1 as pilot
from watchtower.loaders.opera_disp_tiles import run_pool
from watchtower.sources import require_loadable
from watchtower.suites import slow

SOURCE_ID = "opera_disp_s1"
SLOW = Path("radar") / "slow"
OUT = Path("radar") / "fine"
BLOCK = 256
PIXEL_M = 30
RING_PX = (2, 17)          # the ring: 60 m to about 500 m outside the shape (plan: "outline plus a 500 m ring")
CONTROL_PX = 34            # just over 1 km, the control distance of slow-sight-v1
CONTROLS = 12
MIN_PIXELS = 5             # a median of fewer good pixels is not stored
MIN_RING = 50
NODATA = -32768
FEATURES = ["disp_q10", "disp_q50", "disp_q90", "disp_ring", "disp_far", "short_q50", "short_ring", "short_far",  # 0.1 mm
            "good", "good_ring", "similarity", "similarity_ring", "quality", "quality_ring", "coherence", "coherence_ring",  # 1/1000
            "same_component"]                                                                                        # 1/1000
LAYERS = {"d": "displacement", "s": "short_wavelength_displacement", "m": "recommended_mask", "sim": "phase_similarity",
          "q": "estimated_phase_quality", "coh": "temporal_coherence", "cc": "connected_component_labels"}


def grow(a: np.ndarray, k: int) -> np.ndarray:
    """True where any True lies within k pixels (square neighbourhood)."""
    c = np.pad(np.cumsum(np.cumsum(np.pad(a.astype(np.int32), k), 0), 1), ((1, 0), (1, 0)))
    n = 2 * k + 1
    return (c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]) > 0


def raster(rings: list[np.ndarray], x: np.ndarray, y: np.ndarray) -> np.ndarray:
    gx, gy = np.meshgrid(x, y)
    out = np.zeros(gx.shape, bool)
    for r in rings:
        out ^= slow_sight.inside(gx, gy, r)
    return out


def _axis(v: np.ndarray, a: int, b: int) -> np.ndarray:
    """Pixel centres a..b-1, also past the edge of the grid."""
    return v[0] + np.arange(a, b) * (v[1] - v[0])


def layout_site(name: str, rings_all: dict, x: np.ndarray, y: np.ndarray, closed_xy: np.ndarray, controls: int = CONTROLS,
                pad_blocks: int = 0) -> dict | None:
    """Where one slide, its ring's allowed ground and its controls sit. rings_all: name -> rings in the grid's metres.
    pad_blocks: also take this many blocks on every side (room for more controls)."""
    pts = np.vstack(rings_all[name])
    st = x[1] - x[0]
    c0, c1 = int((pts[:, 0].min() - x[0]) / st) // BLOCK * BLOCK, (int((pts[:, 0].max() - x[0]) / st) // BLOCK + 1) * BLOCK
    r0, r1 = int((y[0] - pts[:, 1].max()) / st) // BLOCK * BLOCK, (int((y[0] - pts[:, 1].min()) / st) // BLOCK + 1) * BLOCK
    q = pad_blocks * BLOCK
    r0, c0, r1, c1 = max(r0 - q, 0), max(c0 - q, 0), min(r1 + q, len(y)), min(c1 + q, len(x))
    if r1 <= r0 or c1 <= c0:
        return None
    k = CONTROL_PX
    xs, ys = _axis(x, c0 - k, c1 + k), _axis(y, r0 - k, r1 + k)
    lim = (xs[0], ys[-1], xs[-1], ys[0])
    every = np.zeros((len(ys), len(xs)), bool)
    for n, rr in rings_all.items():
        p = np.vstack(rr)
        if p[:, 0].max() >= lim[0] and p[:, 0].min() <= lim[2] and p[:, 1].max() >= lim[1] and p[:, 1].min() <= lim[3]:
            every |= raster(rr, xs, ys)
    pins = np.zeros_like(every)
    for px, py in closed_xy:
        i, j = int(round((ys[0] - py) / st)), int(round((px - xs[0]) / st))
        if 0 <= i < len(ys) and 0 <= j < len(xs):
            pins[i, j] = True
    cut = (slice(k, -k), slice(k, -k))
    me = raster(rings_all[name], x[c0:c1], y[r0:r1])
    for n, rr in rings_all.items():                # where a held-out slide overlaps this one, those pixels stay closed
        if slow.held_out(n) and n != name:
            me &= ~raster(rr, x[c0:c1], y[r0:r1])
    if not me.any():
        return None
    near = grow(every | pins, k)[cut]
    ordinary = ~grow(every, 1)[cut] & ~grow(pins, 17)[cut]      # ring and far ground: outside every slide, 500 m from closed sites
    ii, jj = np.nonzero(me)
    taken = np.zeros_like(me)
    moves = []
    rng = np.random.default_rng(int(hashlib.sha256(f"fine:{name}".encode()).hexdigest()[:8], 16))
    lo_i, hi_i, lo_j, hi_j = -ii.min(), me.shape[0] - ii.max(), -jj.min(), me.shape[1] - jj.max()
    for _ in range(4000 if controls <= CONTROLS else 60000):
        if len(moves) == controls:
            break
        di, dj = int(rng.integers(lo_i, hi_i)), int(rng.integers(lo_j, hi_j))
        a, b = ii + di, jj + dj
        if not near[a, b].any() and not taken[a, b].any():
            taken[a, b] = True
            moves.append([di, dj])
    return {"window": [r0, r1, c0, c1], "pixels": [ii.tolist(), jj.tolist()], "moves": moves, "ordinary": ordinary}


def shape_masks(lay: dict) -> list[tuple]:
    """For the slide and each control: (rows, cols of the shape; rows, cols of its ring)."""
    r0, r1, c0, c1 = lay["window"]
    ii, jj = (np.asarray(v) for v in lay["pixels"])
    out = []
    for di, dj in [[0, 0], *lay["moves"]]:
        m = np.zeros((r1 - r0, c1 - c0), bool)
        m[ii + di, jj + dj] = True
        ring = grow(m, RING_PX[1]) & ~grow(m, RING_PX[0]) & lay["ordinary"]
        out.append((ii + di, jj + dj, *np.nonzero(ring)))
    return out


_SHAPES: dict = {}


def cached_shapes(name: str, lay: dict) -> list[tuple]:
    """The masks are the same for every pass: each worker makes them once per slide."""
    key = (name, *lay["window"], len(lay["pixels"][0]))
    if key not in _SHAPES:
        _SHAPES[key] = shape_masks(lay)
    return _SHAPES[key]


def _med(v: np.ndarray, n: int) -> float:
    return float(np.median(v)) if len(v) >= n else np.nan


def measure(a: dict, shapes: list[tuple], ordinary: np.ndarray) -> np.ndarray:
    """[shape, feature] int16 from one window of every layer (metres in, tenths of a millimetre out)."""
    ok = (a["m"] == 1) & np.isfinite(a["d"])
    oks = ok & np.isfinite(a["s"])
    far_d, far_s = _med(a["d"][ok & ordinary], MIN_RING), _med(a["s"][oks & ordinary], MIN_RING)
    out = np.full((len(shapes), len(FEATURES)), np.nan)
    for n, (i, j, p, q) in enumerate(shapes):
        g, gr, gs, gsr = ok[i, j], ok[p, q], oks[i, j], oks[p, q]
        d = a["d"][i, j][g]
        if len(d) >= MIN_PIXELS:
            out[n, 0:3] = np.percentile(d, [10, 50, 90]) * 1e4
        out[n, 3:8] = np.array([_med(a["d"][p, q][gr], MIN_RING), far_d, _med(a["s"][i, j][gs], MIN_PIXELS),
                                _med(a["s"][p, q][gsr], MIN_RING), far_s]) * 1e4
        out[n, 8], out[n, 9] = g.mean() * 1000, (gr.mean() * 1000 if len(gr) else np.nan)
        for k, key in ((10, "sim"), (12, "q"), (14, "coh")):
            v, w = a[key][i, j], a[key][p, q]
            out[n, k], out[n, k + 1] = _med(v[np.isfinite(v)], MIN_PIXELS) * 1000, _med(w[np.isfinite(w)], MIN_RING) * 1000
        if g.any() and gr.any():
            lab, cnt = np.unique(a["cc"][p, q][gr], return_counts=True)
            out[n, 16] = (a["cc"][i, j][g] == lab[cnt.argmax()]).mean() * 1000
    return np.where(np.isfinite(out), np.clip(np.round(out), -32767, 32767), NODATA).astype(np.int16)


def read_fine(g: dict, sites: list[tuple[str, dict]]) -> dict:
    """Worker: one product, every slide of its frame. Each stored block is fetched once."""
    import h5py

    from watchtower.radar.remote import bytes_fetched, open_remote
    f = open_remote(g["url"], pilot.BLOCK)
    try:
        with h5py.File(f, "r") as h:
            row = {"ref": g["ref"], "sec": g["sec"], "sites": from_file(h, sites)}
    except Exception as e:
        raise RuntimeError(f"{type(e).__name__}: {e}") from None
    finally:
        nbytes = bytes_fetched(f)
        f.close()
    return {"frame": g["frame"], "rows": [row], "bytes": nbytes}


def from_file(h, sites: list[tuple[str, dict]]) -> dict:
    window = windows(h)
    res = {}
    for name, lay in sites:
        a = {k: window(k, *lay["window"]) for k in LAYERS}
        ii, jj = (np.asarray(v) for v in lay["pixels"])
        res[name] = (measure(a, cached_shapes(name, lay), lay["ordinary"]), good_mm(a, ii, jj))
    return res


def good_mm(a: dict, ii: np.ndarray, jj: np.ndarray) -> np.ndarray:
    """Displacement of single pixels, int16 tenths of a mm; missing where NASA's mask says bad."""
    v = np.where((a["m"][ii, jj] == 1), a["d"][ii, jj], np.nan) * 1e4
    return np.where(np.isfinite(v), np.clip(np.round(v), -32767, 32767), NODATA).astype(np.int16)


def windows(h):
    """window(layer key, r0, r1, c0, c1) over one open file; each stored block is fetched once."""
    blocks: dict = {}

    def window(key, r0, r1, c0, c1):
        ds = h[LAYERS[key]]
        out = np.zeros((r1 - r0, c1 - c0), np.int32 if key in ("m", "cc") else np.float64)
        for r in range(r0, r1, BLOCK):
            for c in range(c0, c1, BLOCK):
                if (key, r, c) not in blocks:
                    blocks[key, r, c] = ds[r:min(r + BLOCK, ds.shape[0]), c:min(c + BLOCK, ds.shape[1])]
                b = blocks[key, r, c]
                out[r - r0:r - r0 + b.shape[0], c - c0:c - c0 + b.shape[1]] = b
        return out
    return window


def layouts(out_dir: Path, frames: list[int] | None = None) -> dict[int, dict[str, dict]]:
    """frame -> slide -> layout, from outlines, coordinates and grids alone (no movement value)."""
    from pyproj import CRS, Transformer

    from watchtower.lab.places import closed_ground
    choice = json.loads((out_dir / SLOW / "frames.json").read_text())["by_site"]
    if any(slow.held_out(n) for n in choice):
        raise RuntimeError("a held-out slide is in the training list")
    gj = json.loads(gzip.decompress((out_dir / "context" / "usgs_slow_landslides.geojson.gz").read_bytes()))
    rings = {ft["properties"]["name"]: ft["geometry"]["coordinates"] for ft in gj["features"]}
    _, pts = closed_ground(out_dir)
    out: dict[int, dict] = {}
    for f in sorted({c["frame"] for c in choice.values()} & set(frames if frames is not None else [c["frame"] for c in choice.values()])):
        with np.load(out_dir / SLOW / "grids" / f"F{f}.npz") as z:
            x, y, wkt = z["x"], z["y"], str(z["wkt"])
        t = Transformer.from_crs(4326, CRS.from_wkt(wkt), always_xy=True)
        box = Transformer.from_crs(CRS.from_wkt(wkt), 4326, always_xy=True).transform(
            np.array([x[0], x[-1], x[0], x[-1]]), np.array([y[0], y[0], y[-1], y[-1]]))
        w, e, s, n = min(box[0]) - .1, max(box[0]) + .1, min(box[1]) - .1, max(box[1]) + .1
        here = {k: [np.column_stack(t.transform(*np.asarray(r, float)[:, :2].T)) for r in rr] for k, rr in rings.items()
                if w <= rr[0][0][0] <= e and s <= rr[0][0][1] <= n}
        near = [p for p in pts if w <= p[0] <= e and s <= p[1] <= n]
        closed = np.column_stack(t.transform(*np.array(near).T)) if near else np.zeros((0, 2))
        for name, c in choice.items():
            if c["frame"] == f and name in here:
                lay = layout_site(name, here, x, y, closed)
                if lay:
                    out.setdefault(f, {})[name] = lay
    return out


def _load(p: Path) -> dict:
    if not p.exists():
        return {}
    with np.load(p) as z:
        d = {k: z[k] for k in z.files}
    names = [k[:-2] for k in d if k.endswith("_f")]
    return {(str(r), str(s)): {n: (d[n + "_f"][i], d[n + "_p"][i]) for n in names} for i, (r, s) in enumerate(zip(d["ref"], d["sec"]))}


def _save(p: Path, rows: dict) -> None:
    keys = sorted(rows)
    names = sorted(rows[keys[0]])
    d = {"ref": np.array([k[0] for k in keys]), "sec": np.array([k[1] for k in keys])}
    for n in names:
        d[n + "_f"], d[n + "_p"] = (np.stack([rows[k][n][i] for k in keys]) for i in (0, 1))
    buf = io.BytesIO()
    np.savez_compressed(buf, **d)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(buf.getvalue())


def left(out_dir: Path) -> dict[int, int]:
    """frame -> products still to read."""
    listing = json.loads((out_dir / SLOW / "listing.json").read_text())
    out = {}
    for f, gs in listing.items():
        p = out_dir / OUT / f"F{f}.npz"
        have = set()
        if p.exists():
            with np.load(p) as z:
                have = set(zip(z["ref"].astype(str), z["sec"].astype(str)))
        n = sum((g["ref"], g["sec"]) not in have for g in gs)
        if n:
            out[int(f)] = n
    return out


def shards(out_dir: Path, n: int = 20) -> list[list[int]]:
    """Frames still to read, in at most n groups of about equal work (products x slides)."""
    choice = json.loads((out_dir / SLOW / "frames.json").read_text())["by_site"]
    per = pd.Series([c["frame"] for c in choice.values()]).value_counts()
    todo = {f: k * (2 + int(per[f])) for f, k in left(out_dir).items()}
    groups = [[0, []] for _ in range(min(n, len(todo)))]
    for f, w in sorted(todo.items(), key=lambda kv: -kv[1]):
        g = min(groups, key=lambda q: q[0])
        g[0] += w
        g[1].append(f)
    return [sorted(g[1]) for g in groups]


def read(out_dir: Path, frames: list[int], reader=read_fine, workers: int = pilot.WORKERS, budget_s: float = 45 * 60) -> dict:
    require_loadable(SOURCE_ID)
    t0 = time.time()
    lay = layouts(out_dir, frames)
    listing = json.loads((out_dir / SLOW / "listing.json").read_text())
    have = {f: _load(out_dir / OUT / f"F{f}.npz") for f in lay}
    tasks = [(g, list(lay[f].items())) for f in lay for g in listing[str(f)] if (g["ref"], g["sec"]) not in have[f]]
    new, failures, done, nbytes = run_pool(tasks, reader, workers, budget_s)
    for f, rows in new.items():
        have[f].update({(r["ref"], r["sec"]): r["sites"] for r in rows})
        _save(out_dir / OUT / f"F{f}.npz", have[f])
    if failures and not done:
        raise RuntimeError(f"opera_disp_fine: every product failed; first: {failures[0]}")
    return {"frames": sorted(lay), "products_read": done, "products_left": len(tasks) - done, "failed": len(failures),
            "megabytes_fetched": round(nbytes / 1e6), "minutes": round((time.time() - t0) / 60, 1), "failures_sample": failures[:3]}


def write_layout(out_dir: Path) -> dict:
    """Publish where each shape sits, so every number can be checked against NASA's files."""
    doc = {"pixel_m": PIXEL_M, "features": FEATURES, "ring_px": RING_PX, "control_px": CONTROL_PX, "missing": NODATA, "frames": {
        str(f): {n: {"window": v["window"], "pixels": len(v["pixels"][0]), "control_moves_px": v["moves"]} for n, v in s.items()}
        for f, s in layouts(out_dir).items()}}
    (out_dir / OUT).mkdir(parents=True, exist_ok=True)
    (out_dir / OUT / "layout.json").write_text(json.dumps(doc, sort_keys=True) + "\n")
    sl = [v for s in doc["frames"].values() for v in s.values()]
    return {"slides": len(sl), "with_controls": sum(bool(v["control_moves_px"]) for v in sl),
            "controls": sum(len(v["control_moves_px"]) for v in sl)}
