"""Slow-mover sites from the USGS West Coast inventory (doi:10.5066/P9OY7FZK), and their fixed split.

Split `slow-v1`, fixed 20 Dec 2026 before any radar at these sites was read: a site is held out when the first hex digit
of sha256("slow-v1:" + name) is odd. Rock glaciers (flag 4) and records with no outline are left out of both halves.
The held-out half is not read, measured or charted until a registered test names it.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

SPLIT = "slow-v1"
CONTEXT = Path("context") / "usgs_slow_landslides.csv"


def held_out(name: str) -> bool:
    return int(hashlib.sha256(f"{SPLIT}:{name}".encode()).hexdigest()[0], 16) % 2 == 1


def sites(data_dir: Path, half: str = "train") -> pd.DataFrame:
    """half: 'train' or 'heldout'. Columns name, lat, lon, area_m2, seen_by."""
    if half not in ("train", "heldout"):
        raise ValueError(half)
    df = pd.read_csv(data_dir / CONTEXT)
    df = df[(df.flag != 4) & df.lat.notna()].copy()
    df["half"] = ["heldout" if held_out(n) else "train" for n in df.name]
    return df[df.half == half][["name", "lat", "lon", "area_m2", "seen_by"]].reset_index(drop=True)
