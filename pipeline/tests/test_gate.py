import json
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import gate as G
from watchtower.loaders import opera_disp_fine as F

DRAFTS = Path(__file__).resolve().parents[2] / "experiments" / "drafts"
K = F.FEATURES.index


def th(i):
    return json.loads((DRAFTS / f"{i}.json").read_text())["spec"]["thresholds"]


def passes(a, b):
    d = pd.date_range(a, b, freq="12D").strftime("%Y%m%dT000000Z").tolist()
    return ["20160601T000000Z"] * len(d), d


def feats(mm, seed=1):
    """mm [pass, shape] -> a feature table with a still ring, 1.5 mm noise and full good pixels."""
    a = np.zeros((*mm.shape, len(F.FEATURES)))
    a[:, :, K("disp_q50")] = (mm + np.random.default_rng(seed).normal(0, 1.5, mm.shape)) * 10
    for k in ("good", "good_ring", "similarity", "similarity_ring", "quality", "quality_ring"):
        a[:, :, K(k)] = 900
    return np.round(a).astype(np.int16)


def test_mud_creek_rule_passes_a_run_up_and_fails_still_or_steady_ground():
    t = th("gate-mud-creek-v1")
    refs, secs = passes("2016-07-29", "2017-05-13")
    n = np.arange(len(secs), dtype=float)
    late = np.maximum(0, n - 11)
    for slide, want in ((-2 * n - 8 * late, "PASS"), (0 * n, "FAIL"), (-6 * n, "FAIL")):      # sped up; still; fast but steady
        mm = np.column_stack([slide] + [0 * n] * 40)
        assert G.judge_outline(refs, secs, feats(mm), t)["verdict"] == want
    f = feats(np.column_stack([0 * n] * 41))
    f[14:, 0, K("disp_q50")] = F.NODATA
    f[14:, 0, K("quality")] = 300
    r = G.judge_outline(refs, secs, f, t)
    assert r["verdict"] == "INSUFFICIENT" and r["reported_going_dark"]["phase_quality"]["change_in_ratio_to_ring"] < -0.5


def test_rolling_hills_rule_needs_the_failure_year_to_stand_out():
    t = th("gate-rolling-hills-v1")
    refs, secs = passes("2016-12-03", "2023-06-30")
    dates = np.array([G.day(s) for s in secs])
    n_px = (2 * t["box_half_pixels"] + 1) ** 2
    run = np.where(dates > np.datetime64("2023-02-01"), -(dates - np.datetime64("2023-02-01")).astype(float) * 40 / 150, 0)
    wet = sum(np.where(dates > np.datetime64(f"{y}-02-01"), -(np.minimum(dates, np.datetime64(f"{y}-07-01")) - np.datetime64(f"{y}-02-01")).astype(float) * 40 / 150, 0)
              for y in range(2017, 2024))
    for move, want in ((run, "PASS"), (0 * run, "FAIL"), (wet, "FAIL")):          # a run-up; nothing; the same every year
        px = np.random.default_rng(2).normal(0, 30, (len(secs), 31, n_px))
        px[:, 0, :3] += move[:, None] * 10
        assert G.judge_box(refs, secs, feats(np.zeros((len(secs), 31))) * 0 + 1, np.round(px).astype(np.int16), t)["verdict"] == want


def test_drafts_name_their_products_and_disclose_the_leak():
    for i in G.IDS:
        s = json.loads((DRAFTS / f"{i}.json").read_text())["spec"]
        assert G.listing_sha(s["thresholds"]["products"]) == s["thresholds"]["products_sha256"]
        assert max(p["sec"][:8] for p in s["thresholds"]["products"]) < s["thresholds"]["failed_on"]
        assert "3D place page" in s["held_out_split"]


def test_mud_creek_rule_across_nasas_reference_change():
    """The real file list: values restart at the 1 Jan 2017 reference and must be chained; a lost join must never be bridged."""
    t = th("gate-mud-creek-v1")
    refs, secs = [p["ref"] for p in t["products"]], [p["sec"] for p in t["products"]]
    n = np.arange(len(secs), dtype=float)
    true = -2 * n - 8 * np.maximum(0, n - 11)
    j = secs.index("20170101T140751Z") if "20170101T140751Z" in secs else next(i for i, s in enumerate(secs) if s.startswith("20170101"))
    given = np.where(np.arange(len(secs)) > j, true - true[j], true)
    f = feats(np.column_stack([given] + [0 * n] * 40))
    r = G.judge_outline(refs, secs, f, t)
    assert r["verdict"] == "PASS" and abs(r["slide"]["moved_mm"] - (np.median(true[-3:]) - np.median(true[:3]))) < 8
    f[j, 0, K("disp_q50")] = F.NODATA
    assert G.judge_outline(refs, secs, f, t)["verdict"] == "INSUFFICIENT"
