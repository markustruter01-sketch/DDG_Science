"""Audit recount (20 Dec 2026): could each "missed" held-out event have been seen at all?

A registered test counts an event as missed when no radar date in the 90 days before it alerts. But if
there is NO scored radar date in those 90 days, the system was blind, not wrong (handoff D25: blind is
not quiet). This recount rebuilds each test's held-out event series exactly as the test did and counts,
per site, the scored radar dates inside the window. It changes no verdict: the registered results stand.
Output: results/experiments/observability_v1.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from watchtower.detectors import evaluate as E
from watchtower.detectors.registered import REG_DIR
from watchtower.detectors.v0 import DETECTORS
from watchtower.experiments import registry as experiments
from watchtower.suites.factory import LEAD_DAYS, suites

OUT = Path("results") / "experiments" / "observability_v1.json"
ENOUGH = 3  # PROPOSED: scored dates in the window needed before a miss can fairly be called a miss


def recount(data_dir: Path, spec: dict, result: dict) -> dict:
    th = spec["thresholds"]
    if th.get("recipe") == "tiles":
        from watchtower.suites import tiles as tile_suites
        train, held = tile_suites.suites(data_dir, inner=th["inner_cells"])
    else:
        train, held = suites(data_dir)
    name = spec["detector_version"]
    thr = result["detectors"][name]["threshold_from_training"]
    sites: dict[str, dict] = {}
    for s in held:
        if s.kind != "event":
            continue
        d, sc = E.scores(s, DETECTORS[name])
        m = (d <= s.event_date) & (d > s.event_date - np.timedelta64(LEAD_DAYS, "D"))
        r = sites.setdefault(s.site, {"series": 0, "scored_dates": 0, "hit": False, "hazard": s.hazard})
        r["series"] += 1
        r["scored_dates"] = max(r["scored_dates"], int(np.isfinite(sc[m]).sum()))
        r["hit"] = r["hit"] or E.hit(d, sc, s.event_date, thr)[0]
    rows = rated_misses(data_dir, spec["id"], sites)
    n = len(sites)
    any_ = [r for r in sites.values() if r["scored_dates"] >= 1]
    enough = [r for r in sites.values() if r["scored_dates"] >= ENOUGH]
    return {"held_out_event_series": int(sum(r["series"] for r in sites.values())), "held_out_event_sites": n,
            "sites_with_no_scored_radar_date_in_window": n - len(any_),
            "sites_with_at_least_1_scored_date": len(any_), f"sites_with_at_least_{ENOUGH}_scored_dates": len(enough),
            "hits_by_site": int(sum(r["hit"] for r in sites.values())),
            f"hits_among_sites_with_at_least_{ENOUGH}_scored_dates": int(sum(r["hit"] for r in enough)),
            "event_sites_with_a_series_train_and_held_out": len({s.site for s in train + held if s.kind == "event"}),
            "registered_count": result["detectors"][name]["held_out"]["event"],
            "by_rating_class": rows}


def rated_misses(data_dir: Path, test_id: str, sites: dict) -> dict:
    """Write results/observability/tests/<id>.csv: every held-out event of a registered test, caught or not, with
    its observability rating (watchtower.observability.rating) beside it. Returns caught / events per rating class."""
    import pandas as pd
    p = data_dir / "results" / "observability" / "events.csv"
    if not p.exists():
        return {}
    rating = pd.read_csv(p).set_index("site")
    rows = [{"site": k, "hazard": v["hazard"], "caught": bool(v["hit"]), "scored_dates_in_window_this_test": v["scored_dates"],
             "rating_class": rating["class"].get(k, "not rated"), "rating_reason": rating["reason"].get(k, "")}
            for k, v in sorted(sites.items())]
    out = data_dir / "results" / "observability" / "tests"
    out.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    df.to_csv(out / f"{test_id}.csv", index=False)
    return {c: {"events": int(len(g)), "caught": int(g.caught.sum())} for c, g in df.groupby("rating_class")}


def population(sites: dict) -> dict:
    """What the selected landslide events are: type, date clumping and region. Counts only."""
    from collections import Counter
    ls = [v for v in sites.values() if v["hazard"] == "landslide"]
    dates, types = Counter(v["date"] for v in ls), Counter(v["type"] for v in ls)
    top_date, top_n = dates.most_common(1)[0] if dates else (None, 0)
    return {"landslide_sites": len(ls), "volcano_sites": len(sites) - len(ls), "landslide_types": dict(types.most_common(6)),
            "largest_single_date": {"date": top_date, "sites": top_n}, "distinct_landslide_dates": len(dates),
            "landslide_sites_west_of_114W": sum(v["lon"] < -114 for v in ls), "landslide_sites_east_of_90W": sum(v["lon"] > -90 for v in ls)}


def run(data_dir: Path, reg_dir: Path = REG_DIR) -> dict:
    tests = {}
    for p in sorted(reg_dir.glob("p3-*.json")):
        spec = experiments.load(reg_dir, p.stem)["spec"]
        res = data_dir / "results" / f"{spec['id']}.json"
        if res.exists():
            tests[spec["id"]] = recount(data_dir, spec, json.loads(res.read_text()))
    prog = data_dir / "radar" / "opera_disp_sites" / "progress.json"
    sites = json.loads(prog.read_text()).get("sites", {}) if prog.exists() else {}
    doc = {"title": "Observability recount of the registered detector tests", "kind": "measurement (audit re-computation)",
           "lead_days": LEAD_DAYS, "event_sites_selected": len(sites) or None, "event_population": population(sites) if sites else None,
           "tests": tests,
           "caveats": "The registered verdicts are unchanged. A site with no scored radar date in the window could not have been caught "
                      "by any detector; counting it as a miss mixes 'blind' with 'wrong'. Scored date = a radar date in the window "
                      "with a finite score from that test's own detector."}
    out = data_dir / OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, sort_keys=True, default=float) + "\n")
    return doc
