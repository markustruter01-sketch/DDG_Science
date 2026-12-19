"""Lock the first held-out detector test before any held-out suite has been scored. Run once."""

import sys

sys.path.insert(0, "pipeline")
from watchtower.detectors.registered import IDEA, REG_DIR  # noqa: E402
from watchtower.experiments.registry import register  # noqa: E402

reg = register(REG_DIR, {
    "id": "p3-speed-change-v0-heldout-v1",
    "idea": IDEA,
    "hazard": "landslide (slow-capable types) and volcano, pooled; per-hazard figures reported, not judged",
    "detector_version": "speed_change/v0",
    "thresholds": {
        "budget_false_alarms_per_site_year": 0.01,
        "detectors": ["speed_change/v0", "recent_speed/baseline", "always_quiet/baseline"],
        "baseline": "recent_speed/baseline",
        "max_held_out_false_alarms_per_site_year": 0.02,
        "min_event_suites": 20,
        "lead_days": 90, "recent_days": 90, "before_days": 270,
    },
    "suite_set": "Event suites: Grade A USGS landslides of slow-capable type and Smithsonian eruptions since 2017-07-01 inside "
                 "OPERA DISP-S1 coverage, site minus four-point ring. Quiet: the same sites more than a year before their event, "
                 "plus pilot GPS-station pairs. Synthetic: quiet stretches with 5/10/20/40 mm added over 120 days.",
    "held_out_split": "heldout-v1 (experiments/splits/heldout-v1.json): window ends on or after 2021-07-01, or one-degree cell "
                      "in the hashed fifth. Thresholds come from training suites only.",
    "primary_measure": "Share of held-out real events with an alert in the 90 days before the event, at the threshold that "
                       "meets 0.01 false alarms per site-year on training quiet time",
    "pass_bar": "PASS if held-out false alarms are at most 0.02 per site-year AND speed_change/v0 catches more held-out real "
                "events than the recent-speed baseline. Fewer than 20 held-out events = INSUFFICIENT. Otherwise FAIL.",
    "description": "Budget chosen by the owner's default (1 false alarm per 100 site-years, 19 Dec 2026). The procedure, not a "
                   "number, is locked: thresholds are computed from training suites when all event-site radar is read, then "
                   "applied once to held-out suites. Event, quiet and synthetic results are reported separately.",
})
print(reg["spec_hash"], reg["locked_at"])
