"""The live league: many mathematical ideas forecast the same ground, before the radar exists. Forward only.

Rules: experiments/registered/forecast-league-v2.json (locked before the first forecast). Ground: the blocks read by
watchtower.loaders.opera_disp_live. Two cells per block: the slide's own cell, and one ordinary cell at least 1 km from every
mapped slide. Value: the cell minus its block's background, chained by segment (watchtower.accuracy.slow_sight.site_series).
Each new radar date in a frame, every model forecasts every cell; one chained line per cell and date in
ledger/live-forecasts.jsonl. The same line holds the failure-shape filter's score, so its alarms are also on record beforehand.

A forecast can only be scored on the same unbroken piece of the radar chain: if the piece ends first, it is counted as lost.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import warnings
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd

from watchtower.accuracy import slow_sight as S
from watchtower.lab import detector_league as dl
from watchtower.lab.detector_league import matched_filter
from watchtower.ledger import chain
from watchtower.loaders.opera_disp_live import OUT as LIVE
from watchtower.loaders.opera_disp_live import blocks

LEAGUE = "forecast-league-v2"
HORIZONS = (12, 36, 90, 180)
TRUTH_DAYS = 6
MIN_DATES = 60
CHAIN = Path("ledger") / "live-forecasts.jsonl"
DIGESTS = Path("ledger") / "live-forecast-digests"
OUT = Path("results") / "forecast-league-live.json"
REQUIRED = ("league", "frame", "block", "cell", "kind", "origin", "values_mm")
H = np.array(HORIZONS, float)
STEP = 12.0


# ---- the entrants. Each takes past days t (last = now) and values y, and returns one value per horizon.

def nothing_changes(t, y):
    return np.full(len(H), np.median(y[-3:]))


def same_speed(t, y):
    m = t > t[-1] - 365.25
    return np.polyval(np.polyfit(t[m], y[m], 1), t[-1] + H) if m.sum() >= 10 else None


def robust_speed(t, y):
    """Theil-Sen: the median of all pairwise slopes, so a few wild dates cannot pull it."""
    m = t > t[-1] - 730
    a, b = t[m], y[m]
    i, j = np.triu_indices(len(a), 1)
    k = np.median((b[j] - b[i]) / (a[j] - a[i]))
    return np.median(b - k * a) + k * (t[-1] + H)


def fading_speed(t, y):
    """Damped trend (Gardner-McKenzie): the recent pace carries on but fades, halving every 90 days."""
    s = same_speed(t, y)
    if s is None:
        return None
    v = (s[1] - s[0]) / (H[1] - H[0])
    tau = 90 / np.log(2)
    return np.median(y[-3:]) + v * tau * (1 - np.exp(-H / tau))


def seasons(t, y):
    """Trend plus a yearly wave."""
    if t[-1] - t[0] < 730:
        return None
    w = 2 * np.pi / 365.25
    X = lambda x: np.column_stack([np.ones(len(x)), x, np.sin(w * x), np.cos(w * x)])  # noqa: E731
    c, *_ = np.linalg.lstsq(X(t - t[-1]), y, rcond=None)
    r = np.median((y - X(t - t[-1]) @ c)[-3:])
    return X(H) @ c + r


def _grid(t, y):
    """Regular 12-day steps ending now."""
    n = int((t[-1] - t[0]) // STEP)
    x = t[-1] - STEP * np.arange(n, -1, -1)
    return np.interp(x, t, y)


def look_alike(t, y):
    """Chaos (Sugihara simplex): find the 8 past moments whose last 60 days looked most like now, and copy what came next."""
    g = _grid(t, y)
    E, k = 5, np.round(H / STEP).astype(int)
    N = len(g)
    if N < E + k[-1] + 20:
        return None
    idx = np.arange(E, N - k[-1])
    lag = lambda i: g[i - E + 1:i + 1] - g[i]  # noqa: E731
    d = np.array([np.linalg.norm(lag(i) - lag(N - 1)) for i in idx])
    top = np.argsort(d)[:8]
    w = np.exp(-d[top] / (d[top][0] + 1e-6))
    return g[-1] + np.array([np.sum(w * (g[idx[top] + s] - g[idx[top]])) / w.sum() for s in k])


def reservoir(t, y):
    """Echo-state network: a fixed random tangle of 60 nodes listens to the steps; only a ridge read-out is fitted."""
    g = _grid(t, y)
    k = np.round(H / STEP).astype(int)
    d = np.diff(g)
    if len(d) < k[-1] + 40:
        return None
    rng = np.random.default_rng(7)
    W = rng.normal(size=(60, 60)) * (rng.random((60, 60)) < 0.1)
    W *= 0.9 / max(abs(np.linalg.eigvals(W)))
    Wi, sc, x, X = rng.uniform(-0.5, 0.5, 60), d.std() + 1e-6, np.zeros(60), []
    for v in d:
        x = np.tanh(W @ x + Wi * v / sc)
        X.append(np.append(x, 1.0))
    X, out = np.array(X), []
    for s in k:
        A, b = X[10:-s], g[1 + s:][10:] - g[1:-s][10:]
        w = np.linalg.solve(A.T @ A + 10.0 * np.eye(61), A.T @ b)
        out.append(g[-1] + X[-1] @ w)
    return np.array(out)


MODELS = {"nothing_changes": nothing_changes, "same_speed": same_speed, "robust_speed": robust_speed, "fading_speed": fading_speed,
          "seasons": seasons, "look_alike": look_alike, "reservoir": reservoir}
ENTRANTS = [*MODELS, "crowd"]        # crowd = the median of the other entrants


def predict(t, y) -> dict[str, list[float]]:
    out = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for n, fn in MODELS.items():
            v = fn(t, y)
            if v is not None and np.all(np.isfinite(v)):
                out[n] = [round(float(x), 1) for x in v]
    out["crowd"] = [round(float(x), 1) for x in np.median(np.array(list(out.values())), axis=0)]
    return out


# ---- the ground

def cells(data_dir: Path, live: bool = True):
    """live=False: the frozen history alone, for the practice run. Yield (frame, block id, kind, (i, j), days, mm, reference segment ids, dates) for every watched cell with live radar."""
    from watchtower.loaders.opera_disp_slow import OUT as SLOW
    th = json.loads((S.REG_DIR / f"{S.ID}.json").read_text())["spec"]["thresholds"]
    choice = json.loads((data_dir / SLOW / "frames.json").read_text())
    inv = pd.read_csv(data_dir / S.CONTEXT)
    boxes = [(r.min_lon, r.min_lat, r.max_lon, r.max_lat) for r in inv.itertuples() if pd.notna(r.min_lon)]
    for f, pts in sorted(blocks(choice).items()):
        names, meta, grids = [p[0] for p in pts], [], []
        if live and not (data_dir / LIVE / f"F{f}.csv.gz").exists():
            continue
        for root in (SLOW, LIVE) if live else (SLOW,):
            p = data_dir / root / f"F{f}.csv.gz"
            m = pd.read_csv(p, dtype={k: str for k in ("sta", "reference", "secondary", "generated", "version")})
            keep = m.sta.isin(names).to_numpy()
            with np.load(p.with_name(p.name.replace(".csv.gz", ".npz"))) as z:
                grids.append(z["displacement"][keep])
            meta.append(m[keep])
        meta, grids = pd.concat(meta, ignore_index=True), np.concatenate(grids)
        for name in names:
            ch = choice["by_site"][name]
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ss = S.site_series(meta[meta.sta == name], grids, th, tuple(ch["site_cell"]))
            quiet = None
            for i in range(15, -1, -1):                      # the ordinary cell: the far corner first, fixed order
                for j in range(15, -1, -1):
                    lo, la = S.cell_lonlat(ch["lon"], ch["lat"], ss, i, j, ss["pixel_m"])
                    if quiet is None and min(S.bbox_distance_m(lo, la, b) for b in boxes) >= 1000 \
                            and np.isfinite(ss["cells"][(i, j)][0]).mean() > 0.9:
                        quiet = (i, j)
            for kind, c in (("slide", ss["site_cell"]), ("ordinary", quiet)):
                if c is None:
                    continue
                v, seg = ss["cells"][c]
                ok = np.isfinite(v)
                if ok.sum() < MIN_DATES:
                    continue
                yield f, f"{f}:{ch['block_row']}:{ch['block_col']}", kind, c, ss["dates"][ok], v[ok], seg[ok]


PIN = S.REG_DIR.parent / "pins" / f"{LEAGUE}.json"


def code_pin() -> str:
    """Hash of everything that turns a radar series into a forecast (audit 24 Dec 2026, F3). It must match the pin taken from the
    code as it stood at the lock (commit 20740ec): a changed forecaster is a new league, not this one."""
    parts = [str((HORIZONS, MIN_DATES, STEP, ENTRANTS, dl.RUNUP))]
    parts += [inspect.getsource(f) for f in (_grid, *MODELS.values(), predict, cells, matched_filter, dl._noise, S.site_series, blocks)]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def _entries(data_dir: Path) -> list[dict]:
    p = data_dir / CHAIN
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def issue(data_dir: Path) -> int:
    """Forecast from the newest radar date of every cell that is not on the chain yet."""
    if not (S.REG_DIR / f"{LEAGUE}.json").exists():
        return 0
    pin = code_pin()
    if pin != json.loads(PIN.read_text())["code_sha256"]:
        raise RuntimeError(f"{LEAGUE}: the forecasting code changed after the lock; no forecast issued")
    done = {(e["payload"]["block"], e["payload"]["kind"], e["payload"]["origin"]) for e in _entries(data_dir)}
    new = []
    for f, b, kind, c, dates, v, seg in cells(data_dir):
        o = str(dates[-1])
        now = seg == seg[-1]
        if (b, kind, o) in done or now.sum() < MIN_DATES:
            continue
        t = (dates[now] - dates[-1]).astype(float)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fs = matched_filter(t, v[now], None, None)
        new.append({"league": LEAGUE, "frame": f, "block": b, "cell": [int(c[0]), int(c[1])], "kind": kind, "origin": o, "code": pin[:12],
                    "last_mm": round(float(v[-1]), 1), "values_mm": predict(t, v[now]),
                    "failure_shape_score": round(float(fs), 3) if np.isfinite(fs) else None})
    if new:
        chain.append_many(data_dir / CHAIN, new, REQUIRED)
        chain.write_digest(data_dir / CHAIN, data_dir / DIGESTS)
    return len(new)


def sign_p(k: int, n: int) -> float:
    """Two-sided exact sign test."""
    k = max(k, n - k)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k, n + 1)) / 2 ** n) if n else 1.0


def score(data_dir: Path) -> dict:
    """Compare CHANGE since the origin date, forecast against radar, so a re-made chain offset cannot fake a miss."""
    E = _entries(data_dir)
    ground = {(b, k): (dates, v, seg) for _, b, k, _, dates, v, seg in cells(data_dir)} if E else {}
    miss, lost, waiting = {}, 0, []
    for e in E:
        p = e["payload"]
        got = ground.get((p["block"], p["kind"]))
        o = np.datetime64(p["origin"])
        for h_i, h in enumerate(HORIZONS):
            tgt = o + np.timedelta64(h, "D")
            if got is None or got[0][-1] < tgt + np.timedelta64(TRUTH_DAYS, "D"):
                waiting.append(str(tgt))
                continue
            dates, v, seg = got
            at = np.nonzero(dates == o)[0]
            m = np.abs((dates - tgt).astype(int)) <= TRUTH_DAYS
            if len(at):
                m &= seg == seg[at[0]]
            if not len(at) or not m.any():
                lost += 1
                continue
            true = float(np.median(v[m]) - v[at[0]])
            for n, val in p["values_mm"].items():
                miss.setdefault((h, n), {}).setdefault((p["block"], p["kind"]), {})[p["origin"]] = abs(val[h_i] - p["last_mm"] - true)
    table = []
    for h in HORIZONS:
        base = miss.get((h, "nothing_changes"), {})
        for n in ENTRANTS:
            mine = miss.get((h, n), {})
            allm = [x for d in mine.values() for x in d.values()]
            blk: dict[str, list] = {}
            for (b, k), d in mine.items():
                blk.setdefault(b.split(":")[0], [])       # one vote per radar frame: blocks in a frame share their weather
                blk[b.split(":")[0]].extend(base[(b, k)][o] - x for o, x in d.items() if o in base.get((b, k), {}))
            w = [np.mean(x) for x in blk.values() if x and np.mean(x) != 0]
            wins, p = int(sum(x > 0 for x in w)), None
            if n != "nothing_changes" and w:
                p = round(sign_p(wins, len(w)), 4)
            table.append({"days_ahead": h, "model": n, "scored": len(allm), "typical_miss_mm": round(float(np.median(allm)), 2) if allm else None,
                          "frames": len(w), "frames_won": wins if n != "nothing_changes" else None, "p": p})
    doc = {"league": LEAGUE, "lines_on_the_chain": len(E), "forecasts_issued": sum(len(e["payload"]["values_mm"]) * len(HORIZONS) for e in E),
           "forecasts_scored": sum(r["scored"] for r in table), "horizon_checks_lost_to_a_broken_chain": lost,
           "blocks_watched": len({e["payload"]["block"] for e in E}), "first_issued_at": E[0]["written_at"] if E else None,
           "newest_radar_date": max((e["payload"]["origin"] for e in E), default=None), "next_target_to_score": min(waiting, default=None),
           "failure_shape": alarm_table(data_dir, E), "table": table,
           "note": "Forward only. No model is called better until it meets the bar in the registration."}
    p = data_dir / OUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc


def alarm_table(data_dir: Path, E: list[dict]) -> dict:
    lv = json.loads((S.REG_DIR / f"{LEAGUE}.json").read_text())["spec"]["thresholds"]["failure_shape_level"]
    hot = [e["payload"] for e in E if (e["payload"]["failure_shape_score"] or 0) >= lv]
    return {"level": lv, "checks": sum(e["payload"]["failure_shape_score"] is not None for e in E), "over_the_level": len(hot),
            "cells_over": len({(p["block"], p["kind"]) for p in hot}), "status": "unvalidated: logged, never sent as an alert"}


PRACTICE = Path("results") / "experiments" / "forecast_practice_v1.json"


def practice(data_dir: Path) -> dict:
    """Dress rehearsal on history already opened: hide everything after a date, forecast, compare. Never evidence for a claim."""
    miss: dict[tuple, dict] = {}
    n = 0
    for _, b, kind, _, dates, v, seg in cells(data_dir, live=False):
        for back in (200, 565, 930):                     # three hidden starts, a year apart
            k = int(np.searchsorted(dates, dates[-1] - np.timedelta64(back, "D")))
            now = np.nonzero(seg[:k + 1] == seg[k])[0]
            if k < MIN_DATES or len(now) < MIN_DATES:
                continue
            n += 1
            pr = predict((dates[now] - dates[k]).astype(float), v[now])
            for i, h in enumerate(HORIZONS):
                m = (np.abs((dates - dates[k]).astype(int) - h) <= TRUTH_DAYS) & (seg == seg[k])
                if m.any():
                    for name, val in pr.items():
                        miss.setdefault((h, name), {}).setdefault(b.split(":")[0], []).append((kind, abs(val[i] - np.median(v[m])),
                                                                                              abs(pr["nothing_changes"][i] - np.median(v[m]))))
    table = []
    for h in HORIZONS:
        for name in ENTRANTS:
            fr = miss.get((h, name), {})
            x = [r for d in fr.values() for r in d]
            w = [np.mean([r[2] - r[1] for r in d]) for d in fr.values()]
            table.append({"days_ahead": h, "model": name, "tried": len(x), "frames": len(fr), "frames_won": int(sum(q > 0 for q in w)),
                          **{f"typical_miss_mm_{k}": round(float(np.median([r[1] for r in x if r[0] == k])), 2) for k in ("slide", "ordinary")
                             if any(r[0] == k for r in x)}})
    doc = {"title": "Forecast practice", "kind": "measurement (history already opened)", "starts": n, "table": table,
           "note": "A rehearsal on known history. The live league decides."}
    p = data_dir / PRACTICE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc
