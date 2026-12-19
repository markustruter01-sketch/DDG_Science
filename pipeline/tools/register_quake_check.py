"""Lock the known-earthquake check (programme item SC) before any radar is read for it. Run once."""

import sys

sys.path.insert(0, "pipeline")
from watchtower.accuracy.quake import REG_DIR  # noqa: E402
from watchtower.experiments.registry import register  # noqa: E402

reg = register(REG_DIR, {
    "id": "sc-ridgecrest-2019-v1",
    "idea": "known-earthquake-check",
    "hazard": "none (measurement accuracy of the radar input for a sudden ground shift)",
    "detector_version": "quake_check/1",
    "thresholds": {
        "events": ["ci38443183", "ci38457511"],
        "window_days": 36, "station_radius_km": 150, "pair_min_km": 0.1,
        "min_gps_pair_offset_mm": 10, "min_pairs": 20,
        "max_median_abs_residual_mm": 10, "slope_range": [0.8, 1.2],
        "min_good_dates_each_side": 2, "min_gps_days_each_side": 20,
    },
    "suite_set": "The July 2019 Ridgecrest earthquakes as listed in our loaded USGS catalogue (M6.4 ci38443183 on 2019-07-04 17:33 UTC, "
                 "M7.1 ci38457511 on 2019-07-06 03:19 UTC). Every NASA OPERA DISP-S1 frame that covers the M7.1 epicentre. Every "
                 "Nevada Geodetic Lab station that passed our checks, lies within 150 km of the M7.1 epicentre and inside the frame.",
    "held_out_split": "Not a detector test: nothing is fitted or tuned. Rules locked before any radar for this check was read.",
    "primary_measure": "Median absolute difference between radar and GPS in the earthquake ground shift, for station pairs in the same frame, "
                       "along the radar's line of sight, using pairs whose GPS shift difference is at least 10 mm",
    "pass_bar": "PASS if at least 20 qualifying pairs, the median absolute difference is 10 mm or less, AND the least-squares slope of radar "
                "against GPS is between 0.8 and 1.2. Fewer than 20 pairs = INSUFFICIENT. Otherwise FAIL. The 10 mm and slope bounds are "
                "Claude's choices (PROPOSED), not a NASA requirement.",
    "description": "Shift = median of values in the 36 days after the M7.1 minus the median in the 36 days before the M6.4. Radar: 3x3 "
                   "good-pixel median minus the solid-earth-tide layer, chained across ministacks with the join check; a station with "
                   "fewer than 2 good dates on either side, or a broken chain, is excluded and counted. GPS: daily east/north/up "
                   "projected on the station pixel's look vector; fewer than 20 days on either side excludes the station. Pair "
                   "differences cancel NASA's reference point. Pairs share stations, so they are not independent.",
})
print(reg["spec_hash"], reg["locked_at"])
