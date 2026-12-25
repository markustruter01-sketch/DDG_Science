import numpy as np
import pandas as pd

from watchtower.lab import alpha as A


def world(real: bool, seed=0):
    """120 slides, 10 years. If real, an unexplained speed-up in one year doubles the next year's speed."""
    rng, rows = np.random.default_rng(seed), []
    rain = {y: rng.uniform(300, 1500) for y in range(2017, 2027)}
    for s in range(120):
        usual, push = rng.uniform(15, 40), 0.0
        for y in range(2017, 2027):
            new = usual * 1.2 if rng.random() < 0.15 else 0.0
            speed = usual * (1 + 0.5 * (rain[y] / 900 - 1)) + new + (push * 1.5 if real else 0) + rng.normal(0, 2)
            push = new
            rows.append({"site": f"s{s}", "block": f"b{s // 2}", "frame": s % 4, "year": y, "speed": speed, "quality": 1 + rng.normal(0, .02), "rain": rain[y] * rng.uniform(.9, 1.1)})
    return pd.DataFrame(rows)


def test_alpha_is_found_when_it_exists_and_not_when_it_does_not():
    good = A.summary(A.scored(world(True)), draws=100)
    none = A.summary(A.scored(world(False)), draws=100)
    assert good["auc"]["alpha"]["value"] > 0.75 and abs(none["auc"]["alpha"]["value"] - 0.5) < 0.12
    assert not none["beats_better_baseline"]["dark"]["signal"]


def test_scores_never_use_the_next_year():
    d = world(True)
    a = A.scored(d)
    d2 = d.copy()
    d2.loc[d2.year >= 2024, "speed"] *= 3
    b = A.scored(d2)
    same = a.year <= 2023
    assert np.allclose(a[same][["alpha", "dark", "rain", "last_speed"]], b[same][["alpha", "dark", "rain", "last_speed"]])


def test_water_year():
    assert A.water_year(np.array(["2016-09-30", "2016-10-01", "2017-01-05"], "datetime64[D]")).tolist() == [2016, 2017, 2017]
