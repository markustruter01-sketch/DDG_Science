"""WP6 (build plan 2, idea G): would crash maths work at satellite speed? A measurement on a public library, no radar of ours touched.

Library: Lei and Sornette 2025, Zenodo 16400500 (CC BY 4.0): ground-instrument records of slopes on their way to a crisis.
Rules fixed 25 Dec 2026, after seeing only file names, column heads, first and last rows:
- One record per folder: its first data column with at least 10 values; Veslemannen's three copies count once. The record is read up to
  its largest value; that moment stands in for the crisis (the files do not list failure times), so times are "before the record's peak".
- RUN-UP LENGTH (needs no units): the record on an even grid of 200 steps; background speed = median speed of the first half; the run-up
  starts at the last step after which speed stays at or above 3 x background to the end.
- SATELLITE VIEW: passes every 12 (or 6) days ending 1 day before the peak. Only records whose column head states mm, cm or m.
  Noise 1.36 mm (our measured value). A step over 28 mm (half the radar's wavelength) cannot be counted, so the record stops there.
- ALARM at the last countable pass: speed over the last 3 passes at least 3 x the speed before them, and 3 noise errors above it.
- FAILURE TIME by the inverse-speed line on the countable passes: right if within 12 days.
- Crash maths needs data: the log-periodic law has 7 parameters, so at least 14 countable passes; a b-value needs at least 50 speeds
  (Aki's rule of thumb, our choice). Counted, not fitted, where there are too few.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight as S
from watchtower.fetch import get

URL = "https://zenodo.org/records/16400500/files/code.zip?download=1"
OUT = Path("results") / "experiments" / "crash_maths_v1.json"
NOISE_MM, WRAP_MM = 1.36, 28.0
SKIP = ("Veslemannen_2017", "Veslemannen_2018")
UNIT = {"mm": 1.0, "cm": 10.0, "m": 1000.0}


def unit(head: str) -> float | None:
    m = re.search(r"(?:\(|_|^)(mm|cm|m)\)?$", str(head).strip())
    return UNIT[m.group(1)] if m else None


def records(raw: bytes) -> list[dict]:
    z, out = zipfile.ZipFile(io.BytesIO(raw)), []
    for n in sorted(x for x in z.namelist() if x.endswith("data.xlsx")):
        name = n.split("/")[-2]
        if name in SKIP:
            continue
        d = pd.read_excel(io.BytesIO(z.read(n)), sheet_name=0).dropna(how="all")
        t = pd.to_datetime(d.iloc[:, 0], errors="coerce")
        for c in d.columns[1:]:
            v = pd.to_numeric(d[c], errors="coerce")
            ok = t.notna() & v.notna()
            if ok.sum() >= 10:
                q = pd.DataFrame({"t": t[ok], "v": v[ok]}).sort_values("t").groupby("t").v.mean()
                y = q.to_numpy(float)
                y = y if y[-1] >= y[0] else -y
                e = int(y.argmax()) + 1
                day = ((q.index - q.index[0]) / pd.Timedelta("1D")).to_numpy(float)
                if e >= 10:
                    out.append({"name": name, "day": day[:e], "y": y[:e], "mm": unit(c)})
                break
    return out


def run_up_days(day: np.ndarray, y: np.ndarray) -> float:
    g = np.linspace(day[0], day[-1], 201)
    v = np.diff(np.interp(g, day, y))
    back = max(np.median(v[:100]), 1e-12)
    slow = np.nonzero(v < 3 * back)[0]
    return float(day[-1] - g[slow[-1] + 1]) if len(slow) else float(day[-1] - day[0])


def satellite(day: np.ndarray, mm: np.ndarray, every: int, rng) -> dict:
    t = np.arange(day[-1] - 1, day[0], -every)[::-1]
    y = np.interp(t, day, mm)
    jump = np.nonzero(np.abs(np.diff(y)) > WRAP_MM)[0]
    n = int(jump[0]) + 1 if len(jump) else len(t)
    t, y = t[:n], y[:n] + rng.normal(0, NOISE_MM, n)
    out = {"passes": n, "blind_days_before_peak": float(day[-1] - t[-1]) if n else float(day[-1] - day[0]), "alarm": False, "time_right": False}
    if n >= 6:
        late, early = (y[-1] - y[-4]) / (t[-1] - t[-4]), np.polyfit(t[:-3], y[:-3], 1)[0]
        se = NOISE_MM * np.sqrt(2) / (t[-1] - t[-4])
        out["alarm"] = bool(late >= 3 * max(early, 0) and late - early >= 3 * se)
        v = np.diff(y) / np.diff(t)
        m, k = v > NOISE_MM * np.sqrt(2) / every, (t[1:] + t[:-1]) / 2
        if m[-6:].sum() >= 3:
            b, a = np.polyfit(k[-6:][m[-6:]], 1 / v[-6:][m[-6:]], 1)
            out["time_right"] = bool(b < 0 and abs(-a / b - day[-1]) <= 12)
    return out


def run(data_dir: Path, raw: bytes | None = None, draws: int = 200) -> dict:
    rec = records(raw or get(URL, 300))
    up = np.array([run_up_days(r["day"], r["y"]) for r in rec])
    known = [r for r in rec if r["mm"]]
    doc = {"what": "measurement on a public library; no Kestrel radar used", "credit": "Lei and Sornette 2025, Zenodo 16400500, CC BY 4.0",
           "records": len(rec), "records_with_stated_units": len(known),
           "run_up_days": {"median": float(np.median(up)), "share_at_least_36_days": float((up >= 36).mean()), "share_at_least_12_days": float((up >= 12).mean()),
                           "share_under_6_days": float((up < 6).mean())}, "satellite": {}, "each": []}
    for every in (12, 6):
        rows = []
        for q, r in enumerate(known):
            rng = np.random.default_rng(1000 * every + q)
            s = [satellite(r["day"], r["y"] * r["mm"], every, rng) for _ in range(draws)]
            rows.append({"name": r["name"], "every": every, "days_recorded": round(float(r["day"][-1])), "passes": s[0]["passes"], "blind_days": round(s[0]["blind_days_before_peak"], 1),
                         "alarm": float(np.mean([x["alarm"] for x in s])), "time_right": float(np.mean([x["time_right"] for x in s]))})
        p = np.array([x["passes"] for x in rows])
        doc["satellite"][f"every_{every}_days"] = {"records": len(rows), "with_6_countable_passes": int((p >= 6).sum()), "with_14_for_log_periodic": int((p >= 14).sum()),
                                                   "with_50_for_b_value": int((p >= 50).sum()), "alarm_expected": float(sum(x["alarm"] for x in rows)),
                                                   "failure_time_right_expected": float(sum(x["time_right"] for x in rows)), "median_blind_days_before_peak": float(np.median([x["blind_days"] for x in rows]))}
        doc["each"] += rows
    (data_dir / OUT).parent.mkdir(parents=True, exist_ok=True)
    (data_dir / OUT).write_text(json.dumps(S.clean(doc), indent=1, sort_keys=True, allow_nan=False) + "\n")
    return doc
