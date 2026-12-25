import numpy as np

from watchtower.lab import crash_maths as C


def test_units_are_read_only_when_stated():
    assert [C.unit(h) for h in ("P4 (mm)", "cm", "displ_2_cm", "Pt 1 (m)", "y", "Pt1", "Displacement")] == [1, 10, 10, 1000, None, None, None]


def test_long_slow_run_up_is_seen_and_a_fast_one_is_not():
    day = np.arange(0, 301.0)
    slow = 0.05 * day + 60 * np.exp((day - 300) / 40)
    fast = 0.05 * day + 5000 * np.exp((day - 300) / 3)
    r = np.random.default_rng(0)
    a, b = C.satellite(day, slow, 12, r), C.satellite(day, fast, 12, r)
    assert a["alarm"] and not b["alarm"] and a["passes"] >= 24
    assert C.run_up_days(day, slow) > 60 > 35 > C.run_up_days(day, fast)
