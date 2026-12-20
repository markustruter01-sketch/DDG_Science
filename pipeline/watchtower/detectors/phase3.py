"""Phase 3 runs: suite counts, training-side calibration (exploration), the forward ledger.

Exploration results are written to results/phase3/exploration.json and never enter the track
record (strategy rules). The held-out test runs only from a locked registration.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np

from watchtower.detectors import evaluate as E
from watchtower.detectors.v0 import DETECTORS
from watchtower.ledger import chain
from watchtower.suites.factory import all_series, suites

DEFAULT_BUDGET = 0.01  # false alarms per site-year (1 per 100 site-years): default until Markus chooses
OUT = Path("results") / "phase3"
FORWARD_MAX_AGE_DAYS = 60  # PROPOSED: a site is "live" if its radar is within 60 days of the newest radar date


def suite_counts(train, held) -> dict:
    c = Counter([(s.kind, s.hazard, "training") for s in train] + [(s.kind, s.hazard, "held_out") for s in held])
    return {"total": len(train) + len(held), "by": [{"kind": k, "hazard": h, "split": sp, "series": n} for (k, h, sp), n in sorted(c.items())]}


def explore(data_dir: Path, budget: float = DEFAULT_BUDGET) -> dict:
    train, held = suites(data_dir)
    out = {"budget_false_alarms_per_site_year": budget, "suites": suite_counts(train, held), "detectors": {},
           "note": "Exploration on training suites only. Not a result; never cited as one."}
    for name, fn in DETECTORS.items():
        scored = [(s, *E.scores(s, fn)) for s in train]
        thr = E.calibrate(scored, budget) if name != "always_quiet/baseline" else 0.5
        out["detectors"][name] = {"threshold": thr if np.isfinite(thr) else None, "training": E.score_set(scored, thr)}
    p = data_dir / OUT / "exploration.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1, sort_keys=True, default=float) + "\n")
    return out


def ledger_step(data_dir: Path, detector: str, threshold: float, version_note: str) -> dict:
    """Append one decision per site for each radar date not yet on the ledger. Written before outcomes."""
    path = data_dir / "ledger" / "forward.jsonl"
    seen = {}
    if path.exists():
        for line in path.read_text().splitlines():
            e = json.loads(line)["payload"]
            seen[e["site_id"]] = max(seen.get(e["site_id"], ""), e["data_through"])
    fn = DETECTORS[detector]
    from watchtower.radar.availability import lookup, product_times
    made = lookup(product_times(data_dir))
    added = 0
    series = [s for s in all_series(data_dir) if s.kind != "synthetic"]
    newest = max((s.dates[-1] for s in series), default=None)
    for s in series:
        # Forward means forward: only sites whose radar is current. Event sites read for back-testing end in the past.
        if s.dates[-1] < newest - np.timedelta64(FORWARD_MAX_AGE_DAYS, "D"):
            continue
        last = str(s.dates[-1])[:10]
        if seen.get(s.site, "") >= last:
            continue
        d, sc = E.scores(s, fn)
        if not len(sc) or str(d[-1])[:10] != last:
            continue
        v = sc[-1]
        ok = bool(np.isfinite(v))
        chain.append(path, {"site_id": s.site, "detector_version": detector, "status": version_note,
                            "decision": "blind" if not ok else ("alert" if v >= threshold else "quiet"),
                            # Step 4 (20 Dec 2026): when NASA made the product this rests on (latest version; earlier
                            # entries hold the pass date here). pass_date is the satellite pass; written_at is when we saw it.
                            "data_available_at": made.get((int(s.frame), last), last), "pass_date": last,
                            "available_at_source": "nasa_generated_latest_version" if (int(s.frame), last) in made else "pass_date",
                            "data_through": last, "hazard": s.hazard, "frame": s.frame,
                            "score": round(float(v), 4) if ok else None, "threshold": threshold})
        added += 1
    if added:
        chain.write_digest(path, data_dir / "ledger" / "digests")
    count, head = chain.verify(path) if path.exists() else (0, "")
    write_summary(path, data_dir / "ledger" / "summary.json")
    return {"ledger_entries_added": added, "ledger_entries": count, "head": head[:12]}


def write_summary(path: Path, out: Path) -> None:
    """Small file for the dashboard: the newest decision per site, and the chain's head."""
    if not path.exists():
        return
    entries = [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]
    latest, newest = {}, max((e["payload"]["data_through"] for e in entries), default="")
    cutoff = str(np.datetime64(newest) - np.timedelta64(FORWARD_MAX_AGE_DAYS, "D")) if newest else ""
    not_forward = 0
    for e in entries:
        p = e["payload"]
        if p["data_through"] < cutoff:  # written 19 Dec 2026 before the forward-only rule; kept in the chain, not shown as forward
            not_forward += 1
            continue
        latest[p["site_id"]] = {"site": p["site_id"], "decision": p["decision"], "score": p.get("score"),
                                "threshold": p.get("threshold"), "data_through": p["data_through"],
                                "written_at": e["written_at"], "seq": e["seq"], "detector": p["detector_version"],
                                "status": p.get("status")}
    out.write_text(json.dumps({"entries": len(entries), "entries_not_forward": not_forward, "started_at": entries[0]["written_at"] if entries else None,
                               "head": entries[-1]["hash"] if entries else None,
                               "latest": sorted(latest.values(), key=lambda r: r["site"])}, indent=1, sort_keys=True) + "\n")
