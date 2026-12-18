import math

import numpy as np

from watchtower.radar import cmr, disp


def test_latest_versions_keeps_highest_version_then_newest_generation():
    g = lambda v, gen, sec="20170115T000000Z": {"frame": 1, "ref": "20160707T000000Z", "sec": sec, "version": v, "gen": gen}
    out = cmr.latest_versions([g("1.0", "20250101T000000Z"), g("1.0", "20250601T000000Z"), g("0.9", "20260101T000000Z")])
    assert len(out) == 1 and out[0]["gen"] == "20250601T000000Z"


def test_name_pattern_reads_live_granule_name():
    m = cmr.NAME.match("OPERA_L3_DISP-S1_IW_F16942_VV_20160707T015033Z_20170115T015033Z_v1.0_20250617T175432Z")
    assert m["frame"] == "16942" and m["ref"] == "20160707T015033Z" and m["version"] == "1.0"


def test_inside_polygon():
    sq = [(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]
    assert cmr.inside(0.5, 0.5, sq) and not cmr.inside(1.5, 0.5, sq)


def test_rebase_adds_last_value_of_previous_ministack():
    refs = ["A", "A", "B", "B"]
    assert disp.rebase(refs, [1.0, 2.0, 0.5, 1.0]) == [1.0, 2.0, 2.5, 3.0]


def test_rebase_gap_at_boundary_stays_missing():
    out = disp.rebase(["A", "A", "B"], [1.0, math.nan, 0.5])
    assert out[0] == 1.0 and math.isnan(out[1]) and math.isnan(out[2])


def test_window_stats_uses_good_pixels_only():
    d = np.array([[1, 2, 3], [4, 5, 6], [7, 8, np.nan]], dtype=float)
    m = np.array([[1, 1, 0], [1, 1, 1], [0, 1, 1]])
    med, centre, n = disp.window_stats(d, m)
    assert centre == 5 and n == 6 and med == np.median([1, 2, 4, 5, 6, 8])


def test_rebase_breaks_when_a_joining_product_is_missing():
    out = disp.rebase(["A", "A", "C", "C"], [1.0, 2.0, 0.5, 1.0], secs=["B", "C2", "D", "E"])
    assert out[:2] == [1.0, 2.0] and all(math.isnan(v) for v in out[2:])
    ok = disp.rebase(["A", "A", "C", "C"], [1.0, 2.0, 0.5, 1.0], secs=["B", "C", "D", "E"])
    assert ok == [1.0, 2.0, 2.5, 3.0]
