"""Our own movement measurement from coregistered radar images (loaders/opera_cslc.py): small, open, and free of look-ahead.

For every pair of passes up to MAX_GAP days and MAX_STEP passes apart:
  1. multiply one image by the conjugate of the other and average to 30 m cells (3 x 6 image cells), with the coherence of each cell;
  2. subtract the ring's phase: one constant for the pair, from ordinary ground 60-500 m around the shape, weighted by coherence squared;
  3. the shape's phase is the coherence-weighted average direction of its cells, in millimetres along the line of sight. If the cells
     agree no better than chance the pair is dropped: noise read "downhill" would otherwise look like steady movement.
Then the steps between neighbouring passes are solved from all pairs together (weighted least squares), after a whole-cycle check: a long
pair that disagrees with the short ones by about a full cycle is moved by that cycle.
Positive = towards the satellite, as in DISP-S1. A step of more than 14 mm between passes relative to the ring cannot be told from a
smaller one the other way; `ambiguous` reports how often a step sits near that limit. With `downhill` = -1 or +1 (the sign downhill
movement has in this view) a step is read between UPHILL_MM the wrong way and 20.7 mm downhill, because slides do not climb. The same
reading must then be given to the ordinary ground a slide is compared with.
"""

from __future__ import annotations

import numpy as np

WAVELENGTH_MM = 55.465763
MM = WAVELENGTH_MM / (4 * np.pi)
CYCLE = WAVELENGTH_MM / 2
LOOKS = (3, 6)
MAX_GAP, MAX_STEP = 60, 3
UPHILL_MM = 7.0
MIN_CELLS, MIN_RING = 5, 50


