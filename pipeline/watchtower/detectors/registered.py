"""The registered held-out test of league season 1 (handoff D5): locked first, run once.

The registration locks a PROCEDURE, not a hand-picked number: each detector's threshold is the
lowest one that meets the false-alarm budget on TRAINING quiet time; those thresholds are then
applied, unchanged, to the held-out suites. The test waits until every event-site radar product
has been read, runs once, and its result file is never replaced.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from watchtower.detectors import evaluate as E
from watchtower.detectors.phase3 import suite_counts
from watchtower.detectors.v0 import DETECTORS
from watchtower.experiments import registry as experiments
from watchtower.suites.factory import suites

IDEA = "speed-change-precursor"
REG_DIR = Path(__file__).resolve().parents[3] / "experiments" / "registered"


def wilson(k: int, n: int) -> list[float] | None:
    """95% Wilson range for a rate."""
    if not n:
        return None
    z, p = 1.96, k / n
    c, h = (p + z * z / (2 * n)) / (1 + z * z / n), z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(float(c - h), 4), round(float(c + h), 4)]


def verdict(spec: dict, res: dict) -> str:
    th = spec["thresholds"]
    champ, base = res[spec["detector_version"]]["held_out"], res[th["baseline"]]["held_out"]
    if champ["event"]["suites"] < th["min_event_suites"]:
        return "INSUFFICIENT"
    fa = champ["quiet"]["alarms_per_site_year"]
    ok_fa = fa is not None and fa <= th["max_held_out_false_alarms_per_site_year"]
    margin = th.get("noise_budget", {}).get("catch_margin_events", 0)   # step 4: a win must exceed the noise
    return "PASS" if ok_fa and champ["event"]["hits"] - base["event"]["hits"] > margin else "FAIL"


def run_registered(data_dir: Path, reg_dir: Path = REG_DIR, code_commit: str | None = None) -> list[dict]:
    out = []
    for p in sorted(reg_dir.glob("*.json")):
        reg = experiments.load(reg_dir, p.stem)
        spec = reg["spec"]
        if not spec["id"].startswith("p3-"):
            continue
        res_path = data_dir / "results" / f"{spec['id']}.json"
        if res_path.exists():
            out.append({"id": spec["id"], "status": "done earlier"})
            continue
        th = spec["thresholds"]
        tiles = th.get("recipe") == "tiles"
        prog = data_dir / "radar" / ("tiles" if tiles else "opera_disp_sites") / "progress.json"
        left = json.loads(prog.read_text()).get("reads_left" if tiles else "products_left") if prog.exists() else None
        if left != 0:
            out.append({"id": spec["id"], "status": "waiting", "detail": f"radar reads left: {left}"})
            continue
        obs = None
        if th.get("observability"):  # handoff D53: events the radar could not see are counted apart, never as misses
            obs, why = observability_classes(data_dir, th["observability"])
            if obs is None:
                out.append({"id": spec["id"], "status": "refused", "detail": why})
                continue
        if tiles:
            from watchtower.suites import tiles as tile_suites
            train, held = tile_suites.suites(data_dir, inner=th["inner_cells"])
        else:
            train, held = suites(data_dir)
        res = {}
        for name in spec["thresholds"]["detectors"]:
            fn = DETECTORS[name]
            tr = [(s, *E.scores(s, fn)) for s in train]
            thr = 0.5 if name == "always_quiet/baseline" else E.calibrate(tr, spec["thresholds"]["budget_false_alarms_per_site_year"])
            scored_ho = [(s, *E.scores(s, fn)) for s in held]
            delay = float(th.get("delay_days", 0.0))     # step 4: 0 for tests locked before delay-aware scoring
            ho = E.score_set(scored_ho, thr, delay)
            by = {}
            for s, d, sc in scored_ho:
                if s.kind == "event":
                    by[s.site] = by.get(s.site, False) or E.hit(d, sc, s.event_date, thr, delay)[0]
            if th.get("count_events_by") == "site":  # a site seen by several radar frames is one event
                ho["event"].update({"series": ho["event"]["suites"], "suites": len(by), "hits": int(sum(by.values()))})
            if obs is not None:
                ho["event"]["by_observability"] = by_class(by, obs)
                if th["observability"].get("score_only") == "observable":   # the bar applies to events the radar could see
                    seen = ho["event"]["by_observability"].get("observable", {"events": 0, "caught": 0})
                    ho["event"].update({"suites": seen["events"], "hits": seen["caught"]})
            ho["event"]["hit_rate_95"] = wilson(ho["event"]["hits"], ho["event"]["suites"])
            res[name] = {"threshold_from_training": thr if np.isfinite(thr) else None, "training": E.score_set(tr, thr, delay), "held_out": ho}
        doc = {"id": spec["id"], "spec_hash": reg["spec_hash"], "locked_at": reg["locked_at"], "code_commit": code_commit,
               "variants_registered_for_idea": experiments.variant_count(reg_dir, spec["idea"]),
               "tests_run_on_this_held_out_set": sum(1 for q in reg_dir.glob("p3-*.json")),
               "suites": suite_counts(train, held), "verdict": verdict(spec, res), "detectors": res}
        if obs is not None:   # freeze the exact rating this test used (audit, 20 Dec 2026, finding 3)
            from watchtower.observability import rating
            doc["observability"] = {"rule": rating.RULE, "rule_hash": rating.rule_hash(),
                                    "events_sha256": json.loads((data_dir / rating.OUT / "rating.json").read_text())["events_sha256"],
                                    "chain": th["observability"].get("chain", "continuous")}
        res_path.parent.mkdir(parents=True, exist_ok=True)
        res_path.write_text(json.dumps(doc, indent=1, sort_keys=True, default=float) + "\n")
        out.append({"id": spec["id"], "status": "result recorded", "verdict": doc["verdict"]})
    return out


def observability_classes(data_dir: Path, ob: dict) -> tuple[dict | None, str]:
    """{site: class} from the published rating, only if it was built by the exact rule the test locked.

    ob["chain"] says which data the test's recipe can score: "continuous" (default; the series stops at the first broken
    ministack join, as tile_series does) or "segments" (keeps later data, offsets unknown). The class must match it, or
    sites the recipe cannot score would count as misses (audit, 20 Dec 2026, finding 1).
    """
    import pandas as pd

    from watchtower.observability import rating
    if ob.get("rule") != rating.RULE or ob.get("rule_hash") != rating.rule_hash():
        return None, f"observability rule changed since the test was locked (locked {ob.get('rule')} {str(ob.get('rule_hash'))[:12]})"
    meta = data_dir / rating.OUT / "rating.json"
    if not meta.exists() or json.loads(meta.read_text()).get("rule_hash") != ob["rule_hash"]:
        return None, "the published rating was not built by the locked rule; run `watchtower observability` first"
    ev = pd.read_csv(data_dir / rating.OUT / "events.csv")
    col = "class" if ob.get("chain", "continuous") == "segments" else "class_continuous_chain"
    return dict(zip(ev.site, ev[col])), ""


def by_class(hits: dict, classes: dict) -> dict:
    out: dict[str, dict] = {}
    for site, hit in hits.items():
        r = out.setdefault(classes.get(site, "not rated"), {"events": 0, "caught": 0})
        r["events"] += 1
        r["caught"] += int(hit)
    return out


def write_track(data_dir: Path, reg_dir: Path = REG_DIR) -> dict:
    """results/track.json: every registered detector test in the order it ran, first one marked as day zero.

    Built only from the stored result files, so no number here is typed by hand. This is the record
    of where the system started and each step since.
    """
    rows = []
    for p in sorted(reg_dir.glob("*.json")):
        reg = experiments.load(reg_dir, p.stem)
        spec = reg["spec"]
        res_path = data_dir / "results" / f"{spec['id']}.json"
        if "detector_version" not in spec or spec["thresholds"].get("baseline") is None or not res_path.exists():
            continue
        r = json.loads(res_path.read_text())
        ho = r["detectors"][spec["detector_version"]]["held_out"]
        base = r["detectors"][spec["thresholds"]["baseline"]]["held_out"]
        rows.append({"id": spec["id"], "detector": spec["detector_version"], "recipe": spec["thresholds"].get("recipe", "ring"),
                     "idea": spec["idea"], "tests_on_this_held_out_set_so_far": None, "locked_at": reg["locked_at"], "verdict": r["verdict"],
                     "real_events_caught": ho["event"]["hits"], "real_events": ho["event"]["suites"], "range_95": ho["event"].get("hit_rate_95"),
                     "baseline_caught": base["event"]["hits"], "false_alarms_per_site_year": ho["quiet"]["alarms_per_site_year"],
                     "false_alarm_budget": spec["thresholds"]["budget_false_alarms_per_site_year"],
                     "synthetic": ho["synthetic"], "code_commit": r.get("code_commit"),
                     "registration_url": f"https://github.com/markustruter01-sketch/DDG_Science/blob/main/experiments/registered/{p.name}"})
    rows.sort(key=lambda x: x["locked_at"])
    for i, x in enumerate(rows):
        x["day_zero"] = i == 0
        x["tests_on_this_held_out_set_so_far"] = i + 1
    doc = {"note": "Every registered detector test, in order. The first is where the system started.", "tests": rows}
    out = data_dir / "results" / "track.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, sort_keys=True, default=float) + "\n")
    return doc
