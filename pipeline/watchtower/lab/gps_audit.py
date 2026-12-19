"""GPS audit v2 (programme item S2): the radar-vs-GPS comparison again, with KNOWN GPS jumps removed first.

Nevada Geodetic Lab publishes a list of known jumps per station (steps.txt): equipment changes
(code 1) and earthquakes (code 2). Each station's daily east/north/up is fitted with a level, a
rate, a yearly cycle and one offset per listed jump; the fitted offsets are subtracted, nothing
else is changed. Then the same pair method as the locked Phase 2 checks is applied, as a
MEASUREMENT: the two registered Phase 2 results stand as recorded.

Output: results/experiments/gps_audit_v2.json and one .stations.csv per window.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import radar_gps
from watchtower.experiments import registry as experiments
from watchtower.fetch import USER_AGENT, get
from watchtower.loaders.ngl_gps import SERIES, parse_tenv3

STEPS_URL = "https://geodesy.unr.edu/NGLStationPages/steps.txt"
OUT = Path("results") / "experiments" / "gps_audit_v2.json"


def parse_steps(text: str) -> dict[str, list[tuple[pd.Timestamp, int, str]]]:
    out: dict[str, list] = {}
    for ln in text.splitlines():
        p = ln.split()
        if len(p) < 3:
            continue
        d = pd.to_datetime(p[1], format="%y%b%d", errors="coerce")
        if pd.isna(d):
            continue
        out.setdefault(p[0], []).append((d, int(p[2]), " ".join(p[3:])))
    return out


def remove_steps(g: pd.DataFrame, steps: list[tuple[pd.Timestamp, int, str]]) -> tuple[pd.DataFrame, list[dict]]:
    """Subtract fitted offsets at each listed jump date (one per distinct date), per component."""
    dates = sorted({d for d, _, _ in steps if g.date.min() < d < g.date.max()})
    if not dates:
        return g, []
    t = (g.date - g.date.min()).dt.days.to_numpy(float) / 365.25
    H = np.column_stack([(g.date >= d).to_numpy(float) for d in dates])
    A = np.column_stack([np.ones_like(t), t, np.sin(2 * np.pi * t), np.cos(2 * np.pi * t), H])
    g = g.copy()
    found = []
    for c in ("east", "north", "up"):
        coef, *_ = np.linalg.lstsq(A, g[c].to_numpy(float), rcond=None)
        off = coef[4:]
        g[c] = g[c] - H @ off
        found.append(off)
    kinds = {d: sorted({k for dd, k, _ in steps if dd == d}) for d in dates}
    return g, [{"date": d.strftime("%Y-%m-%d"), "codes": kinds[d], "east_mm": round(float(found[0][i] * 1000), 1),
                "north_mm": round(float(found[1][i] * 1000), 1), "up_mm": round(float(found[2][i] * 1000), 1)}
               for i, d in enumerate(dates)]


def run(data_dir: Path, steps_text: str | None = None, codes: tuple = (1, 2), out_path: Path = OUT) -> dict:
    if steps_text is None:
        with urllib.request.urlopen(urllib.request.Request(STEPS_URL, headers={"User-Agent": USER_AGENT}), timeout=120) as r:
            steps_text = r.read().decode("latin-1")
    steps = parse_steps(steps_text)
    removed: dict[str, list] = {}

    def fetch(sta: str) -> pd.DataFrame:
        g = parse_tenv3(get(SERIES.format(sta=sta)), sta)
        g, rem = remove_steps(g, [x for x in steps.get(sta, []) if x[1] in codes])
        removed[sta] = rem
        return g

    out = {}
    for p in sorted(radar_gps.REG_DIR.glob("p2-radar-gps-*.json")):
        spec = experiments.load(radar_gps.REG_DIR, p.stem)["spec"]
        before = json.loads((data_dir / "results" / f"{spec['id']}.json").read_text())["pooled"]
        res = radar_gps.run(data_dir, spec, fetch)
        pr = pd.DataFrame(res["pair_rows"])
        long = pd.concat([pr.assign(sta=pr.sta_a, r=pr.residual_mm_yr), pr.assign(sta=pr.sta_b, r=-pr.residual_mm_yr)])
        per = long.groupby("sta").r.agg(["median", "count"]).reset_index()
        flag = per[(per["count"] >= 5) & (per["median"].abs() > 5)].sort_values("median", key=np.abs, ascending=False)
        out[spec["id"]] = {"registered_result": before, "with_known_jumps_removed": res["pooled"],
                           "candidates": [{"sta": r.sta, "radar_minus_gps_mm_yr": round(float(r["median"]), 1), "pairs": int(r["count"]),
                                           "jumps_removed": removed.get(r.sta, [])} for _, r in flag.iterrows()]}
        pd.DataFrame(res["stations"]).to_csv(data_dir / out_path.parent / f"{out_path.stem}_{spec['id']}.stations.csv", index=False)
    doc = {"title": f"GPS audit {out_path.stem[-2:]}: radar against GPS with listed GPS jumps (codes {list(codes)}) removed", "kind": "measurement",
           "jump_codes_removed": list(codes),
           "steps_source": STEPS_URL, "stations_with_jumps_removed": sum(1 for v in removed.values() if v), "windows": out,
           "caveats": "Offsets fitted at every listed jump date, including earthquakes, so real earthquake ground shifts are also "
                      "taken out of GPS (radar keeps them; the 2019 Ridgecrest shift falls in neither window). The registered Phase 2 "
                      "results are unchanged. Remaining candidates are leads, not verdicts."}
    p = data_dir / out_path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True, default=str) + "\n")
    return doc


OUT_V3 = Path("results") / "experiments" / "gps_audit_v3.json"
# v3 (declared 20 Dec 2026 after v2 made agreement WORSE): equipment changes only (code 1). v2 also fitted an offset
# at every listed earthquake, mostly distant ones, which soaked up real motion and noise. Both are kept and shown.


OUT_V4 = Path("results") / "experiments" / "gps_audit_v4.json"
VOID = ("VOID (audit, 20 Dec 2026). Two bugs: the fit used only the fractional-metre column, which wraps by 1 m when a station "
        "crosses a metre line, and single bad daily solutions (kilometres off) were not removed first. The 'jumps' it reported, "
        "including about 715 mm at SAWC, were artefacts. Do not cite. See gps_audit_v4.json.")


def run_v4(data_dir: Path) -> dict:
    """The locked Phase 2 pair comparison again, changing ONE thing: bad daily GPS solutions are dropped first
    (watchtower.loaders.ngl_gps.clean_days). A measurement by the auditor; the registered results stand as recorded."""
    from watchtower.loaders.ngl_gps import clean_days

    dropped: dict[str, int] = {}

    def fetch(sta: str) -> pd.DataFrame:
        g, n = clean_days(parse_tenv3(get(SERIES.format(sta=sta)), sta))
        dropped[sta] = n
        return g

    out = {}
    for p in sorted(radar_gps.REG_DIR.glob("p2-radar-gps-*.json")):
        spec = experiments.load(radar_gps.REG_DIR, p.stem)["spec"]
        before = json.loads((data_dir / "results" / f"{spec['id']}.json").read_text())["pooled"]
        res = radar_gps.run(data_dir, spec, fetch)
        pr = pd.DataFrame(res["pair_rows"])
        long = pd.concat([pr.assign(sta=pr.sta_a, r=pr.residual_mm_yr), pr.assign(sta=pr.sta_b, r=-pr.residual_mm_yr)])
        per = long.groupby("sta").r.agg(["median", "count"]).reset_index()
        flag = per[(per["count"] >= 5) & (per["median"].abs() > 5)].sort_values("median", key=np.abs, ascending=False)
        out[spec["id"]] = {"registered_result": before, "with_bad_gps_days_dropped": res["pooled"], "by_frame": res["by_frame"],
                           "candidates": [{"sta": r.sta, "radar_minus_gps_mm_yr": round(float(r["median"]), 1), "pairs": int(r["count"])}
                                          for _, r in flag.iterrows()]}
    doc = {"title": "GPS audit v4: radar against GPS with bad daily GPS solutions dropped", "kind": "measurement (audit re-computation)",
           "rule": f"drop a day whose reference longitude differs from the station's usual one, or that lies more than {1.0} m from the median",
           "bad_days_dropped": {k: v for k, v in sorted(dropped.items()) if v}, "stations_fetched": len(dropped), "windows": out,
           "caveats": "The registered Phase 2 results are unchanged; this shows what one bad GPS day did to them. Rates are still plain "
                      "least squares with no jump or seasonal terms."}
    p = data_dir / OUT_V4
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True, default=str) + "\n")
    for old in (OUT, OUT_V3):
        (data_dir / old).write_text(json.dumps({"void": True, "reason": VOID}, indent=1) + "\n")
        for f in (data_dir / old.parent).glob(f"{old.stem}_*.stations.csv"):
            f.unlink()
    return doc
