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
    p, _ = O.solve(5, pr, np.array([-10.0, -11.0, -21.0 + O.CYCLE, 5.0]), np.ones(4))
    assert np.allclose(p[:3], [0, -10, -21]) and np.isnan(p[3:]).all()
