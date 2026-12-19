"""NASA OPERA DISP-S1 around a known earthquake, at checked GPS stations: input for the known-earthquake check.

For each registered check under idea "known-earthquake-check": every DISP-S1 frame covering the
last listed event's epicentre; checked Nevada Geodetic Lab stations within the registered radius
and inside the frame; every product whose secondary date lies from (first event - window - 60 days)
to (last event + window + 60 days), so ministacks that start inside the window can be chained.
Same 3x3 windows and look vectors as the pilot loader. Writes radar/quake/<check id>/.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from watchtower.accuracy import quake
from watchtower.experiments import registry as experiments
from watchtower.loaders.opera_disp_s1 import COLUMNS, LOS_COLUMNS, SHORT_NAME, WORKERS, _write_csv_gz, read_frame_los, read_product
from watchtower.radar import cmr
from watchtower.sources import require_loadable

SOURCE_ID = "opera_disp_s1"
MARGIN_DAYS = 60
MAX_READS_PER_RUN = 400  # PROPOSED: keeps one run well inside the job's time limit; the rest wait for the next run


def checked_stations(data_dir: Path) -> pd.DataFrame:
    cat = pd.read_csv(data_dir / "catalogues" / "ngl_gps_stations.csv", dtype={"sta": str})
    chk = pd.read_csv(data_dir / "summaries" / "ngl_gps_series_checks.csv", dtype={"sta": str})
    return cat[cat.sta.isin(chk.loc[chk.passed.astype(bool), "sta"])]


def load(out_dir: Path, search=cmr.search, reader=read_product, los_reader=read_frame_los, workers: int = WORKERS) -> dict:
    require_loadable(SOURCE_ID)
    t0, reports = time.time(), []
    for p in sorted(quake.REG_DIR.glob("*.json")):
        spec = experiments.load(quake.REG_DIR, p.stem)["spec"]
        if spec["idea"] != quake.IDEA:
            continue
        th = spec["thresholds"]
        ev = quake.event_times(out_dir, th["events"])
        lo, la = ev[-1]["lon"], ev[-1]["lat"]
        start = (ev[0]["time"] - pd.Timedelta(days=th["window_days"] + MARGIN_DAYS)).strftime("%Y%m%dT%H%M%SZ")
        end = (ev[-1]["time"] + pd.Timedelta(days=th["window_days"] + MARGIN_DAYS)).strftime("%Y%m%dT%H%M%SZ")
        listed = [g for g in cmr.latest_versions(search(SHORT_NAME, (lo - 0.01, la - 0.01, lo + 0.01, la + 0.01))) if start <= g["sec"] <= end]
        base = out_dir / "radar" / "quake" / spec["id"]
        st = checked_stations(out_dir)
        st = st[[quake.km(a, b, lo, la) <= th["station_radius_km"] for a, b in zip(st.lon, st.lat)]]
        prog = {"frames": {}, "window": [start, end]}
        tasks, have = [], {}
        for f in sorted({g["frame"] for g in listed}):
            gs = [g for g in listed if g["frame"] == f]
            inside = [(s, float(a), float(b)) for s, a, b in zip(st.sta, st.lon, st.lat) if cmr.inside(a, b, gs[0]["polygon"])]
            prog["frames"][str(f)] = {"stations": [list(x) for x in inside], "products_listed": len(gs)}
            csv = base / f"F{f}.csv.gz"
            old = pd.read_csv(csv, dtype={c: str for c in ("sta", "reference", "secondary", "version", "generated")}) if csv.exists() else pd.DataFrame(columns=COLUMNS)
            have[f] = old
            done = set(zip(old.reference, old.secondary))
            tasks += [(g, inside) for g in gs if inside and (g["ref"], g["sec"]) not in done]
        rows, failures, n = [], [], 0
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(reader, g, pts): g for g, pts in tasks[:MAX_READS_PER_RUN]}
            for fut in as_completed(futs):
                try:
                    rows += fut.result()["rows"]
                    n += 1
                except Exception as e:
                    failures.append(f"{futs[fut]['name']}: {e}"[:300])
        new = pd.DataFrame(rows, columns=COLUMNS)
        base.mkdir(parents=True, exist_ok=True)
        for f, old in have.items():
            df = pd.concat([old, new[new.frame == f]]).drop_duplicates(["reference", "secondary", "sta"], keep="last")
            _write_csv_gz(df.sort_values(["reference", "secondary", "sta"])[COLUMNS], base / f"F{f}.csv.gz")
        lp = base / "los.csv"
        los = pd.read_csv(lp, dtype={"sta": str}) if lp.exists() else pd.DataFrame(columns=LOS_COLUMNS)
        seen = set(zip(los.frame.astype(int), los.sta)) if len(los) else set()
        add = []
        for f, fp in prog["frames"].items():
            miss = [tuple(s) for s in fp["stations"] if (int(f), s[0]) not in seen]
            if miss:
                add += los_reader(int(f), miss, (lo - 0.01, la - 0.01, lo + 0.01, la + 0.01))
        if add:
            pd.concat([los, pd.DataFrame(add, columns=LOS_COLUMNS)]).sort_values(["frame", "sta"])[LOS_COLUMNS].to_csv(lp, index=False)
        prog["reads_left"] = len(tasks) - n
        (base / "progress.json").write_text(json.dumps(prog, indent=1, sort_keys=True) + "\n")
        if failures and not n:
            raise RuntimeError(f"opera_disp_quake: every product failed; first: {failures[0]}")
        reports.append({"check": spec["id"], "frames": len(prog["frames"]), "stations": sum(len(v["stations"]) for v in prog["frames"].values()),
                        "product_reads": n, "failed": len(failures), "reads_left": prog["reads_left"], "failures_sample": failures[:3]})
    return {"source_id": "opera_disp_quake", "checks": reports, "minutes": round((time.time() - t0) / 60, 1)}