def multilook(a: np.ndarray) -> np.ndarray:
    r, c = (n // k for n, k in zip(a.shape[-2:], LOOKS))
    a = a[..., : r * LOOKS[0], : c * LOOKS[1]]
    return a.reshape(*a.shape[:-2], r, LOOKS[0], c, LOOKS[1]).mean((-3, -1))


def cells(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Map coordinates of the 30 m cell centres."""
    r, c = len(y) // LOOKS[0], len(x) // LOOKS[1]
    return x[: c * LOOKS[1]].reshape(c, -1).mean(1), y[: r * LOOKS[0]].reshape(r, -1).mean(1)


def pairs(dates: np.ndarray, max_step: int = MAX_STEP, max_gap: int = MAX_GAP) -> list[tuple[int, int]]:
    d = dates.astype("datetime64[D]").astype(int)
    return [(i, j) for i in range(len(d)) for j in range(i + 1, min(i + 1 + max_step, len(d))) if d[j] - d[i] <= max_gap]


def interferogram(a: np.ndarray, b: np.ndarray, pa: np.ndarray, pb: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """30 m phase vector (unit length) and coherence. pa, pb: the two images' own 30 m power."""
    i = multilook(a * np.conj(b))
    with np.errstate(all="ignore"):
        coh = np.abs(i) / np.sqrt(pa * pb)
        u = i / np.abs(i)
    bad = ~np.isfinite(coh) | ~np.isfinite(u)
    return np.where(bad, 0, u), np.where(bad, 0, coh)


def solve(n: int, pr: list[tuple[int, int]], mm: np.ndarray, w: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """(position, piece, typical misfit of a pair in mm). Where no good pair bridges two passes the record breaks: a new piece starts
    from zero, its offset is unknown and never guessed. A pass with no good pair on either side is NaN, piece -1."""
    ok = np.isfinite(mm) & (w > 0)
    p, mm, w = [q for q, k in zip(pr, ok) if k], mm[ok].copy(), w[ok]
    pos, piece = np.full(n, np.nan), np.full(n, -1)
    if not len(p):
        return pos, piece, np.nan
    a = np.zeros((len(p), n - 1))
    for k, (i, j) in enumerate(p):
        a[k, i:j] = 1
    linked = (a != 0).any(0)
    s, short = np.sqrt(w), a.sum(1) == 1
    est = np.array([np.average(mm[short & (a[:, c] > 0)], weights=w[short & (a[:, c] > 0)]) if (short & (a[:, c] > 0)).any() else np.nan for c in range(n - 1)])
    for k in np.nonzero(~short)[0]:
        guess = est[a[k] > 0]
        if np.isfinite(guess).all():                        # only a pair whose every short step is known can be checked for a lost cycle
            mm[k] += CYCLE * np.round((guess.sum() - mm[k]) / CYCLE)
    v, *_ = np.linalg.lstsq(a[:, linked] * s[:, None], mm * s, rcond=None)
    step = np.full(n - 1, np.nan)
    step[linked] = v
    now = -1
    for c in range(n - 1):
        if linked[c]:
            if piece[c] < 0:
                now += 1
                pos[c], piece[c] = 0.0, now
            pos[c + 1], piece[c + 1] = pos[c] + step[c], now
    return pos, piece, float(np.sqrt(np.average((mm - a[:, linked] @ v) ** 2, weights=w)))


def ring_of(shape: np.ndarray, ordinary: np.ndarray, grow) -> np.ndarray:
    return grow(shape, 17) & ~grow(shape, 2) & ordinary


def measure(z: np.ndarray, dates: np.ndarray, shapes: list[tuple[np.ndarray, np.ndarray]], max_step: int = MAX_STEP,
            max_gap: int = MAX_GAP, downhill: int = 0) -> list[dict]:
    """z [pass, row, col] complex; shapes: (30 m mask of the shape, 30 m mask of its ring). One series per shape."""
    n, pr = len(z), pairs(dates, max_step, max_gap)
    power = np.stack([multilook(np.abs(q) ** 2) for q in z])
    out = [{"mm": np.full(len(pr), np.nan), "w": np.zeros(len(pr)), "coh": np.full(len(pr), np.nan), "coh_ring": np.full(len(pr), np.nan)} for _ in shapes]
    for k, (i, j) in enumerate(pr):
        u, c = interferogram(z[i], z[j], power[i], power[j])
        for s, (m, ring) in zip(out, shapes):
            if m.sum() < MIN_CELLS or ring.sum() < MIN_RING:
                continue
            ref = (u[ring] * c[ring] ** 2).sum()
            v = (u[m] * np.conj(ref) * c[m] ** 2).sum()
            if ref == 0 or v == 0:
                continue
            agree = np.abs(v) / np.abs(ref) / (c[m] ** 2).sum()       # 1 = every cell says the same
            if agree < min(3 / np.sqrt(m.sum()), 0.9):                # no better than chance (random cells reach this about once in 8,000)
                continue
            s["mm"][k], s["w"][k] = -np.angle(v) * MM, max(agree, 1e-3) ** 2
            s["coh"][k], s["coh_ring"][k] = c[m].mean(), c[ring].mean()
    d = dates.astype("datetime64[D]")
    for s in out:
        if downhill:
            along = s["mm"] * downhill                       # downhill counts positive here
            s["mm"] = np.where(along < -UPHILL_MM, along + CYCLE, along) * downhill
        s["position"], s["piece"], s["misfit"] = solve(n, pr, s["mm"], s["w"])
        near = [abs(v) for v, (i, j) in zip(s["mm"], pr) if j == i + 1 and np.isfinite(v)]
        s["ambiguous"] = float(np.mean(np.array(near) > 0.35 * CYCLE)) if near else np.nan
        s["speed"], s["speed_se"] = line(d, s["position"], s["piece"])
    return out


def line(dates: np.ndarray, p: np.ndarray, piece: np.ndarray | None = None) -> tuple[float, float]:
    """mm a year: one slope for all pieces, a free offset for each piece of 3 passes or more. The error allows for neighbours in time
    being alike."""
    piece = np.zeros(len(p), int) if piece is None else np.asarray(piece)
    ids, n = np.unique(piece[np.isfinite(p)], return_counts=True)
    ok = np.isfinite(p) & np.isin(piece, ids[n >= 3])
    if ok.sum() < 8:
        return np.nan, np.nan
    t, y, q = (dates[ok] - dates[ok][0]).astype(float) / 365.25, p[ok].copy(), piece[ok]
    for i in np.unique(q):
        t[q == i] -= t[q == i].mean()
        y[q == i] -= y[q == i].mean()
    b = (t * y).sum() / (t ** 2).sum()
    r = y - b * t
    lag = np.clip(np.corrcoef(r[:-1], r[1:])[0, 1], 0, 0.95) if r.std() > 0 else 0.0
    dof = max(ok.sum() - len(np.unique(q)) - 1, 1)
    return float(b), float(np.sqrt((r ** 2).sum() / dof / (t ** 2).sum()) * np.sqrt((1 + lag) / (1 - lag)))
