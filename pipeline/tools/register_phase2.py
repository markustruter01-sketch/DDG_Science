"""Lock the Phase 2 radar-vs-GPS checks before any radar result exists. Run once; a rerun is refused."""

import sys

sys.path.insert(0, "pipeline")
from watchtower.accuracy.radar_gps import IDEA, REG_DIR, VERSION  # noqa: E402
from watchtower.experiments.registry import register  # noqa: E402

COMMON = {
    "idea": IDEA,
    "hazard": "all (measurement accuracy of the radar input)",
    "detector_version": VERSION,
    "frames": [16942, 16943, 18902, 38501],
    "suite_set": "OPERA DISP-S1 frames 16942, 16943, 18902, 38501 (four frames over GPS P311, two each way); "
                 "Nevada Geodetic Lab IGS20 GPS stations fixed by the loader in progress.json before any result",
    "held_out_split": "No model is fitted or tuned on this data. The windows below were fixed before any result existed.",
    "primary_measure": "Share of station pairs (same frame, 0.1-50 km apart) whose radar and GPS relative "
                       "line-of-sight velocities differ by 5 mm/yr or less",
    "pass_bar": "PASS if at least 80% of pooled pairs are within 5 mm/yr (NASA's DISP-S1 requirement); "
                "fewer than 20 pairs = INSUFFICIENT, not a pass or a fail. Per-frame figures are reported, not judged.",
    "description": "Radar: 3x3 good-pixel median minus the product's solid-earth-tide layer, chained across "
                   "ministacks, least-squares slope. Ionospheric layer not applied (not read). GPS: daily ENU "
                   "projected on the station pixel's look vector, least-squares slope. No seasonal or step terms. "
                   "Stations excluded and counted when: no look vector, layover/shadow at the pixel, radar epochs "
                   "below 60% of products in the window (masking or a chain break), or fewer than 1000 GPS days.",
}
TH = {"pair_km": [0.1, 50], "residual_mm_yr": 5, "pass_fraction": 0.8, "min_pairs": 20,
      "min_radar_epoch_fraction": 0.6, "min_gps_days": 1000}

for rid, window in (("p2-radar-gps-2017-2020", ["2017-01-01", "2020-12-31"]),
                    ("p2-radar-gps-2022-2026", ["2022-07-01", "2026-06-30"])):
    reg = register(REG_DIR, {**COMMON, "id": rid, "thresholds": {**TH, "window": window}})
    print(rid, reg["spec_hash"], reg["locked_at"])
