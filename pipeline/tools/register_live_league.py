"""Lock the live league's rules before its first forecast. Run once."""

import sys

sys.path.insert(0, "pipeline")
from watchtower.accuracy.slow_sight import REG_DIR  # noqa: E402
from watchtower.experiments.registry import register  # noqa: E402
from watchtower.forecast import live_league as V  # noqa: E402

reg = register(REG_DIR, {
    "id": V.LEAGUE,
    "idea": "forward-forecast-league",
    "hazard": "none (predictability of ground movement)",
    "detector_version": "live_league/1",
    "thresholds": {"horizons_days": list(V.HORIZONS), "truth_window_days": V.TRUTH_DAYS, "min_dates_on_the_current_piece": V.MIN_DATES,
                   "models": V.ENTRANTS, "failure_shape_level": 8.2334,
                   "min_scored_before_any_claim": 100, "min_frames_before_any_claim": 20,
                   "judging_dates": ["2027-04-01", "2027-07-01", "2027-10-01", "2028-01-01"], "p_needed": 0.0004},
    "suite_set": "The 7.7 km blocks of the training half of slow-v1 (split slow-v1), in each block the slide's own cell and one ordinary "
                 "cell at least 1 km from every mapped slide. NASA OPERA DISP-S1, passes newer than the last pass frozen for slow-sight-v1. "
                 "Held-out slides are not read.",
    "held_out_split": "Forward only: each line is chained into ledger/live-forecasts.jsonl, with a daily digest, when a new pass is read "
                      "and before we have read any later pass. Some passes arrive in a batch: then only the newest date is forecast from. "
                      "NASA's listing delay is 1-3 days on some frames and weeks on others, so a target date can be past on the "
                      "calendar when written; its radar has not been read.",
    "primary_measure": "Typical miss (median absolute error) of the forecast CHANGE since the origin date, against the median radar value "
                       "within 6 days of the target, on the same unbroken piece of the chain. Checks lost to a broken chain are counted.",
    "pass_bar": "A model beats 'nothing changes' at a horizon only if, on a judging date, it has 100 scored forecasts over 20 frames and "
                "wins more frames than it loses with a two-sided sign test p < 0.0004 (one vote per frame, its mean gain; 0.05 shared over "
                "7 challengers x 4 horizons x 4 judging dates). Between judging dates the table is a standing, not a claim.",
    "description": "Seven ideas (last value; last year's speed; Theil-Sen median slope over two years; damped trend halving every 90 days; "
                   "trend plus yearly wave; Sugihara look-alikes; a 60-node echo-state reservoir) and the crowd, their median. Practice on "
                   "already-opened history came first (results/experiments/forecast_practice_v1.json). Each line also stores the "
                   "failure-shape filter's score; 8.2334 is its alarm level at 0.01 false alarms per site-year on ordinary training "
                   "ground (detector_league_v1). Those alarms are a log only: no claim, no public alert. No independent review: Fable "
                   "was unavailable, Opus wrote and checked it.",
})
print(reg["spec_hash"], reg["locked_at"])
