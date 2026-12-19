"""Audit probe: why does a least-squares GPS rate disagree with the station's quarterly medians? Derived numbers only."""
import sys

import numpy as np

sys.path.insert(0, "pipeline")
from watchtower.fetch import get  # noqa: E402
from watchtower.loaders.ngl_gps import SERIES, parse_tenv3  # noqa: E402

for sta in ("SAWC", "HOTK", "P311"):
    g = parse_tenv3(get(SERIES.format(sta=sta)), sta)
    w = g[(g.date >= "2022-07-01") & (g.date <= "2026-06-30")].copy()
    print(sta, "days", len(w), "unique reflon", sorted(set(g.reflon.round(4)))[:5], "unique e0", sorted(set(w.e0)), "unique n0", sorted(set(w.n0))[:4], "unique u0", sorted(set(w.u0))[:4])
    print("  decyear monotonic:", bool((np.diff(w.decyear) > 0).all()), "decyear range", round(w.decyear.min(), 3), round(w.decyear.max(), 3))
    for c, c0 in (("east", "e0"), ("north", "n0"), ("up", "u0")):
        tot = (w[c0] + w[c]).to_numpy(float)
        frac = w[c].to_numpy(float)
        t = w.decyear.to_numpy(float)
        ls = np.polyfit(t, tot, 1)[0] * 1000
        ls_frac = np.polyfit(t, frac, 1)[0] * 1000
        med = (np.median(tot[-90:]) - np.median(tot[:90])) / (np.median(t[-90:]) - np.median(t[:90])) * 1000
        dj = np.abs(np.diff(tot)) * 1000
        print(f"  {c}: least-squares rate {ls:8.1f} mm/yr | fraction-only rate {ls_frac:8.1f} | first/last-90-day medians rate {med:6.1f} | "
              f"largest day-to-day jump {dj.max():8.1f} mm | days more than 100 mm from the running median: {int((np.abs(tot - np.median(tot)) > 0.1).sum())} | fraction min/max {frac.min():.3f} {frac.max():.3f}")
