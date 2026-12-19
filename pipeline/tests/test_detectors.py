import numpy as np

from watchtower.detectors import evaluate as E
from watchtower.detectors.v0 import speed_change
from watchtower.suites.factory import Series, synthetic


def _quiet(seed=0, n=150):
    rng = np.random.default_rng(seed)
    d = np.datetime64("2018-01-01") + np.arange(n) * np.timedelta64(12, "D")
    return Series(f"q{seed}", "quiet", "none", 10.0, 10.0, 1, d, 0.02 * np.arange(n) + rng.normal(0, 3, n), quiet_until=d[-1])


def test_calibrated_threshold_meets_budget_and_big_synthetic_is_caught():
    quiet = [_quiet(i) for i in range(20)]
    syn = synthetic(quiet)
    scored = [(s, *E.scores(s, speed_change)) for s in quiet + syn]
    thr = E.calibrate(scored, budget_per_site_year=0.5)
    res = E.score_set(scored, thr)
    assert res["quiet"]["alarms_per_site_year"] <= 0.5
    assert res["synthetic"]["40"]["hits"] >= res["synthetic"]["5"]["hits"]
    assert res["synthetic"]["40"]["hits"] / res["synthetic"]["40"]["suites"] > 0.5


def test_alarm_that_stays_on_counts_once():
    d = np.datetime64("2020-01-01") + np.arange(5) * np.timedelta64(12, "D")
    n, _ = E.quiet_alarms(d, np.array([0, 5, 5, 5, 0.0]), d[-1], 1.0)
    assert n == 1


def test_ledger_step_writes_once_per_new_date(tmp_path, monkeypatch):
    from watchtower.detectors import phase3
    q = _quiet(1)
    monkeypatch.setattr(phase3, "all_series", lambda d: [q])
    a = phase3.ledger_step(tmp_path, "speed_change/v0", 3.0, "test")
    b = phase3.ledger_step(tmp_path, "speed_change/v0", 3.0, "test")
    assert a["ledger_entries_added"] == 1 and b["ledger_entries_added"] == 0 and b["ledger_entries"] == 1


def test_own_history_rank_uses_past_only_and_flags_the_unusual():
    sc = np.concatenate([np.linspace(1, 2, 30), [9.0, 1.5]])
    r = E.own_history_rank(sc)
    assert np.isnan(r[:E.MIN_HISTORY]).all() and r[30] == max(r[E.MIN_HISTORY:]) and r[31] < r[30]
    sc2 = sc.copy(); sc2[31] = 100.0  # a later value must not change an earlier score
    assert E.own_history_rank(sc2)[30] == r[30]
