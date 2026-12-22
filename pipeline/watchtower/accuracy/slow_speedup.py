"""Detector 3, slow_speedup/1, and its registered test slow-speedup-v1 on the held-out half of split slow-v1.

Detector: once a water year (1 Oct to 30 Sep) is complete, flag a site if its downslope line-of-sight speed that year
beats the median of ALL its earlier water years by at least threshold_mm_yr. Past data only.
Question: do flags come at known slow landslides more than noise can explain? Two noise checks: ordinary ground in the
same radar block (false-alarm rate), and slow-downs of the same size at the same slides (noise gives as many of each).
Not a failure-warning test: no failure dates are known for these slides. Rules: experiments/drafts/slow-speedup-v1.json.
"""

from __future__ import annotations

import hashlib
import json
import math
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight as S
from watchtower.experiments import registry as experiments
from watchtower.lab.slow_speedups import speedups, water_year_speeds

ID = "slow-speedup-v1"
ROOT = Path("radar") / "slow_heldout"


def table(data_dir: Path, th: dict, root: Path = ROOT) -> pd.DataFrame:
    """One row per scored water year of every judged slide's cell and of its control cells."""
    choice = json.loads((data_dir / root / "frames.json").read_text())["by_site"]
    inv = pd.read_csv(data_dir / S.CONTEXT)
    seen_by = inv.set_index("name").seen_by
    boxes = [(r.min_lon, r.min_lat, r.max_lon, r.max_lat) for r in inv.itertuples() if pd.notna(r.min_lon)]
    judged = {k: c for k, c in choice.items() if abs(c["downslope_los"]) >= th["min_geometry_share"]
              and c["coverage"] is not None and c["coverage"] >= th["min_coverage"] and seen_by[k] in th["judged_seen_by"]
              and k not in th["excluded_sites"]}
    rows = []
    for f in sorted({c["frame"] for c in judged.values()}):
        p = data_dir / root / f"F{f}.csv.gz"
        meta = pd.read_csv(p, dtype={k: str for k in ("sta", "reference", "secondary", "generated", "version")})
        meta = meta[(meta.secondary.str[:8] >= th["first_secondary"]) & (meta.secondary.str[:8] <= th["last_secondary"])]
        with np.load(p.with_name(p.name.replace(".csv.gz", ".npz"))) as z:
            grids = z["displacement"]
        for name, g in meta.groupby("sta"):
            ch = judged.get(name)
            if ch is None or ch["frame"] != f:
                continue
            if (int(g.iloc[0].block_row), int(g.iloc[0].block_col)) != (ch["block_row"], ch["block_col"]):
                raise RuntimeError(f"{name}: block read differs from the registered block")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ss = S.site_series(g, grids, th, tuple(ch["site_cell"]))
            if not S.series_stats(ss["dates"], *ss["cells"][ss["site_cell"]], th)["usable"]:
                continue
            for (i, j), (sv, sid) in ss["cells"].items():
                slide = (i, j) == ss["site_cell"]
                if not slide:
                    lo, la = S.cell_lonlat(ch["lon"], ch["lat"], ss, i, j, ss["pixel_m"])
                    if min(S.bbox_distance_m(lo, la, b) for b in boxes) < th["control_min_km_from_outline_bbox"] * 1000:
                        continue
                    if not S.series_stats(ss["dates"], sv, sid, th)["usable"]:
                        continue
                for w, a in speedups(water_year_speeds(ss["dates"], sv, sid), ch["downslope_los"]).items():
                    rows.append((name, f"{f}:{ch['block_row']}:{ch['block_col']}", "slide" if slide else "control", f"{i}:{j}", w, a))
    t = pd.DataFrame(rows, columns=["site", "block", "kind", "cell", "water_year", "speedup"])
    t.attrs["judged"] = len(judged)
    return t


def sign_test(s: pd.DataFrame, q: float) -> tuple[int, int, float]:
    """Blocks with more speed-ups than slow-downs, blocks with fewer, exact one-sided p."""
    diff = s.groupby("block").speedup.agg(lambda x: int((x >= q).sum()) - int((x <= -q).sum()))
    more, fewer = int((diff > 0).sum()), int((diff < 0).sum())
    return more, fewer, S.binom_upper_p(more, more + fewer, 0.5)


