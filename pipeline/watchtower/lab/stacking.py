"""Measurement (roadmap build-order step 3): stack event sites on their event date. Is there any shared run-up at all?

Training side only (handoff D50). Sites rated observable on the continuous chain (observability rating v1), cube v2
recipe of the tests already run (site 480 m cell minus 7.7 km block, inner 0). For each site, its best frame.

Each site: fit a straight line to its values in the baseline (event-360 d, event-90 d]; residual = value minus that
line, for dates in (event-360 d, event]; median residual per 30-day bin. Stack = mean over EVENT DATES of the mean over
sites on that date (one storm counts once). 95% range by resampling event dates (1,000 draws, fixed seed).
Placebo: the same at the same sites with the event date moved one year earlier (same season), where data allow.
A shared run-up shows as residuals in the last 90 days below zero (towards a failure, away from the satellite) or above,
and not in the placebo. No pass bar; nothing here is tuned on the result.
Output: results/experiments/stacking_v1.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.suites.factory import split
from watchtower.suites.tiles import tile_series

OUT = Path("results") / "experiments" / "stacking_v1.json"
BINS = np.arange(-360, 1, 30)        # fixed before the numbers were read
DRAWS, SEED = 1000, 7


def residual_bins(dates: np.ndarray, mm: np.ndarray, event: np.datetime64) -> np.ndarray | None:
    rel = (dates - event).astype("timedelta64[D]").astype(float)
    base = (rel > -360) & (rel <= -90)
    if base.sum() < 5:
        return None
    a, b = np.polyfit(rel[base], mm[base], 1)
    out = np.full(len(BINS) - 1, np.nan)
    for k, (lo, hi) in enumerate(zip(BINS[:-1], BINS[1:])):
        m = (rel > lo) & (rel <= hi)
        if m.any():
            out[k] = float(np.median(mm[m] - (a * rel[m] + b)))
    return out if np.isfinite(out[-3:]).sum() >= 2 else None


def stack(rows: list[tuple[str, np.ndarray]], rng) -> dict:
    """rows: (event date, bins). Mean over dates of the mean over sites on that date, with a 95% range over dates."""
    by: dict[str, list] = {}
    for d, b in rows:
        by.setdefault(d, []).append(b)
    per_date = np.array([np.nanmean(np.stack(v), axis=0) for v in by.values()])
    if not len(per_date):
        return {"event_dates": 0, "sites": 0}
    mean = np.nanmean(per_date, axis=0)
    draws = np.array([np.nanmean(per_date[rng.integers(0, len(per_date), len(per_date))], axis=0) for _ in range(DRAWS)])
    last = np.nanmean(per_date[:, -3:], axis=1)
    last_draws = np.array([np.nanmean(last[rng.integers(0, len(last), len(last))]) for _ in range(DRAWS)])
    return {"event_dates": len(per_date), "sites": len(rows), "bin_end_days": BINS[1:].tolist(),
            "mean_mm": np.round(mean, 2).tolist(), "lo95_mm": np.round(np.nanpercentile(draws, 2.5, axis=0), 2).tolist(),
            "hi95_mm": np.round(np.nanpercentile(draws, 97.5, axis=0), 2).tolist(),
            "last_90_days_mean_mm": round(float(np.nanmean(last)), 2),
            "last_90_days_95": [round(float(np.nanpercentile(last_draws, 2.5)), 2), round(float(np.nanpercentile(last_draws, 97.5)), 2)]}


def run(data_dir: Path) -> dict:
    ev = pd.read_csv(data_dir / "results" / "observability" / "events.csv")
    seen = set(ev[ev["class_continuous_chain"] == "observable"].site) if "class_continuous_chain" in ev else set()
    train, _ = split(tile_series(data_dir, inner=0))
    best: dict[str, object] = {}
    for s in train:
        if s.kind == "event" and s.site in seen:
            n = int(((s.dates > s.event_date - np.timedelta64(90, "D")) & (s.dates <= s.event_date)).sum())
            if s.site not in best or n > best[s.site][0]:
                best[s.site] = (n, s)
    rng = np.random.default_rng(SEED)
    out = {}
    for hazard in ("landslide", "volcano"):
        real, plac = [], []
        for _, s in best.values():
            if s.hazard != hazard:
                continue
            b = residual_bins(s.dates, s.mm, s.event_date)
            if b is not None:
                real.append((str(s.event_date), b))
            p = residual_bins(s.dates, s.mm, s.event_date - np.timedelta64(365, "D"))
            if p is not None:
                plac.append((str(s.event_date), p))
        out[hazard] = {"events": stack(real, rng), "placebo_one_year_earlier": stack(plac, rng)}
    doc = {"title": "Stacking: is there a shared run-up before events the radar could see?", "kind": "measurement (training side only)",
           "recipe": "cube v2 tiles, inner 0, continuous chain; sites rated observable on the continuous chain (rating v1)",
           "unit": "mm along the line of sight, residual from the baseline straight line; positive = towards the satellite",
           "by_hazard": out,
           "caveats": "Training side only. Event dates in catalogues can be days or weeks off. Line-of-sight sign depends on slope "
                      "facing, so landslides moving in different directions partly cancel in a plain average; the placebo uses the "
                      "same sites and season. A flat stack means no shared run-up visible at this data quality, not that none exists."}
    p = data_dir / OUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True, default=float) + "\n")
    return doc
