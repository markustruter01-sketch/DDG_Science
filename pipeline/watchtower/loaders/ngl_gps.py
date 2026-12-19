"""Nevada Geodetic Laboratory GPS: station catalogue plus checked daily position series.

Owner decision (18 Dec 2026): use for analysis, cite Blewitt et al. 2018 and each
station's own citation, and never re-share raw series. So this loader publishes the
station catalogue and per-station check summaries only. Series values stay in the
run and are not written to the public data branch.

File layout read from the live service on 18 Dec 2026 (ngl.acn.IGS20.txt and probes):
  station list   NGLStationPages/DataHoldings.txt  (header: Sta Lat Long Hgt X Y Z Dtbeg Dtend Dtmod NumSol StaOrigName)
  daily series   gps_timeseries/IGS20/tenv3/IGS20/<STA>.tenv3  (one header line, 23 columns, metres)
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import pandas as pd

from watchtower.checks import require_pass, run_checks
from watchtower.fetch import get
from watchtower.series import SignalSeries
from watchtower.sources import require_loadable

SOURCE_ID = "ngl_gps"
BASE = "https://geodesy.unr.edu/"
HOLDINGS = BASE + "NGLStationPages/DataHoldings.txt"
SERIES = BASE + "gps_timeseries/IGS20/tenv3/IGS20/{sta}.tenv3"

# First proving ground (roadmap 5.10 default): a rectangle around California. Not the state border.
REGION = {"name": "california-box", "lat": (32.5, 42.0), "lon": (-124.5, -114.0)}
# Politeness cap: series downloaded per run. PROPOSED, not read from any NGL rule.
MAX_SERIES_PER_RUN = 100

HOLDINGS_COLS = ["sta", "lat", "lon", "height_m", "x", "y", "z", "begin", "end", "modified", "num_solutions"]
TENV3_COLS = ["site", "date", "decyear", "mjd", "week", "dow", "reflon", "e0", "east", "n0", "north",
              "u0", "up", "ant", "sig_e", "sig_n", "sig_u", "corr_en", "corr_eu", "corr_nu", "lat", "lon", "height"]


BAD_DAY_M = 1.0  # PROPOSED: a daily position more than 1 m from the station's median is a bad solution, not ground motion


def clean_days(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Drop bad daily solutions. Returns (kept rows, number dropped). Nothing is altered or filled.

    Found by the 20 Dec 2026 audit: station SAWC has one day (in 2022-2026) solved about 4 km away with a
    different reference longitude. A plain least-squares rate over that window came out at -123 mm/yr east
    against a true -20. A day is dropped when its reference longitude differs from the station's usual one,
    or any of east/north/up is more than BAD_DAY_M from that component's median over the record.
    """
    ok = df.reflon.round(4) == df.reflon.round(4).mode().iloc[0]
    for c0, c in (("e0", "east"), ("n0", "north"), ("u0", "up")):
        tot = df[c0] + df[c]
        ok &= (tot - tot.median()).abs() <= BAD_DAY_M
    return df[ok], int((~ok).sum())


