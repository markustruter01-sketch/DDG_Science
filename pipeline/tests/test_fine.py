import numpy as np

from watchtower.lab import fine_sight as M
from watchtower.loaders import opera_disp_fine as F

X, Y = 300000.0 + 30 * np.arange(600), 4_000_000.0 - 30 * np.arange(600)


def ring(i, j, n):
    x, y = X[j] - 15, Y[i] + 15
    return [np.array([[x, y], [x + 30 * n, y], [x + 30 * n, y - 30 * n], [x, y - 30 * n], [x, y]])]


def names():
    from watchtower.suites.slow import held_out
    n = [f"wc{k}" for k in range(900, 960)]
    return [k for k in n if not held_out(k)][:2], [k for k in n if held_out(k)][0]


def test_grow_reaches_exactly_k():
    a = np.zeros((9, 9), bool)
    a[4, 4] = True
    assert F.grow(a, 2).sum() == 25 and F.grow(a, 2)[2, 2] and not F.grow(a, 2)[1, 4]


def test_layout_keeps_controls_off_every_slide_and_closed_ground():
    (me, other), shut = names()
    rings = {me: ring(100, 100, 12), other: ring(20, 200, 15), shut: ring(108, 108, 20)}
    lay = F.layout_site(me, rings, X, Y, np.array([[X[30], Y[220]]]))
    assert lay["window"] == [0, 256, 0, 256] and len(lay["pixels"][0]) == 144 - 16     # the overlap with the held-out slide is closed
    ii, jj = (np.array(v) for v in lay["pixels"])
    assert lay["moves"]
    for di, dj in lay["moves"]:
        a, b = ii + di, jj + dj
        for r0, c0, n in ((100, 100, 12), (20, 200, 15), (108, 108, 20), (220, 30, 1)):
            assert max(np.max([r0 - a, a - (r0 + n - 1)], 0).min(), 0) > 33 or max(np.max([c0 - b, b - (c0 + n - 1)], 0).min(), 0) > 33 \
                or np.maximum(np.max([r0 - a, a - (r0 + n - 1)], 0), np.max([c0 - b, b - (c0 + n - 1)], 0)).min() > 33
    assert not lay["ordinary"][108:128, 108:128].any() and not lay["ordinary"][220, 30]


def fake(move_mm, lay):
    d = np.full((600, 600), 0.050)
    ii, jj = (np.array(v) for v in lay["pixels"])
    d[ii, jj] += move_mm / 1000
    one = np.ones((600, 600))
    return {"displacement": d, "short_wavelength_displacement": d, "recommended_mask": one.astype(np.uint8), "phase_similarity": one * .8,
            "estimated_phase_quality": one * .7, "temporal_coherence": one * .9, "connected_component_labels": one.astype(np.uint16)}


def test_a_moving_slide_is_measured_against_its_ring_and_controls_stay_still():
    (me, _), _ = names()
    lay = F.layout_site(me, {me: ring(100, 100, 12)}, X, Y, np.zeros((0, 2)))
    f, px = F.from_file(fake(-20, lay), [(me, lay)])[me]
    k = F.FEATURES.index
    assert f[0, k("disp_q50")] - f[0, k("disp_ring")] == -200 and f[0, k("good")] == 1000 and f[0, k("similarity")] == 800
    assert (f[1:, k("disp_q50")] - f[1:, k("disp_ring")] == 0).all() and (px == 300).all()


def test_reads_are_kept_and_never_repeated(tmp_path):
    (me, _), _ = names()
    lay = F.layout_site(me, {me: ring(100, 100, 12)}, X, Y, np.zeros((0, 2)))
    rows = {("20160701T000000Z", s): F.from_file(fake(m, lay), [(me, lay)]) for s, m in (("20170701T000000Z", 5), ("20160801T000000Z", 1))}
    F._save(tmp_path / "F1.npz", rows)
    back = F._load(tmp_path / "F1.npz")
    assert set(back) == set(rows) and all((back[k][me][0] == rows[k][me][0]).all() for k in rows)
    with np.load(tmp_path / "F1.npz") as z:
        assert np.round(np.diff(M.series(M.table(z, me), 0, "headline", 1.0)), 3).tolist() == [4.0]


def test_fine_squares_sit_where_the_slide_is_and_show_its_movement():
    import pandas as pd

    from watchtower.lab import fine_view as V
    (me, _), _ = names()
    lay = F.layout_site(me, {me: ring(100, 100, 12)}, X, Y, np.zeros((0, 2)))
    days = pd.date_range("2017-01-01", periods=60, freq="12D")
    out = [F.from_file(fake(-0.5 * n, lay), [(me, lay)])[me] for n in range(60)]
    z = {me + "_f": np.stack([o[0] for o in out]), me + "_p": np.stack([o[1] for o in out])}
    d = V.slide(z, me, lay, (0, 0), days.values.astype("datetime64[D]"), ["20161220T000000Z"] * 60, [t.strftime("%Y%m%dT000000Z") for t in days])
    assert d["size_m"] == 30 and min(d["rows"]) == 100 and max(d["cols"]) == 111 and len(d["rows"]) == 144
    assert d["quarters"][0] == "2017-01" and d["mm"][-1][0] < -20
