"""Lock the forward forecast league's rules before its first forecast. Run once."""

import sys

sys.path.insert(0, "pipeline")
from watchtower.experiments.registry import register  # noqa: E402
from watchtower.forecast.league import HORIZONS, LEAGUE, TRUTH_DAYS  # noqa: E402
from watchtower.accuracy.quake import REG_DIR  # noqa: E402

reg = register(REG_DIR, {
    "id": LEAGUE,
    "idea": "forward-forecast-league",
    "hazard": "none (predictability of ground movement)",
    "detector_version": "forecast_league/1",
    "thresholds": {"horizons_days": list(HORIZONS), "truth_window_days": TRUTH_DAYS, "models": ["nothing_changes", "same_speed_continues"],
                   "min_scored_before_any_claim": 100, "paired_comparison": "sign test against nothing_changes on the same forecasts"},
    "suite_set": "Pilot GPS-station sites on NASA OPERA DISP-S1 frames 16942, 16943, 18902, 38501. Quantity: station minus the frame's "
                 "median on each date, chained line of sight, mm.",
    "held_out_split": "Forward only: every forecast is chained into ledger/forecasts.jsonl, with a daily digest, before the radar for its "
                      "target date is published. Note: radar arrives 1-2 months late, so a 30-day forecast's target date may already be "
                      "in the past on the calendar when it is written; it is still before the data exists.",
    "primary_measure": "Median absolute error per model and horizon, against the median of radar values within 9 days of the target date",
    "pass_bar": "None: a league, not a test. A model is said to beat 'nothing changes' at a horizon only after at least 100 scored "
                "forecasts there, with lower median error AND a paired sign test p < 0.05. New models join only by their own "
                "registration, before their first forecast. If NASA reprocesses a product, both forecast and truth use the new values.",
    "description": "Season 1 entrants are the two dumb baselines from the batch-1 hindcast. InFORM joins when its weights are published "
                   "and its overlap with our data is checked. Detector-style models join as they are built.",
})
print(reg["spec_hash"], reg["locked_at"])
