"""Which methods catch the real failures of the training half? Counted properly (audit 24 Dec 2026, F2 and F5).

A place counts once, however many radar frames saw it, and only if the radar could see it (observability rating). Each method's
alarm level is set by evaluate.calibrate_exact to the owner's budget on the same sites' quiet time; the rate it achieved is
published. Chance: how many places that rate would catch by luck, summed over every frame's 90-day window.
Also here: the failure-shape filter's alarm level on slow-slide cells, which are noisier than ordinary ground.
Training half only, already opened. A measurement, never a result. Output: results/experiments/real_failures_v2.json.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.lab import detector_league as L

OUT = Path("results") / "experiments" / "real_failures_v2.json"
ONE_SERIES = ("Speed change (detector v0)", "Failure-shape filter", "Left its own track", "Bend in the curve",
              "Chaos: critical slowing down", "Betting against quiet", "Recent speed only (baseline)")


def poisson_upper(k: int, mean: float) -> float:
    """P(at least k) when luck alone gives `mean`."""
    term, below = np.exp(-mean), 0.0
    for i in range(k):
        below += term
        term *= mean / (i + 1)
    return float(max(0.0, 1 - below))


def slide_level(data_dir: Path) -> dict:
    """The failure-shape filter on the training slides' own cells: its false-alarm rate at the logged level, and the level it needs."""
    from watchtower.forecast.live_league import cells
    q, years = [], 0.0
    for _, _, kind, _, dates, v, seg in cells(data_dir, live=False):
        if kind != "slide":
            continue
        ids, n = np.unique(seg, return_counts=True)
        k = seg == ids[n.argmax()]
        t, y = dates[k].astype("datetime64[D]").astype(float), v[k]
        at = np.nonzero(t - t[0] >= L.WARM)[0]
        if len(at) < 5:
            continue
        q.append(np.array([L.matched_filter(t[:i + 1], y[:i + 1], None, None) for i in at], float))
        years += (t[at[-1]] - t[at[0]]) / 365.25
    now = json.loads((L.S.REG_DIR / "forecast-league-v2.json").read_text())["spec"]["thresholds"]["failure_shape_level"]
    lv = L.level(q, years)
    return {"slide_cells": len(q), "site_years": round(years, 1), "level_logged": now,
            "false_alarms_per_site_year_at_logged_level": round(sum(L.alarms(s, now) for s in q) / years, 4),
            "level_that_meets_the_budget": round(lv, 3) if np.isfinite(lv) else None,
            "note": "Slides have real speed-ups, so some of these are not false. Use the higher level before any claim."}


def run(data_dir: Path) -> dict:
    from watchtower.detectors import evaluate as E
    from watchtower.suites.factory import split
    from watchtower.suites.tiles import tile_series
    train, _ = split(tile_series(data_dir))
    ob = pd.read_csv(data_dir / "results" / "observability" / "events.csv").set_index("site")
    ev = [s for s in train if s.kind == "event"]
    places = {s.site for s in ev}
    seen = {p for p in places if ob["class"].get(p) == "observable"}
    windows = sum(s.site in seen for s in ev)
    rows = []
    for name in ONE_SERIES:
        fn = L.METHODS[name]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            sc = [(s, *E.scores(s, lambda t, y, fn=fn: fn(t, y, None, None))) for s in train]
        thr, rate = E.calibrate_exact(sc, L.BUDGET)
        hit = sorted({s.site for s, d, x in sc if s.kind == "event" and s.site in seen and E.hit(d, x, s.event_date, thr)[0]})
        luck = windows * rate * E.LEAD_DAYS / 365.25
        rows.append({"method": name, "caught": len(hit), "caught_sites": hit, "failure_dates": sorted({str(ob.date[h])[:10] for h in hit}),
                     "false_alarms_per_site_year": round(rate, 4), "expected_by_chance": round(luck, 2),
                     "p_after_counting_all_methods": round(min(1.0, len(ONE_SERIES) * poisson_upper(len(hit), luck)), 3)})
    rows.sort(key=lambda r: -r["caught"])
    doc = {"title": "Real failures caught, counted by place", "kind": "measurement (training half, already opened)", "places": len(places),
           "observable_places": len(seen), "series_at_observable_places": windows, "budget": L.BUDGET, "table": rows,
           "failure_shape_on_slides": slide_level(data_dir)}
    p = data_dir / OUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc
