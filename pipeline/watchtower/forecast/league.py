"""Forward forecast league (programme item S7): how predictable is the ground, scored prospectively.

Rules: experiments/registered/forecast-league-v1.json. Each time a pilot radar frame gets a new
radar date, every model forecasts every pilot GPS-station site at fixed horizons. Forecasts are
chained into ledger/forecasts.jsonl BEFORE the radar for their target dates is published, so they
cannot be fitted to the answer. They are scored later against what the radar then shows.

Quantity forecast: the station's chained line-of-sight value minus the median of all the frame's
stations on that date, in mm (watchtower.lab.batch1.relative). Removes NASA's moving reference.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.ledger import chain
from watchtower.lab.batch1 import _frames, relative

LEAGUE = "forecast-league-v1"
HORIZONS = (30, 90, 180, 365)
TRUTH_DAYS = 9
CHAIN = Path("ledger") / "forecasts.jsonl"
DIGESTS = Path("ledger") / "forecast-digests"
OUT = Path("results") / "forecast-league.json"
REQUIRED = ("league", "frame", "site", "model", "origin", "target", "horizon_days", "value_mm")


def nothing_changes(days: np.ndarray, v: np.ndarray, h: float) -> float | None:
    last = v[np.isfinite(v)][-3:]
    return float(np.median(last)) if len(last) == 3 else None


def same_speed(days: np.ndarray, v: np.ndarray, h: float) -> float | None:
    m = np.isfinite(v) & (days > days[-1] - 365.25)
    if m.sum() < 10:
        return None
    a, b = np.polyfit(days[m], v[m], 1)
    return float(a * (days[-1] + h) + b)


MODELS = {"nothing_changes": nothing_changes, "same_speed_continues": same_speed}


def _entries(data_dir: Path) -> list[dict]:
    p = data_dir / CHAIN
    return [json.loads(ln) for ln in p.read_text().splitlines() if ln.strip()] if p.exists() else []


def _relative_frames(data_dir: Path) -> dict[int, pd.DataFrame]:
    return {f: relative(rows) for f, _, rows in _frames(data_dir)}


def issue(data_dir: Path) -> int:
    done = {(e["payload"]["frame"], e["payload"]["origin"]) for e in _entries(data_dir)}
    new = []
    for f, r in _relative_frames(data_dir).items():
        if r.empty:
            continue
        origin = r.index[-1]
        o = origin.strftime("%Y-%m-%d")
        if (f, o) in done:
            continue
        days = (r.index - r.index[0]).days.to_numpy(float)
        for sta in r.columns:
            v = r[sta].to_numpy(float)
            if not np.isfinite(v[-1]):
                continue
            for name, fn in MODELS.items():
                for h in HORIZONS:
                    val = fn(days, v, h)
                    if val is None:
                        continue
                    new.append({"league": LEAGUE, "frame": int(f), "site": sta, "model": name, "origin": o,
                                "target": (origin + pd.Timedelta(days=h)).strftime("%Y-%m-%d"), "horizon_days": h,
                                "value_mm": round(val, 2), "basis": "station minus frame median, chained LOS, mm"})
    if new:
        chain.append_many(data_dir / CHAIN, new, REQUIRED)
        chain.write_digest(data_dir / CHAIN, data_dir / DIGESTS)
    return len(new)


def score(data_dir: Path) -> dict:
    entries = _entries(data_dir)
    rel = _relative_frames(data_dir)
    errs: dict[tuple, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    scored = 0
    pending_targets = []
    for e in entries:
        p = e["payload"]
        r = rel.get(p["frame"])
        tgt = pd.Timestamp(p["target"])
        if r is None or r.empty or p["site"] not in r or r.index[-1] < tgt + pd.Timedelta(days=TRUTH_DAYS):
            pending_targets.append(p["target"])
            continue
        win = r[p["site"]][(r.index >= tgt - pd.Timedelta(days=TRUTH_DAYS)) & (r.index <= tgt + pd.Timedelta(days=TRUTH_DAYS))]
        win = win[np.isfinite(win)]
        if win.empty:
            continue
        errs[(p["horizon_days"], p["frame"], p["site"], p["origin"])][p["model"]] = abs(p["value_mm"] - float(win.median()))
        scored += 1
    table = []
    for h in HORIZONS:
        rows = {k: v for k, v in errs.items() if k[0] == h}
        for m in MODELS:
            e = [v[m] for v in rows.values() if m in v]
            paired = [(v[m], v["nothing_changes"]) for v in rows.values() if m in v and "nothing_changes" in v]
            better = sum(a < b for a, b in paired)
            table.append({"days_ahead": h, "model": m, "scored": len(e), "typical_miss_mm": round(float(np.median(e)), 2) if e else None,
                          "beats_nothing_changes_share": round(better / len(paired), 3) if paired and m != "nothing_changes" else None})
    doc = {"league": LEAGUE, "forecasts_issued": len(entries), "forecasts_scored": scored,
           "first_issued_at": entries[0]["written_at"] if entries else None,
           "next_target_to_score": min(pending_targets) if pending_targets else None, "table": table,
           "note": "Forward only. Each forecast is chained into ledger/forecasts.jsonl before the radar for its target date exists."}
    out = data_dir / OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc
