"""NASA OPERA DISP-S1 at real event sites: the raw material for Phase 3 event and quiet suites.

For each Grade A event inside DISP-S1 coverage (slow-capable landslide types from the USGS
inventory, and volcanic eruptions from the Smithsonian GVP), read the same 3x3 windows as
watchtower.loaders.opera_disp_s1 at the event point and at a ring of four points around it
(the local background: site minus ring removes weather and NASA's moving reference point),
for every product from WINDOW_BEFORE_MONTHS before the event to WINDOW_AFTER_MONTHS after.

Rules (PROPOSED, written before any suite was scored):
- Events on or after 2017-07-01 only, so a year of radar precedes each.
- Landslide types counted as radar-capable: names containing "slide", "slump", "earth flow",
  "complex" or "landslide". Rockfalls, debris flows, avalanches, torrents and mudslides are fast
  and excluded (roadmap issue I2). The share kept is published in progress.json.
- A landslide point and polygon centroid within 0.001 degrees on the same day count once.
- Ring radius: 1.5 km for landslides, 8 km for volcanoes (their deformation is broad).

Writes radar/opera_disp_sites/F<frame>.csv.gz (same columns as the pilot loader; `sta` is
"<label_id>" for the site and "<label_id>~N|E|S|W" for the ring) and progress.json.
"""

from __future__ import annotations

import json
import math
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from watchtower.loaders.opera_disp_s1 import COLUMNS, SHORT_NAME, WORKERS, _write_csv_gz, read_product
from watchtower.radar import cmr
from watchtower.sources import require_loadable

SOURCE_ID = "opera_disp_s1"
OUT = Path("radar") / "opera_disp_sites"
START = "2017-07-01"
WINDOW_BEFORE_MONTHS, WINDOW_AFTER_MONTHS = 36, 2
SLOW = ("slide", "slump", "earth flow", "complex", "landslide")
RING_KM = {"landslide": 1.5, "volcano": 8.0}
TIME_BUDGET_S = 40 * 60
# Rough box around DISP-S1's stated coverage (North America to Panama); CMR decides the rest.
BOX = (-180.0, 5.0, -50.0, 75.0)


def event_sites(data_dir: Path) -> tuple[pd.DataFrame, dict]:
    ls = pd.read_csv(data_dir / "labels" / "usgs_landslide_inventory.csv.gz", dtype={"label_id": str})
    ls = ls[(ls.grade == "A")]
    n_dated = len(ls)
    name = ls.site_name.fillna("").str.lower()
    ls = ls[name.apply(lambda s: any(k in s for k in SLOW))].assign(hazard="landslide")
    gv = pd.read_csv(data_dir / "labels" / "smithsonian_gvp_eruptions.csv", dtype={"label_id": str})
    gv = gv[gv.grade == "A"].assign(hazard="volcano")
    ev = pd.concat([ls, gv], ignore_index=True)
    ev["date"] = pd.to_datetime(dict(year=ev.start_year, month=ev.start_month, day=ev.start_day), errors="coerce")
    ev = ev[ev.start_year.between(2017, pd.Timestamp.now().year)]  # GVP holds BCE years; keep real recent dates only
    ev = ev[(ev.date >= START) & ev.lon.between(BOX[0], BOX[2]) & ev.lat.between(BOX[1], BOX[3])]
    ev = ev.assign(k=ev.lat.round(3).astype(str) + ev.lon.round(3).astype(str) + ev.date.dt.strftime("%Y%m%d"))
    ev = ev.sort_values("label_id").drop_duplicates("k").drop(columns="k")
    stats = {"landslides_grade_a": n_dated, "landslides_grade_a_radar_capable_type": len(ls),
             "sites_selected": len(ev), "by_hazard": ev.hazard.value_counts().to_dict()}
    return ev[["label_id", "hazard", "site_name", "lat", "lon", "date"]].reset_index(drop=True), stats


def ring(lat: float, lon: float, km: float) -> list[tuple[str, float, float]]:
    dlat, dlon = km / 111.2, km / (111.2 * math.cos(math.radians(lat)))
    return [("N", lat + dlat, lon), ("E", lat, lon + dlon), ("S", lat - dlat, lon), ("W", lat, lon - dlon)]


def months(ts: pd.Timestamp, n: int) -> str:
    return (ts + pd.DateOffset(months=n)).strftime("%Y%m%dT000000Z")


def load(out_dir: Path, search=cmr.search, reader=read_product, workers: int = WORKERS,
         budget_s: float = TIME_BUDGET_S) -> dict:
    require_loadable(SOURCE_ID)
    t0 = time.time()
    base = out_dir / OUT
    prog_path = base / "progress.json"
    prog = json.loads(prog_path.read_text()) if prog_path.exists() else {"sites": {}, "frames": {}}
    ev, stats = event_sites(out_dir)
    prog["selection"] = stats

    # One CMR search per one-degree cell holding sites; then each site joins every frame whose outline holds it.
    listed: dict[int, list[dict]] = {}
    cells = sorted({(math.floor(a), math.floor(b)) for a, b in zip(ev.lat, ev.lon)})
    for la, lo in cells:
        for g in cmr.latest_versions(search(SHORT_NAME, (lo, la, lo + 1, la + 1))):
            listed.setdefault(g["frame"], {})[(g["ref"], g["sec"])] = g
    frames = {f: sorted(d.values(), key=lambda g: (g["ref"], g["sec"])) for f, d in listed.items()}

    for s in ev.itertuples():
        rec = prog["sites"].setdefault(s.label_id, {"hazard": s.hazard, "type": s.site_name, "lat": s.lat, "lon": s.lon,
                                                    "date": s.date.strftime("%Y-%m-%d"), "frames": []})
        rec["frames"] = sorted({f for f, gs in frames.items() if cmr.inside(s.lon, s.lat, gs[0]["polygon"])} | set(rec["frames"]))

    tasks, tables = [], {}
    for f, gs in frames.items():
        sites = [(sid, r) for sid, r in prog["sites"].items() if f in r["frames"]]
        if not sites:
            continue
        csv = base / f"F{f}.csv.gz"
        old = pd.read_csv(csv, dtype={c: str for c in ("sta", "reference", "secondary", "version", "generated")}) \
            if csv.exists() else pd.DataFrame(columns=COLUMNS)
        tables[f] = old
        have = {(r, s, sta.split("~")[0]) for r, s, sta in zip(old.reference, old.secondary, old.sta)}
        prog["frames"][str(f)] = {"footprint": [[round(x, 4), round(y, 4)] for x, y in gs[0]["polygon"]],
                                  "products_listed": len(gs), "sites": len(sites)}
        for g in gs:
            pts = []
            for sid, r in sites:
                d = pd.Timestamp(r["date"])
                if months(d, -WINDOW_BEFORE_MONTHS) <= g["sec"] <= months(d, WINDOW_AFTER_MONTHS) and (g["ref"], g["sec"], sid) not in have:
                    pts.append((sid, r["lon"], r["lat"]))
                    pts += [(f"{sid}~{n}", lo, la) for n, la, lo in ring(r["lat"], r["lon"], RING_KM[r["hazard"]])]
            if pts:
                tasks.append((g, pts))
    tasks.sort(key=lambda t: (t[0]["frame"], t[0]["sec"]))  # frame by frame, so finished frames make whole series

    new_rows, failures, done, nbytes = [], [], 0, 0
    with ProcessPoolExecutor(max_workers=workers) as ex:
        pending, it = {}, iter(tasks)
        while True:
            while len(pending) < workers * 2 and time.time() - t0 < budget_s:
                t = next(it, None)
                if t is None:
                    break
                pending[ex.submit(reader, *t)] = t[0]
            if not pending:
                break
            fut = next(as_completed(pending))
            g = pending.pop(fut)
            try:
                res = fut.result()
                new_rows += res["rows"]
                nbytes += res["bytes"] or 0
                done += 1
            except Exception as e:
                failures.append(f"{g['name']}: {e}"[:300])

    new = pd.DataFrame(new_rows, columns=COLUMNS)
    for f, old in tables.items():
        part = new[new.frame == f]
        if not len(part) and (base / f"F{f}.csv.gz").exists():
            continue
        df = pd.concat([old, part]).drop_duplicates(["reference", "secondary", "sta"], keep="last")
        _write_csv_gz(df.sort_values(["reference", "secondary", "sta"])[COLUMNS], base / f"F{f}.csv.gz")
    prog["products_left"] = len(tasks) - done  # a failed read is still left to do
    base.mkdir(parents=True, exist_ok=True)
    prog_path.write_text(json.dumps(prog, indent=1, sort_keys=True) + "\n")
    if failures and not done:
        raise RuntimeError(f"opera_disp_sites: every product failed; first: {failures[0]}")
    return {"source_id": "opera_disp_sites", **stats, "frames": len(tables), "product_reads_this_run": done,
            "failed": len(failures), "product_reads_left": prog["products_left"],
            "megabytes_fetched": round(nbytes / 1e6, 1), "minutes": round((time.time() - t0) / 60, 1),
            "failures_sample": failures[:3]}