def judge(t: pd.DataFrame, th: dict) -> dict:
    q = th["threshold_mm_yr"]
    s, c = t[t.kind == "slide"], t[t.kind == "control"]
    n = len(s)
    rate = float((s.speedup >= q).mean()) if n else math.nan
    per_site = c.groupby("site").speedup.agg(lambda x: (x >= q).mean())
    fa = float(per_site.mean()) if len(per_site) else math.nan
    more, fewer, p = sign_test(s, q)
    # review O2: noise has bad years (2024 on the training half); the result may not rest on the worst one
    worst = int((c.speedup >= q).groupby(c.water_year).mean().idxmax()) if len(c) else None
    more2, fewer2, p2 = sign_test(s[s.water_year != worst], q)
    crit = {"1_slides_beat_ground": bool(rate >= th["min_rate_ratio"] * fa and rate - fa >= th["min_rate_margin"]),
            "2_speed_ups_beat_slow_downs": bool(p < th["pass_p"] and p2 < th["pass_p_without_worst_control_year"]),
            "3_false_alarms_in_budget": bool(fa <= th["max_held_out_false_alarms_per_site_year"])}
    if n < th["min_slide_years"] or len(per_site) < th["min_sites_with_controls"]:
        v = "INSUFFICIENT"
    else:
        v = "PASS" if all(crit.values()) else "FAIL"
    return {"verdict": v, "criteria": crit, "judged_sites_total": t.attrs.get("judged"),
            "worst_control_year": worst, "without_worst_year": {"blocks_more_speed_ups": more2, "blocks_more_slow_downs": fewer2, "p": p2},
            "slides_scored": int(s.site.nunique()), "slide_years": n,
            "blocks": int(s.block.nunique()), "flags_at_slides": int((s.speedup >= q).sum()),
            "slow_downs_at_slides": int((s.speedup <= -q).sum()), "slides_flagged": int(s[s.speedup >= q].site.nunique()),
            "flag_rate_per_slide_year": rate, "false_alarms_per_site_year": fa,
            "control_slow_down_rate": float((c.speedup <= -q).mean()) if len(c) else None,
            "blocks_more_speed_ups": more, "blocks_more_slow_downs": fewer, "sign_test_p": p,
            "reported": {"flags_by_water_year": {str(k): [int((x >= q).sum()), int(len(x))] for k, x in s.groupby("water_year").speedup}}}


def run_registered(data_dir: Path, reg_dir: Path = S.REG_DIR, code_commit: str | None = None) -> list[dict]:
    if not (reg_dir / f"{ID}.json").exists():
        return [{"id": ID, "status": "not locked"}]
    reg = experiments.load(reg_dir, ID)
    th = reg["spec"]["thresholds"]
    res = data_dir / "results" / f"{ID}.json"
    if res.exists():
        return [{"id": ID, "status": "done earlier"}]
    prog = data_dir / ROOT / "progress.json"
    left = json.loads(prog.read_text()).get("reads_left") if prog.exists() else None
    if left != 0:
        return [{"id": ID, "status": "waiting", "detail": f"radar reads left: {left}"}]
    for k in ("frames", "listing"):
        if hashlib.sha256((data_dir / ROOT / f"{k}.json").read_bytes()).hexdigest() != th[f"{k}_sha256"]:
            raise RuntimeError(f"{ROOT}/{k}.json changed after the registration was locked")
    t = table(data_dir, th)
    r = judge(t, th)
    doc = {"id": ID, "spec_hash": reg["spec_hash"], "locked_at": reg["locked_at"], "code_commit": code_commit,
           "pass_bar": reg["spec"]["pass_bar"], "variants_registered_for_idea": experiments.variant_count(reg_dir, reg["spec"]["idea"]), **r}
    res.parent.mkdir(parents=True, exist_ok=True)
    res.write_text(json.dumps(S.clean(doc), indent=1, sort_keys=True, allow_nan=False) + "\n")
    t[t.kind == "slide"].to_csv(res.with_suffix(".sites.csv"), index=False)
    return [{"id": ID, "status": "result recorded", "verdict": r["verdict"]}]
