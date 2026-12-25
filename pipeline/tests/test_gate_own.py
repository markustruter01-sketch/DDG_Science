import json
from pathlib import Path

import numpy as np
import pytest

from watchtower.accuracy import gate as G
from watchtower.accuracy import gate_own as W

from watchtower.loaders.opera_disp_fine import grow

DRAFT = json.loads((Path(__file__).resolve().parents[2] / "experiments" / "drafts" / "gate-mud-creek-own-v1.json").read_text())["spec"]
TH = DRAFT["thresholds"]
DATES = np.array([G.day(p["date"]) for p in TH["products"]])


def fake(position, coh=0.4):
    k = len(W.O.pairs(DATES, TH["max_step"], TH["max_gap_days"]))
    p = np.asarray(position, float)
    return {"position": p, "piece": np.where(np.isfinite(p), 0, -1), "coh": np.full(k, coh), "coh_ring": np.full(k, 0.4), "ambiguous": 0.0, "misfit": 1.0}


@pytest.mark.parametrize("before,after,want", [(-150, -400, "PASS"), (0, 0, "FAIL"), (-230, -230, "FAIL"), (-400, -150, "FAIL")])
def test_the_bars_on_the_real_dates(before, after, want):
    rng = np.random.default_rng(3)
    yr = (DATES - DATES[0]).astype(float) / 365.25
    cut = (np.datetime64(TH["split"]) - DATES[0]).astype(float) / 365.25
    path = np.where(yr < cut, before * yr, before * cut + after * (yr - cut))
    noise = lambda: np.cumsum(rng.normal(0, 1.5, len(yr)))  # noqa: E731
    r = W.judge(DATES, [fake(path + noise())] + [fake(noise()) for _ in range(30)], TH)
    assert r["verdict"] == want


def test_noisy_controls_do_not_count_and_a_lost_slide_is_not_a_fail():
    still = np.zeros(len(DATES))
    assert W.judge(DATES, [fake(still)] + [fake(still, coh=0.2)] * 30, TH)["verdict"] == "INSUFFICIENT"
    lost = np.where(np.arange(len(DATES)) > 12, np.nan, 0.0)
    assert W.judge(DATES, [fake(lost)] + [fake(still)] * 30, TH)["verdict"] == "INSUFFICIENT"


def test_same_bars_as_the_first_gate_and_no_image_after_the_failure():
    first = json.loads((DRAFTS := Path(__file__).resolve().parents[2] / "experiments" / "registered" / "gate-mud-creek-v1.json").read_text())["spec"]["thresholds"]
    assert DRAFTS and all(TH[k] == first[k] for k in ("split", "min_passes_each_side", "ends_median_of", "min_moved_mm", "z", "beat_share", "min_controls"))
    assert G.listing_sha(TH["products"]) == TH["products_sha256"] and max(p["date"][:8] for p in TH["products"]) < TH["failed_on"]


def test_a_still_slide_with_a_noisy_wet_surface_does_not_pass():
    rng, hits = np.random.default_rng(8), 0
    pr = W.O.pairs(DATES, TH["max_step"], TH["max_gap_days"])
    late = DATES >= np.datetime64(TH["split"])
    still = [fake(np.cumsum(rng.normal(0, 1.5, len(DATES)))) for _ in range(30)]
    for _ in range(60):
        air = rng.normal(0, 1, len(DATES)) + late * rng.normal(0, 7, len(DATES))
        mm = np.array([air[j] - air[i] for i, j in pr])
        mm = (mm + W.O.CYCLE / 2) % W.O.CYCLE - W.O.CYCLE / 2
        mm = np.where(-mm < -W.O.UPHILL_MM, mm - W.O.CYCLE, mm)
        p, piece, _ = W.O.solve(len(DATES), pr, mm, np.ones(len(pr)))
        hits += W.judge(DATES, [{**fake(p), "piece": piece}] + still, TH)["verdict"] == "PASS"
    assert hits <= 9


def images(dates, before, after, split, n=60, seed=1):
    rng = np.random.default_rng(seed)
    t, ts = (dates - dates[0]).astype(float) / 365.25, float((split - dates[0]).astype(float)) / 365.25
    path = np.where(t < ts, before * t, before * ts + after * (t - ts))
    m = np.zeros((n, n), bool)
    m[22:38, 21:39] = True
    big = np.kron(m, np.ones(W.O.LOOKS))
    size = big.shape
    noise = lambda: rng.normal(size=size) + 1j * rng.normal(size=size)  # noqa: E731
    base = noise()
    z = np.array([(0.6 * base + 0.8 * noise()) * np.exp(1j * (rng.normal(0, 8) + big * p) / W.O.MM) for p in path])
    return z, [(m, W.O.ring_of(m, ~grow(m, 1), grow))]


def test_a_fast_run_up_from_images_passes_every_bar():
    z, shapes = images(DATES, -150, -450, np.datetime64(TH["split"]))
    r = W.O.measure(z, DATES, shapes, TH["max_step"], TH["max_gap_days"], TH["downhill_sign"])
    j = W.judge(DATES, r[:1] + [fake(np.cumsum(np.random.default_rng(k).normal(0, 1.5, len(DATES)))) for k in range(30)], TH)
    assert j["verdict"] == "PASS" and j["steadiness"] > 0.8
