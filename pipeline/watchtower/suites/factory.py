"""Suite factory (handoff 3.5). Turns published radar rows into scored series with a known answer.

Every series here is a DIFFERENCE, never one point alone, because NASA's reference point moves:
- event sites: site minus the median of its four-point ring (local background);
- GPS-station sites (quiet only): station minus its nearest station in the same frame.

Three kinds, always counted apart (handoff D3):
- event: the run-up to a real Grade A event; the answer is "alert in the LEAD_DAYS before it".
- quiet: stretches with no labelled event in the following QUIET_GAP_DAYS; any alert is false.
- synthetic: a quiet stretch with an acceleration added at a known date and size.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.radar.disp import station_series
from watchtower.suites.split import TIME_CUT, held_out, held_out_cell

LEAD_DAYS = 90         # PROPOSED: a warning counts if it comes within 90 days before the event
QUIET_GAP_DAYS = 365   # PROPOSED: quiet time ends a year before a labelled event at the site
MIN_EPOCHS = 20        # PROPOSED: a series needs this many dated values to be scored
SYNTH_MM = (5, 10, 20, 40)   # PROPOSED: added movement over the last SYNTH_DAYS of a stretch
SYNTH_DAYS = 120


@dataclass
class Series:
    site: str
    kind: str            # "event" | "quiet" | "synthetic"
    hazard: str
    lat: float
    lon: float
    frame: int
    dates: np.ndarray    # datetime64[D]
    mm: np.ndarray
    event_date: np.datetime64 | None = None    # event: the event; synthetic: when the added signal starts
    quiet_until: np.datetime64 | None = None   # last date that counts as quiet time
    meta: dict = field(default_factory=dict)
    eval_from: np.datetime64 | None = None     # held-out quiet part: earlier dates are input only, never scored
    segment: np.ndarray | None = None          # segment ids when built with chain="segments": offsets between segments unknown

    @property
    def held_out(self) -> bool:
        end = self.event_date if self.event_date is not None else self.dates[-1]
        return held_out(self.lat, self.lon, str(end)[:10])


def _chain(rows: pd.DataFrame) -> pd.DataFrame:
    s = station_series(rows)
    return s.pivot_table(index="date", columns="sta", values="los_m", aggfunc="first")


def event_series(data_dir: Path) -> list[Series]:
    base = data_dir / "radar" / "opera_disp_sites"
    if not (base / "progress.json").exists():
        return []
    prog = json.loads((base / "progress.json").read_text())
    out = []
    for f in sorted(base.glob("F*.csv.gz")):
        frame = int(f.stem[1:].split(".")[0])
        rows = pd.read_csv(f, dtype={"sta": str, "reference": str, "secondary": str})
        rows["site"] = rows.sta.str.split("~").str[0]
        for site, g in rows.groupby("site"):
            info = prog["sites"].get(site)
            if not info:
                continue
            w = _chain(g)
            ring = [c for c in w.columns if "~" in c]
            if site not in w or len(ring) < 3:
                continue
            diff = (w[site] - w[ring].median(axis=1, skipna=False)) * 1000
            diff = diff.dropna()
            if len(diff) < MIN_EPOCHS:
                continue
            ev = np.datetime64(info["date"])
            out.append(Series(site, "event", info["hazard"], info["lat"], info["lon"], frame,
                              diff.index.values.astype("datetime64[D]"), diff.values, event_date=ev,
                              quiet_until=ev - np.timedelta64(QUIET_GAP_DAYS, "D"), meta={"type": info["type"]}))
    return out


def gps_site_series(data_dir: Path) -> list[Series]:
    """Quiet series: each pilot GPS station minus its nearest station in the frame."""
    base = data_dir / "radar" / "opera_disp_s1"
    if not (base / "progress.json").exists():
        return []
    prog = json.loads((base / "progress.json").read_text())
    out = []
    for f, fp in prog["frames"].items():
        p = base / f"F{f}.csv.gz"
        if not p.exists():
            continue
        w = _chain(pd.read_csv(p, dtype={"sta": str, "reference": str, "secondary": str}))
        st = {s: (lo, la) for s, lo, la in fp["stations"] if s in w}
        for s, (lo, la) in st.items():
            k = math.cos(math.radians(la))
            near = min((o for o in st if o != s), key=lambda o: ((st[o][0] - lo) * k) ** 2 + (st[o][1] - la) ** 2, default=None)
            if near is None:
                continue
            d = ((w[s] - w[near]) * 1000).dropna()
            if len(d) >= MIN_EPOCHS:
                out.append(Series(f"gps-{s}-minus-{near}", "quiet", "none", la, lo, int(f),
                                  d.index.values.astype("datetime64[D]"), d.values, quiet_until=d.index.values[-1].astype("datetime64[D]")))
    return out


def synthetic(quiet: list[Series], seed: int = 0, sizes: tuple = SYNTH_MM) -> list[Series]:
    """Add t^2 acceleration over the last SYNTH_DAYS of each quiet stretch, at each size in SYNTH_MM."""
    out = []
    for q in quiet:
        qd = q.dates[q.dates <= q.quiet_until]
        if len(qd) < MIN_EPOCHS:
            continue
        end = qd[-1]
        t0 = end - np.timedelta64(SYNTH_DAYS, "D")
        keep = q.dates <= end
        d, v = q.dates[keep], q.mm[keep].astype(float).copy()
        frac = np.clip((d - t0).astype(float) / SYNTH_DAYS, 0, None)
        for mm in sizes:
            out.append(Series(f"{q.site}+{mm}mm", "synthetic", q.hazard, q.lat, q.lon, q.frame, d, v + mm * frac ** 2,
                              event_date=t0, quiet_until=t0, meta={"added_mm": mm, "from": q.site}, eval_from=q.eval_from))
    return out


def all_series(data_dir: Path) -> list[Series]:
    """Real series only (event sites and quiet GPS pairs). Synthetic suites are made per split in suites()."""
    return event_series(data_dir) + gps_site_series(data_dir)


def suites(data_dir: Path) -> tuple[list[Series], list[Series]]:
    """(training, held_out), each with its own synthetic suites made from its own quiet time."""
    train, held = split(all_series(data_dir))
    return train + synthetic(train), held + synthetic(held)


def split(series: list[Series]) -> tuple[list[Series], list[Series]]:
    """Training and held-out parts (watchtower.suites.split). A quiet stretch that crosses the time cut is
    cut in two: dates before it are training; the held-out part scores only dates from the cut on
    (earlier dates are the detector's input history, nothing is fitted on them)."""
    from dataclasses import replace

    cut = np.datetime64(TIME_CUT)
    train, held = [], []
    for s in series:
        if held_out_cell(s.lat, s.lon):
            held.append(s)
        elif s.kind == "event":
            (held if s.held_out else train).append(s)
        else:
            if s.dates[0] < cut:
                m = s.dates < cut
                train.append(replace(s, dates=s.dates[m], mm=s.mm[m], quiet_until=min(s.quiet_until, s.dates[m][-1])))
            if s.dates[-1] >= cut:
                held.append(replace(s, eval_from=cut))
    return train, held
