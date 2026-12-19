# Day zero — 19 December 2026

The first registered detector test of DDG Kestrel. Recorded here at the owner's request, as the
starting line every later result is measured from. Every number below is read from the stored
result file `results/p3-speed-change-v0-heldout-v1.json` on the `data` branch; the live copy of
this record is `results/track.json`, built by code from the result files.

| | |
|---|---|
| Test | `p3-speed-change-v0-heldout-v1` (rules locked 19 Dec 2026 01:48 UTC, before any held-out data was scored) |
| Detector | `speed_change/v0`: is the last 90 days' speed different from the 270 days before? |
| Real events it had never seen | 45 (39 landslides, 6 eruptions) |
| **Real events caught** | **0 of 45** (95% range 0–7.9%) |
| Baseline (recent speed only) | 0 of 45 |
| False alarms on held-out quiet time | 10 in 556.2 site-years = 0.018 per site-year (budget 0.01, ceiling 0.02) |
| Planted signals caught | 42 of 134 at 40 mm; 7 at 20 mm; 2 at 10 mm; 1 at 5 mm |
| Verdict | **FAIL** (the bar was: catch more real events than the baseline) |
| Variants tried on this idea | 1 |

Disclosed flaw: the test's "data complete" check counted two failed file reads (of about 8,300)
as done. The test stands as run. The check was fixed afterwards.

What the same day's measurements say about why (exploratory): date-to-date scatter of about 13 mm;
half of planted signals are caught only at 80 mm over 120 days; when caught, the flag comes a
median 96 days after the true start, which is longer than the 90-day warning window.

Rule from here: no tweaking this detector until it passes. Each new detector is a new registered
idea, tested once, and added to the track record below this one.
