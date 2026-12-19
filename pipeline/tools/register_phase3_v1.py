"""Lock the second detector test (a new idea, not a tweak of v0). Run once."""

import sys

sys.path.insert(0, "pipeline")
from watchtower.detectors.registered import REG_DIR  # noqa: E402
from watchtower.experiments.registry import register  # noqa: E402

reg = register(REG_DIR, {
    "id": "p3-block-background-v1-heldout-v1",
    "idea": "block-background-precursor",
    "hazard": "landslide (slow-capable types) and volcano, pooled",
    "detector_version": "speed_change/v0",
    "thresholds": {
        "recipe": "tiles", "inner_cells": 0, "count_events_by": "site",
        "budget_false_alarms_per_site_year": 0.01,
        "detectors": ["speed_change/v0", "recent_speed/baseline", "always_quiet/baseline"],
        "baseline": "recent_speed/baseline",
        "max_held_out_false_alarms_per_site_year": 0.02,
        "min_event_suites": 20, "lead_days": 90,
    },
    "suite_set": "Cube v2 tiles: each site's 480 m cell minus the median of cells more than two cells away in its 7.7 km block "
                 "(at least 20 background cells), displacement layer, chained. Same Grade A event sites and pilot GPS-station "
                 "sites as the first test; synthetic 5/10/20/40 mm over 120 days.",
    "held_out_split": "heldout-v1. This is the SECOND test run on this held-out set (the first was p3-speed-change-v0-heldout-v1).",
    "primary_measure": "Share of held-out real events (counted once per site) with an alert in the 90 days before the event, at the "
                       "threshold meeting 0.01 false alarms per site-year on training quiet time",
    "pass_bar": "PASS if held-out false alarms are at most 0.02 per site-year AND more held-out real events are caught than by the "
                "recent-speed baseline on the same tiles. Fewer than 20 held-out events = INSUFFICIENT. Otherwise FAIL.",
    "description": "What is new is the series, not the rule: a background from about 200 cells instead of four ring points. "
                   "Candidate set declared and explored on TRAINING suites only on 20 Dec 2026: site = own cell or 3x3 cells; rule = "
                   "speed change or trend departure (4 candidates). Chosen by the pre-stated criterion, share of training planted "
                   "40 mm signals caught: own cell + speed change 113 of 255 (others 23/255, 133/317, 78/317). On training real events "
                   "it caught 3 of 161 sites, so a low held-out catch rate is expected; the test is run to put the number on the record.",
})
print(reg["spec_hash"], reg["locked_at"])