def parse_holdings(raw: bytes) -> pd.DataFrame:
    lines = raw.decode("utf-8").splitlines()
    if not lines or not lines[0].startswith("Sta"):
        raise RuntimeError(f"{SOURCE_ID}: station list header changed: {lines[:1]}")
    rows = [re.split(r"\s+", ln.strip(), maxsplit=11)[:11] for ln in lines[1:] if ln.strip()]
    df = pd.DataFrame(rows, columns=HOLDINGS_COLS)
    for c in ("lat", "lon", "height_m", "num_solutions"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["lon"] = ((df["lon"] + 180) % 360) - 180  # some files use 0-360
    return df.drop(columns=["x", "y", "z"])


def parse_tenv3(raw: bytes, sta: str) -> pd.DataFrame:
    text = raw.decode("utf-8")
    first = text.split("\n", 1)[0]
    if not first.startswith("site"):
        raise RuntimeError(f"{SOURCE_ID} {sta}: series header changed: {first[:60]}")
    df = pd.read_csv(io.StringIO(text), sep=r"\s+", skiprows=1, header=None, names=TENV3_COLS)
    df["date"] = pd.to_datetime(df["date"], format="%y%b%d", errors="coerce")
    return df


def to_series(df: pd.DataFrame, sta: str) -> list[SignalSeries]:
    """East, north and up in mm, relative to the station's first day. Nothing is filled or smoothed."""
    dates = tuple(d.date().isoformat() for d in df["date"])
    out = []
    for comp, whole, frac in (("east", "e0", "east"), ("north", "n0", "north"), ("up", "u0", "up")):
        mm = (df[whole] + df[frac]) * 1000.0
        mm = mm - mm.iloc[0]
        out.append(SignalSeries(site_id=f"gps-{sta}", source_id=SOURCE_ID, kind="gps_position", units="mm",
                                dates=dates, values=tuple(round(v, 3) for v in mm), sensor="GPS",
                                reference_point="station's first day",
                                meta={"component": comp, "frame": "IGS20"}))
    return out


def in_region(df: pd.DataFrame) -> pd.DataFrame:
    (a, b), (c, d) = REGION["lat"], REGION["lon"]
    return df[df.lat.between(a, b) & df.lon.between(c, d)]


def load(out_dir: Path, fetch=get) -> dict:
    require_loadable(SOURCE_ID)
    stations = parse_holdings(fetch(HOLDINGS))
    require_pass(run_checks(stations, SOURCE_ID, key=["sta"], numeric_cols=["lat", "lon", "num_solutions"]))
    cat = out_dir / "catalogues" / f"{SOURCE_ID}_stations.csv"
    cat.parent.mkdir(parents=True, exist_ok=True)
    stations.sort_values("sta").to_csv(cat, index=False)

    summ_path = out_dir / "summaries" / f"{SOURCE_ID}_series_checks.csv"
    done = pd.read_csv(summ_path, dtype={"sta": str}) if summ_path.exists() else pd.DataFrame()
    seen = set(done.loc[done["passed"].astype(bool), "sta"]) if len(done) else set()  # failures are retried
    todo = in_region(stations)
    todo = todo[~todo.sta.isin(seen)].sort_values("num_solutions", ascending=False).head(MAX_SERIES_PER_RUN)

    rows = []
    for sta in todo.sta:
        try:
            df = parse_tenv3(fetch(SERIES.format(sta=sta)), sta)
            rep = run_checks(df, SOURCE_ID, key=["date"], date_col="date",
                             numeric_cols=["e0", "east", "n0", "north", "u0", "up"])
            if rep.passed:
                to_series(df, sta)  # proves the series fits the common shape
            gaps = df["date"].diff().dt.days.max() if len(df) > 1 else None
            rows.append({"sta": sta, "region": REGION["name"], "days": rep.rows, "first": rep.date_min,
                         "last": rep.date_max, "longest_gap_days": gaps, "passed": rep.passed,
                         "problem": "; ".join(rep.failures)})
        except Exception as e:  # recorded per station, never hidden
            rows.append({"sta": sta, "region": REGION["name"], "passed": False, "problem": f"{type(e).__name__}: {e}"})
    new = pd.DataFrame(rows)
    summ_path.parent.mkdir(parents=True, exist_ok=True)
    total = pd.concat([done, new]).drop_duplicates("sta", keep="last").sort_values("sta")
    total.to_csv(summ_path, index=False)
    return {"source_id": SOURCE_ID, "stations_catalogued": len(stations),
            "stations_in_region": len(in_region(stations)), "series_checked_this_run": len(new),
            "stations_passed_total": int(total["passed"].sum()) if len(total) else 0,
            "stations_failed_total": int((~total["passed"].astype(bool)).sum()) if len(total) else 0}
