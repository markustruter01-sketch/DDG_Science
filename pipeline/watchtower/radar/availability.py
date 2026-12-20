"""When each radar product became available: NASA's generation time per (frame, pass date), from the files already read.

Caveat (stated wherever this is used): only the LATEST version of each product is read, so its generation time is the
latest time it was (re)made. For the forward era (recent passes) that is close to first availability; for old passes
NASA reprocessed in bulk, it is not. Back-tests therefore use a measured delay (watchtower.lab.delay), not these times.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

STORES = ("radar/opera_disp_s1", "radar/opera_disp_sites", "radar/tiles", "radar/slow")
FMT = "%Y%m%dT%H%M%SZ"


def product_times(data_dir: Path) -> pd.DataFrame:
    """One row per product: frame, reference, secondary (pass time), generated (NASA time), version. Deduplicated."""
    parts = []
    for st in STORES:
        for c in sorted((data_dir / st).glob("F*.csv.gz")):
            head = pd.read_csv(c, nrows=0).columns
            if "generated" not in head:
                continue
            m = pd.read_csv(c, usecols=["frame", "reference", "secondary", "generated", "version"], dtype=str)
            parts.append(m.drop_duplicates())
    if not parts:
        return pd.DataFrame(columns=["frame", "reference", "secondary", "generated", "version", "pass_time", "generated_time"])
    df = pd.concat(parts).drop_duplicates(["frame", "reference", "secondary"], keep="last")
    df["frame"] = df["frame"].astype(int)
    df["pass_time"] = pd.to_datetime(df["secondary"], format=FMT, utc=True)
    df["generated_time"] = pd.to_datetime(df["generated"], format=FMT, utc=True, errors="coerce")
    return df.reset_index(drop=True)


def lookup(times: pd.DataFrame) -> dict[tuple[int, str], str]:
    """(frame, pass day YYYY-MM-DD) -> latest generation time (ISO, UTC) of any product with that pass. Latest = safe side."""
    if times.empty:
        return {}
    t = times.dropna(subset=["generated_time"]).assign(day=lambda x: x.pass_time.dt.strftime("%Y-%m-%d"))
    g = t.groupby(["frame", "day"]).generated_time.max()
    return {(int(f), d): v.strftime("%Y-%m-%dT%H:%M:%SZ") for (f, d), v in g.items()}
