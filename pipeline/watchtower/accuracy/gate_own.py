"""The second gate, gate-mud-creek-own-v1: the same slide, dates and pass bars as gate-mud-creek-v1, seen with our own processing
(radar/own.py) instead of NASA's finished product, plus bar C, which stops a noisy slide surface from faking a run-up. One slide, run once; the images are the frozen list in the registration.
"""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import gate as G
from watchtower.accuracy import slow_sight as S
from watchtower.experiments import registry as experiments
from watchtower.lab import own_sight as W
from watchtower.radar import own as O
from watchtower.suites import slow

ID = "gate-mud-creek-own-v1"


def steadiness(dates: np.ndarray, r: dict, th: dict) -> tuple[float, int]:
    """How well the slide's own 12-day steps after the split agree (1 = identical, noise is near 0), and how many there are."""
    p, g, d = np.asarray(r["position"], float), np.asarray(r["piece"]), dates.astype("datetime64[D]")
    ids, n = np.unique(g[np.isfinite(p)], return_counts=True)
    big = ids[n.argmax()] if len(ids) else -2
    k = (np.diff(d).astype(int) == 12) & (d[1:] >= np.datetime64(th["split"])) & (g[1:] == big) & (g[:-1] == big)
    return (float(abs(np.exp(2j * np.pi * np.diff(p)[k] / O.CYCLE).mean())) if k.sum() >= th["min_steady_steps"] else float("nan")), int(k.sum())


def judge(dates: np.ndarray, series: list[dict], th: dict) -> dict:
    """series: radar.own.measure output, the slide first, then its copies."""
    def stats(r: dict) -> dict:
        p = np.asarray(r["position"], float)
        return G.outline_stats(dates, p, np.asarray(r["piece"]), th)
    me = stats(series[0])
    coh = [float(np.nanmedian(r["coh"])) if np.isfinite(r["coh"]).any() else 0.0 for r in series]
    ctl = [s for s in (stats(r) for r, c in zip(series[1:], coh[1:]) if c >= min(th["min_control_coherence"], coh[0])) if s["usable"]]
    pr = O.pairs(dates, th["max_step"], th["max_gap_days"])
    late = np.array([dates[i] >= np.datetime64(th["split"]) for i, _ in pr])
    r = series[0]
    steady, steps = steadiness(dates, r, th)
    out = {"steadiness": steady, "steady_steps_counted": steps, "slide": me, "controls_usable": len(ctl), "slide_coherence": coh[0], "slide_steps_near_the_limit": r["ambiguous"], "misfit_mm": r["misfit"],
           "reported_coherence_ratio_to_ring": {k: float(np.nanmedian((r["coh"] / r["coh_ring"])[m])) if np.isfinite((r["coh"] / r["coh_ring"])[m]).any() else None
                                                for k, m in (("before_split", ~late), ("after_split", late))},
           "position_mm": [None if not np.isfinite(v) else round(float(v), 1) for v in r["position"]], "piece": np.asarray(r["piece"]).tolist(), "dates": [str(d) for d in dates]}
    if not me["usable"] or len(ctl) < th["min_controls"] or not np.isfinite(steady):
        return {**out, "verdict": "INSUFFICIENT"}
    res = G.bars(me, ctl, th)
    res["tests"]["C_steps_agree"] = steady >= th["min_steadiness"]
    return {**out, **res, "verdict": "PASS" if all(res["tests"].values()) else "FAIL"}


def run_registered(data_dir: Path, reg_dir: Path = G.REG_DIR, code_commit: str | None = None, workers: int = 8) -> dict:
    from watchtower.lab.places import closed_ground
    res = data_dir / "results" / f"{ID}.json"
    if not (reg_dir / f"{ID}.json").exists():
        return {"id": ID, "status": "not locked"}
    if res.exists():
        return {"id": ID, "status": "done earlier"}
    reg = experiments.load(reg_dir, ID)
    th = reg["spec"]["thresholds"]
    if G.listing_sha(th["products"]) != th["products_sha256"]:
        raise RuntimeError("the image list differs from its registered hash")
    if slow.held_out(th["outline"]) != th["outline_is_held_out"]:
        raise RuntimeError("the registration misstates which half this outline is in")
    r = pd.read_csv(data_dir / "context" / "usgs_slow_landslides.csv").set_index("name").loc[th["outline"]]
    m = th["window_margin_m"] / 111200
    k = np.cos(np.radians(r.lat))
    with ProcessPoolExecutor(workers) as ex:
        z, d, a, nbytes = W.read_site(th["outline"], th["products"], (r.min_lon - m / k, r.min_lat - m, r.max_lon + m / k, r.max_lat + m), ex)
    shapes = W.lay_out(th["outline"], a["x"], a["y"], a["epsg"], W.outlines(data_dir), closed_ground(data_dir)[1], controls=th["controls_sought"])["shapes"]
    out = judge(d, O.measure(z, d, shapes, th["max_step"], th["max_gap_days"], th["downhill_sign"]), th)
    plain = O.measure(z, d, shapes[:1], th["max_step"], th["max_gap_days"])[0]
    out["reported_plain_reading"] = {"position_mm": [None if not np.isfinite(v) else round(float(v), 1) for v in plain["position"]], "piece": plain["piece"].tolist(),
                                     "stats": G.outline_stats(d, plain["position"], plain["piece"], th)}
    doc = {"id": ID, "spec_hash": reg["spec_hash"], "locked_at": reg["locked_at"], "code_commit": code_commit, "pass_bar": reg["spec"]["pass_bar"],
           "variants_registered_for_idea": experiments.variant_count(reg_dir, reg["spec"]["idea"]), "passes_read": len(d), "cells_in_shape": int(shapes[0][0].sum()),
           "control_shapes_laid_out": len(shapes) - 1, **out}
    res.write_text(json.dumps(S.clean(doc), indent=1, sort_keys=True, allow_nan=False) + "\n")
    return {"id": ID, "status": "result recorded", "verdict": out["verdict"], "megabytes": round(nbytes / 1e6)}
