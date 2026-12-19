"""The held-out split (handoff D6): by region and by time, fixed before any detector was run.

A suite is HELD OUT, and never used for tuning, if either:
- its window ends on or after TIME_CUT, or
- its 1-degree cell (floor of lat and lon) is in the held-out cell set: the first byte of
  sha256("<lat_floor>,<lon_floor>") modulo 5 equals 0 (about one cell in five).
Many radar points on one slope fall in one cell, so a site never straddles the split.
Locked in experiments/splits/heldout-v1.json; changing anything here is a new split with a new id.
"""

from __future__ import annotations

import hashlib
import math

SPLIT_ID = "heldout-v1"
TIME_CUT = "2021-07-01"
CELL_MOD = 5


def cell(lat: float, lon: float) -> str:
    return f"{math.floor(lat)},{math.floor(lon)}"


def held_out_cell(lat: float, lon: float) -> bool:
    return hashlib.sha256(cell(lat, lon).encode()).digest()[0] % CELL_MOD == 0


def held_out(lat: float, lon: float, window_end: str) -> bool:
    """window_end as YYYY-MM-DD."""
    return window_end[:10] >= TIME_CUT or held_out_cell(lat, lon)
