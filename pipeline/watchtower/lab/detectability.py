"""Measurement: does a site's minimum detectable change (observability rating v1) predict what gets caught?

Training side only (handoff D50). For every planted signal on a training quiet stretch (cube v2 tiles,
test 2's recipe), compute
- the planted speed change: speed of the planted signal alone over the LEAD_DAYS before the end minus its speed
  over the BASELINE_DAYS before that, fitted on the series' own dates;
- the site's MDC at that date (rating.noise_mm on the quiet part before the plant, rating.mdc_mm_yr);
- whether detector v0 caught it at the threshold it gets from training quiet time at the 0.01 budget.
Result: catch rate by planted change / MDC. If the rating means anything, the catch rate rises with the ratio.
Output: results/experiments/detectability_v1.json. No pass bar; nothing here is tuned on the result.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from watchtower.detectors import evaluate as E
from watchtower.detectors.v0 import DETECTORS
from watchtower.observability import rating as R
from watchtower.suites.factory import LEAD_DAYS
from watchtower.suites.tiles import suites

OUT = Path("results") / "experiments" / "detectability_v1.json"
BINS = (0, 0.5, 1, 2, 4, 8, np.inf)    # fixed before the numbers were read
BUDGET = 0.01                           # the owner's false-alarm budget (19 Dec 2026)


def _speed(t: np.ndarray, y: np.ndarray) -> float:
    return float(np.polyfit(t, y, 1)[0]) if len(t) >= 3 else np.nan


def planted_change(s) -> float:
    """Speed change (mm/yr) of the planted part alone, at the series' last date."""
    end = s.dates[-1]
    t = (s.dates - end).astype("timedelta64[D]").astype(float) / 365.25
    frac = np.clip((s.dates - s.event_date).astype("timedelta64[D]").astype(float) / ((end - s.event_date).astype(int) or 1), 0, None)
    y = s.meta["added_mm"] * frac ** 2
    r = t > -LEAD_DAYS / 365.25
    b = (t <= -LEAD_DAYS / 365.25) & (t > -(LEAD_DAYS + R.BASELINE_DAYS) / 365.25)
    return _speed(t[r], y[r]) - _speed(t[b], y[b])


def half_catch_ratio(ratio: np.ndarray, caught: np.ndarray) -> float | None:
    """Planted change / MDC at which half are caught: logistic fit of caught on log(ratio) (Newton steps, no library)."""
    ok = ratio > 0
    x, y = np.log(ratio[ok]), caught[ok].astype(float)
    if len(x) < 20 or y.min() == y.max():
        return None
    X = np.column_stack([np.ones_like(x), x])
    w = np.zeros(2)
    for _ in range(50):
        p = 1 / (1 + np.exp(-(X @ w)))
        H = X.T @ (X * (p * (1 - p))[:, None]) + 1e-9 * np.eye(2)
        step = np.linalg.solve(H, X.T @ (y - p))
        w += step
        if np.abs(step).max() < 1e-8:
            break
    return float(np.exp(-w[0] / w[1])) if w[1] > 0 else None


def run(data_dir: Path) -> dict:
    train, _ = suites(data_dir, inner=0)
    fn = DETECTORS["speed_change/v0"]
    scored = [(s, *E.scores(s, fn)) for s in train]
    thr = E.calibrate(scored, BUDGET)
    rows = []
    for s, d, sc in scored:
        if s.kind != "synthetic":
            continue
        quiet = s.dates < s.event_date
        sigma = R.noise_mm(s.mm[quiet])
        mdc = R.mdc_mm_yr(s.dates, s.dates[-1], sigma)
        dv = planted_change(s)
        if not (np.isfinite(mdc) and np.isfinite(dv) and mdc > 0):
            continue
        rows.append({"ratio": dv / mdc, "caught": E.hit(d, sc, s.dates[-1], thr)[0], "added_mm": s.meta["added_mm"], "mdc": mdc})
    ratio = np.array([r["ratio"] for r in rows])
    caught = np.array([r["caught"] for r in rows])
    table = []
    for lo, hi in zip(BINS[:-1], BINS[1:]):
        m = (ratio >= lo) & (ratio < hi)
        table.append({"planted_change_over_mdc": f"{lo}-{hi if np.isfinite(hi) else 'up'}", "planted": int(m.sum()),
                      "caught": int(caught[m].sum()), "catch_rate": round(float(caught[m].mean()), 3) if m.any() else None})
    by_size = {}
    for mm in sorted({r["added_mm"] for r in rows}):
        k = [r for r in rows if r["added_mm"] == mm]
        hi = [r for r in k if r["ratio"] >= 1]
        lo = [r for r in k if r["ratio"] < 1]
        by_size[str(mm)] = {"planted": len(k), "caught_where_ratio_at_least_1": f"{sum(r['caught'] for r in hi)} of {len(hi)}",
                            "caught_where_ratio_below_1": f"{sum(r['caught'] for r in lo)} of {len(lo)}"}
    doc = {"title": "Does the minimum detectable change predict what is caught?", "kind": "measurement (training side only)",
           "rule": R.RULE, "detector": "speed_change/v0", "threshold_from_training": round(thr, 4), "budget_per_site_year": BUDGET,
           "planted_signals_used": len(rows), "by_ratio": table, "by_planted_size_mm": by_size,
           "mdc_mm_yr_median": round(float(np.median([r["mdc"] for r in rows])), 1) if rows else None,
           "half_catch_ratio": (lambda h: round(h, 2) if h else None)(half_catch_ratio(ratio, caught)),
           "half_catch_note": "Planted change / MDC at which detector v0 catches half (logistic fit on log ratio). "
                              "Multiply a site's MDC by it for the change detector v0 actually needs.",
           "caveats": "Planted signals sit on training quiet time only, so the noise is real but the run-up shape is ours "
                      "(t-squared over 120 days). MDC uses Z = 3 noise units; detector v0 uses its own noise and a threshold set "
                      "by the false-alarm budget, so the rate at ratio 1 is not expected to be 50%. What matters is whether the "
                      "rate rises with the ratio."}
    p = data_dir / OUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True, default=float) + "\n")
    return doc
