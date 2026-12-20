"""Noise budgets for registered detector tests (build-order step 4, audit findings D and G).

A win must exceed the uncertainty: if two methods catch events at the same true rate, how far apart can their catch
counts land by chance? A new detector must beat the baseline by more than that. Written into the registration before
the test runs (thresholds.noise_budget), from training data only.
"""

from __future__ import annotations

import math

import numpy as np


def catch_margin(n_events: int, p_base: float, draws: int = 20000, seed: int = 11, q: float = 0.975) -> int:
    """Two methods with the same true catch rate p on n events: the q-quantile of (hits_a - hits_b)."""
    if n_events <= 0:
        return 0
    rng = np.random.default_rng(seed)
    p = min(max(p_base, 0.0), 1.0)
    d = rng.binomial(n_events, p, draws) - rng.binomial(n_events, p, draws)
    return int(np.quantile(d, q))


def poisson_upper(k: int, q: float = 0.975) -> float:
    """Exact upper bound on a Poisson mean after k counts (one-sided q), by bisection on the CDF."""
    def cdf(mu):
        term = total = math.exp(-mu)
        for i in range(1, k + 1):
            term *= mu / i
            total += term
        return total
    lo, hi = 0.0, max(10.0, 10.0 * (k + 1))
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cdf(mid) > 1 - q else (lo, mid)
    return hi


def false_alarm_upper(alarms: int, site_years: float) -> float | None:
    return poisson_upper(int(alarms)) / site_years if site_years else None


def budget(n_held_out_events: int, train_baseline_rate: float, source: str) -> dict:
    """The block a detector registration carries."""
    return {"catch_margin_events": catch_margin(n_held_out_events, train_baseline_rate), "n_events": int(n_held_out_events),
            "baseline_rate_from_training": round(float(train_baseline_rate), 4), "source": source,
            "rule": "PASS also needs detector hits minus baseline hits > catch_margin_events"}
