import numpy as np

from watchtower.loaders.opera_disp_fine import grow
from watchtower.radar import own as O

RNG = np.random.default_rng(4)


def scene(speed_mm_yr, n=40, gap=12, decor=0.5, air_mm=6.0):
    """Speckle that partly changes each pass, a sheet of air that shifts all ground alike, and a 10 x 10 cell slide."""
    r, c = 60 * 3, 60 * 6
    dates = np.datetime64("2017-01-01") + gap * np.arange(n)
    slide = np.zeros((60, 60), bool)
    slide[25:35, 25:35] = True
    big = np.kron(slide, np.ones(O.LOOKS, bool))
    base = RNG.normal(size=(r, c)) + 1j * RNG.normal(size=(r, c))
    z = []
    for k in range(n):
        towards = RNG.normal(0, air_mm) + big * speed_mm_yr * gap * k / 365.25
        noise = RNG.normal(size=(r, c)) + 1j * RNG.normal(size=(r, c))
        z.append((base * np.sqrt(decor) + noise * np.sqrt(1 - decor)) * np.exp(1j * towards / O.MM))
    open_ = ~grow(slide, 1)
    still = np.zeros_like(slide)
    still[5:15, 40:50] = True
    return np.array(z), dates, [(slide, O.ring_of(slide, open_, grow)), (still, O.ring_of(still, open_, grow))]


def test_speed_and_sign_come_back_and_still_ground_stays_still():
    for v in (-230.0, -40.0, 60.0):
        a, b = O.measure(*scene(v))
        assert abs(a["speed"] - v) < 6 and abs(b["speed"]) < 6, (v, a["speed"], b["speed"])


def test_a_slide_past_the_limit_is_flagged_ambiguous():
    a, b = O.measure(*scene(-400.0))
    assert a["ambiguous"] > 0.5 > 0.1 > b["ambiguous"]


def test_long_pairs_are_put_on_the_right_cycle_and_breaks_stay_broken():
    pr = [(0, 1), (1, 2), (0, 2), (3, 4)]
    p, piece, _ = O.solve(5, pr, np.array([-10.0, -11.0, -21.0 + O.CYCLE, 5.0]), np.ones(4))
    assert np.allclose(p, [0, -10, -21, 0, 5]) and piece.tolist() == [0, 0, 0, 1, 1]


def test_speed_across_pieces_ignores_their_unknown_offsets():
    d = np.datetime64("2017-01-01") + 12 * np.arange(40)
    p = -100 * (12 * np.arange(40)) / 365.25
    q = np.repeat([0, 1], 20)
    assert abs(O.line(d, p + 500 * q, q)[0] + 100) < 1e-6


def test_seen_rule_needs_direction_both_years_and_distance_from_still_ground():
    from watchtower.lab import own_sight as W
    still = [{"v": v, "a": v, "b": v} for v in (-6, -3, 0, 2, 5, 1, -2)]
    assert W.seen({"v": -60, "a": -40, "b": -80}, still, -0.8)[0]
    assert not W.seen({"v": -60, "a": 10, "b": -130}, still, -0.8)[0]
    assert not W.seen({"v": 60, "a": 60, "b": 60}, still, -0.8)[0]
    wet = [{"v": v - 50, "a": v - 50, "b": v - 50} for v in (-6, -3, 0, 2, 5, 1, -2)]      # everything drifts: not a slide
    assert not W.seen({"v": -58, "a": -58, "b": -58}, wet, -0.8)[0]


def test_reading_downhill_keeps_fast_slides_right_and_still_ground_still():
    (slide, still) = O.measure(*scene(-480.0), downhill=-1)
    assert abs(slide["speed"] + 480) < 15 and abs(still["speed"]) < 6


def test_pure_noise_never_looks_like_downhill_movement():
    z, d, shapes = scene(0.0)
    m = np.kron(shapes[0][0], np.ones(O.LOOKS, bool))
    z = np.where(m, RNG.normal(size=z.shape) + 1j * RNG.normal(size=z.shape), z)
    slide = O.measure(z, d, shapes, downhill=-1)[0]
    assert np.isfinite(slide["position"]).sum() < 8 and np.isnan(slide["speed"])
