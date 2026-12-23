"""Score detectors on suites: rolling over every radar date, as the system would run live.

- Quiet time: every date up to a series' quiet_until. Alerts there are false alarms. Consecutive
  alerting dates count as one alarm (an alarm stays on until the score falls below the threshold).
  Rate = alarms per site-year of quiet time scored.
- Event and synthetic: a hit if any date in the LEAD_DAYS up to event_date alerts.
"""

from __future__ import annotations

import math

import numpy as np

from watchtower.detectors.v0 import BEFORE_DAYS, RECENT_DAYS
from watchtower.suites.factory import LEAD_DAYS, Series

WARMUP_DAYS = RECENT_DAYS + BEFORE_DAYS


MIN_HISTORY = 20  # PROPOSED: past scores a site needs before its own history can judge a new one


def own_history_rank(sc: np.ndarray) -> np.ndarray:
    """Conformal-style score: how unusual each value is against the SAME site's earlier values.

    p = (1 + number of earlier scores >= this one) / (number of earlier scores + 1); returned as
    -log10(p), so bigger = more unusual. Uses the past only. A site that is always noisy stops
    looking alarming; a site that is normally calm does not need a big move to stand out.
    (Idea: conformal anomaly scores read as false-alarm rates, e.g. Martinez Gil et al., ICLR 2026.)
    """
    out = np.full(len(sc), np.nan)
    for i in range(MIN_HISTORY, len(sc)):
        past = sc[:i][np.isfinite(sc[:i])]
        if np.isfinite(sc[i]) and len(past) >= MIN_HISTORY:
            out[i] = -np.log10((1 + np.sum(past >= sc[i])) / (len(past) + 1))
    return out


def scores(s: Series, fn) -> tuple[np.ndarray, np.ndarray]:
    """fn is a detector, or (detector, transform) where the transform sees the site's whole score history."""
    fn, post = fn if isinstance(fn, tuple) else (fn, None)
    t = (s.dates - s.dates[0]).astype(float)
    warm = t >= WARMUP_DAYS
    d, sc = s.dates[warm], np.array([fn(t[: i + 1], s.mm[: i + 1]) for i in np.nonzero(warm)[0]])
    if post is not None:
        sc = post(sc)
    ok = d >= s.eval_from if s.eval_from is not None else np.ones(len(d), bool)
    return d[ok], sc[ok]


def quiet_alarms(d, sc, until, thr) -> tuple[int, float]:
    m = d <= until
    on = np.nan_to_num(sc[m], nan=-np.inf) >= thr
    alarms = int(on[0]) + int(np.sum(on[1:] & ~on[:-1])) if len(on) else 0
    years = float((d[m][-1] - d[m][0]).astype(float) / 365.25) if m.sum() > 1 else 0.0
    return alarms, years


def hit(d, sc, event, thr, delay_days: float = 0.0) -> tuple[bool, float | None]:
    """delay_days (build-order step 4): an alert counts only if its data was out before the event (pass date plus the
    registered delay), and lead time runs from when it was out. 0 keeps the rule of the tests already run."""
    m = (d <= event) & (d > event - np.timedelta64(LEAD_DAYS, "D"))
    lag = np.timedelta64(int(math.ceil(delay_days)), "D")
    if delay_days:
        m &= (d + lag) <= event
    a = np.nan_to_num(sc[m], nan=-np.inf) >= thr
    if not a.any():
        return False, None
    return True, float((event - (d[m][a][0] + lag)).astype(float))


def calibrate(scored: list[tuple[Series, np.ndarray, np.ndarray]], budget_per_site_year: float) -> float:
    """Lowest threshold whose false alarms per site-year on the given quiet time meet the budget."""
    vals = np.unique(np.concatenate([sc[np.isfinite(sc)] for _, _, sc in scored if len(sc)] or [np.array([0.0])]))
    for thr in np.concatenate([np.quantile(vals, np.linspace(0, 1, 400)), [np.inf]]):
        a = y = 0.0
        for s, d, sc in scored:
            if s.quiet_until is None or s.kind == "synthetic":
                continue
            n, yy = quiet_alarms(d, sc, s.quiet_until, thr)
            a, y = a + n, y + yy
        if y and a / y <= budget_per_site_year:
            return float(thr)
    return float("inf")


def calibrate_exact(scored, budget_per_site_year: float) -> tuple[float, float]:
    """For NEW work: the lowest score value that meets the budget, and the rate it achieved. calibrate() above looks at 400
    steps only and can land far stricter than the budget (audit 24 Dec 2026, F2); it stays so that old tests reproduce."""
    quiet = [(s, d, sc) for s, d, sc in scored if s.quiet_until is not None and s.kind != "synthetic"]
    vals = np.unique(np.concatenate([sc[np.isfinite(sc)] for _, _, sc in scored if len(sc)] or [np.array([])]))

    def rate(thr):
        n = [quiet_alarms(d, sc, s.quiet_until, thr) for s, d, sc in quiet]
        y = sum(b for _, b in n)
        return sum(a for a, _ in n) / y if y else math.inf
    lo, hi = 0, len(vals)
    while lo < hi:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if rate(vals[mid]) <= budget_per_site_year else (mid + 1, hi)
    thr = float(vals[lo]) if lo < len(vals) else math.inf
    return thr, rate(thr)


def score_set(scored, thr: float, delay_days: float = 0.0) -> dict:
    out = {"event": {"suites": 0, "hits": 0, "lead_days": []}, "synthetic": {}, "quiet": {"alarms": 0, "site_years": 0.0}}
    for s, d, sc in scored:
        if s.quiet_until is not None and s.kind != "synthetic":
            n, y = quiet_alarms(d, sc, s.quiet_until, thr)
            out["quiet"]["alarms"] += n
            out["quiet"]["site_years"] += y
        if s.kind == "event":
            h, lead = hit(d, sc, s.event_date, thr, delay_days)
            out["event"]["suites"] += 1
            out["event"]["hits"] += int(h)
            if lead is not None:
                out["event"]["lead_days"].append(lead)
        elif s.kind == "synthetic":
            k = str(s.meta["added_mm"])
            r = out["synthetic"].setdefault(k, {"suites": 0, "hits": 0})
            r["suites"] += 1
            r["hits"] += int(hit(d, sc, s.dates[-1], thr)[0])
    q = out["quiet"]
    q["alarms_per_site_year"] = q["alarms"] / q["site_years"] if q["site_years"] else None
    q["site_years"] = round(q["site_years"], 2)
    e = out["event"]
    e["median_lead_days"] = float(np.median(e.pop("lead_days"))) if e["hits"] else None
    return out
