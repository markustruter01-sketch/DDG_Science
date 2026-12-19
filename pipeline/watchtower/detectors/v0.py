"""Detector v0 and its baselines: league season 1 entrants (roadmap 5.10). Plain maths, no learning.

Each detector maps a series up to a date to a score; an alert is score >= threshold.
The threshold is never chosen here: it is set on training quiet time to meet the false-alarm
budget (watchtower.detectors.evaluate.calibrate), then locked before the held-out test.
"""

from __future__ import annotations

import numpy as np

RECENT_DAYS = 90     # PROPOSED: "now" speed window
BEFORE_DAYS = 270    # PROPOSED: background speed window just before it
MIN_EACH = 5         # PROPOSED: dated values needed in each window


def _fit(t: np.ndarray, v: np.ndarray):
    a, b = np.polyfit(t, v, 1)
    return a, v - (a * t + b)


def speed_change(t_days: np.ndarray, mm: np.ndarray) -> float:
    """Tuscany-style rule: how far the recent speed departs from the speed just before, in noise units."""
    now = t_days[-1]
    r = t_days > now - RECENT_DAYS
    b = (t_days <= now - RECENT_DAYS) & (t_days > now - RECENT_DAYS - BEFORE_DAYS)
    if r.sum() < MIN_EACH or b.sum() < MIN_EACH:
        return np.nan
    vr, er = _fit(t_days[r], mm[r])
    vb, eb = _fit(t_days[b], mm[b])
    noise = 1.4826 * np.median(np.abs(np.concatenate([er, eb]))) + 1e-6  # robust spread, mm
    se = noise * np.sqrt(1 / (np.var(t_days[r]) * r.sum() + 1e-9) + 1 / (np.var(t_days[b]) * b.sum() + 1e-9))
    return abs(vr - vb) / se


def recent_speed(t_days: np.ndarray, mm: np.ndarray) -> float:
    """Baseline: recent speed alone, in noise units (no comparison with the past)."""
    now = t_days[-1]
    r = t_days > now - RECENT_DAYS
    if r.sum() < MIN_EACH:
        return np.nan
    v, e = _fit(t_days[r], mm[r])
    noise = 1.4826 * np.median(np.abs(e)) + 1e-6
    return abs(v) / (noise / np.sqrt(np.var(t_days[r]) * r.sum() + 1e-9))


def always_quiet(t_days: np.ndarray, mm: np.ndarray) -> float:
    return 0.0


DETECTORS = {"speed_change/v0": speed_change, "recent_speed/baseline": recent_speed, "always_quiet/baseline": always_quiet}


DEPART_RECENT_DAYS = 60   # PROPOSED
DEPART_TREND_DAYS = 365   # PROPOSED


def trend_departure(t_days: np.ndarray, mm: np.ndarray) -> float:
    """How far the last 60 days sit from where the previous year's straight line said they would be, in noise units.

    Unlike speed_change it does not need to fit a speed to the few recent dates: it asks whether the
    recent positions have left the site's own track. Steady creep scores zero; a departure scores high.
    """
    now = t_days[-1]
    r = t_days > now - DEPART_RECENT_DAYS
    b = (t_days <= now - DEPART_RECENT_DAYS) & (t_days > now - DEPART_RECENT_DAYS - DEPART_TREND_DAYS)
    if r.sum() < 3 or b.sum() < 10:
        return np.nan
    a, c = np.polyfit(t_days[b], mm[b], 1)
    res_b = mm[b] - (a * t_days[b] + c)
    noise = 1.4826 * np.median(np.abs(res_b - np.median(res_b))) + 1e-6
    return abs(float(np.median(mm[r] - (a * t_days[r] + c)))) / (noise / np.sqrt(r.sum()))


DETECTORS["trend_departure/v1"] = trend_departure
