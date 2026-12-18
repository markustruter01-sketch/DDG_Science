"""NASA OPERA DISP-S1: radar ground movement at checked GPS stations, read remotely in small windows.

Facts read from the live service on 19 Dec 2026 (probe-disp runs 50392126560 and 50392878694):
- CMR collection OPERA_L3_DISP-S1_V1; one netCDF4/HDF5 file per (frame, reference date, secondary date),
  about 350 MB each. 30 m UTM grid, 256x256 gzip chunks.
- displacement: metres along the radar line of sight, positive = apparent motion towards the satellite.
- Each file is relative to its reference date AND to a reference pixel; the reference pixel moves
  between ministacks, so single-station values mix reference pixels. Station-minus-station
  differences within one frame do not, which is how Phase 2 compares with GPS.
- The reference date of every new ministack equals the last secondary date of the one before
  (checked for all 36 ministacks of frame 18902), so series chain with watchtower.radar.disp.rebase.
- Licence CC BY 4.0, read on registry.opendata.aws/nasa-operal3disp-s1v1 on 19 Dec 2026; contains
  modified Copernicus Sentinel data. Values may be republished with credit.

What this loader writes (data branch, radar/opera_disp_s1/):
- F<frame>.csv.gz: one row per (product, station) with the raw, un-rebased values. Values are
  rounded to 1 micrometre (6 decimals in metres). Nothing is filled: a masked or missing window stays empty.
- progress.json: per frame, the stations chosen, products listed and products read.
- series.json: the same values chained into one series per station (for charts), in millimetres,
  relative to the frame's first date. Single-station values are relative to NASA's reference pixel,
  which moves between ministacks; differences between stations in one frame are exact.
- los.csv: per (frame, station), the line-of-sight unit vector (ground to satellite; east, north, up)
  and the layover/shadow flag, read once from the frame's DISP-S1-STATIC GeoTIFFs.
The Earthdata token is used only to get each file's short-lived storage link (watchtower.fetch).
"""

from __future__ import annotations

import gzip
import io
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

from watchtower.radar import cmr, disp
from watchtower.sources import require_loadable

SOURCE_ID = "opera_disp_s1"
SHORT_NAME = "OPERA_L3_DISP-S1_V1"
STATIC_NAME = "OPERA_L3_DISP-S1-STATIC_V1"
# First radar proving ground: the four frames over GPS station P311 (eastern Sierra / Owens Valley),
# two ascending and two descending, as listed by CMR on 19 Dec 2026. PROPOSED choice, widen later.
PILOT_POINT = (-118.5198, 37.1776)
FRAMES = (16942, 16943, 18902, 38501)
MAX_STATIONS_PER_FRAME = 24   # PROPOSED: Phase 2 needs a spread of stations, not every one
WORKERS = 8                    # PROPOSED: parallel files; each worker reads one file at a time
TIME_BUDGET_S = 40 * 60        # PROPOSED: stop starting new files after this, leave room to publish
BLOCK = 256 * 1024             # measured: 14.7 MB for 10 stations x 5 layers vs 38.8 MB at 1 MB blocks
LAYERS = ("displacement", "recommended_mask", "temporal_coherence", "corrections/solid_earth_tide")
COLUMNS = ["frame", "reference", "secondary", "version", "generated", "sta", "row", "col",
           "disp_good_median_m", "disp_centre_m", "good_pixels", "temporal_coherence", "solid_earth_tide_m",
           "ref_row", "ref_col"]


def _r(v) -> float | None:
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), 6)


def read_product(g: dict, stations: list[tuple[str, float, float]]) -> dict:
    """Read the 3x3 window at each station from one product. Runs in a worker process."""
    import h5py

    from watchtower.radar.remote import bytes_fetched, open_remote

    t0 = time.time()
    f = open_remote(g["url"], BLOCK)
    try:
        with h5py.File(f, "r") as h:
            x, y = h["x"][:], h["y"][:]
            wkt = h["spatial_ref"].attrs["crs_wkt"]
            wkt = wkt.decode() if isinstance(wkt, bytes) else wkt
            ident = h["identification"]
            meta = {k: (ident[k][()].decode() if isinstance(ident[k][()], bytes) else int(ident[k][()]))
                    for k in ("orbit_pass_direction", "track_number")}
            rp = h["corrections/reference_point"].attrs
            ref_row, ref_col = int(json.loads(str(rp["rows"]))[0]), int(json.loads(str(rp["cols"]))[0])
            rows = []
            for sta, lon, lat in stations:
                rc = disp.rowcol(x, y, wkt, lon, lat)
                if rc is None:
                    continue
                r, c = rc
                sl = (slice(r - disp.HALF, r + disp.HALF + 1), slice(c - disp.HALF, c + disp.HALF + 1))
                v = {k: h[k][sl] for k in LAYERS}
                med, centre, n = disp.window_stats(v["displacement"], v["recommended_mask"])
                rows.append({"frame": g["frame"], "reference": g["ref"], "secondary": g["sec"],
                             "version": g["version"], "generated": g["gen"], "sta": sta, "row": r, "col": c,
                             "disp_good_median_m": _r(med), "disp_centre_m": _r(centre), "good_pixels": n,
                             "temporal_coherence": _r(v["temporal_coherence"][disp.HALF, disp.HALF]),
                             "solid_earth_tide_m": _r(v["corrections/solid_earth_tide"][disp.HALF, disp.HALF]),
                             "ref_row": ref_row, "ref_col": ref_col})
    except Exception as e:  # an exception holding the open file cannot travel back to the parent process
        raise RuntimeError(f"{type(e).__name__}: {e}") from None
    finally:
        nbytes = bytes_fetched(f)  # read before close, which drops the cache
        f.close()
    return {"name": g["name"], "frame": g["frame"], "meta": meta, "rows": rows, "bytes": nbytes,
            "seconds": time.time() - t0}


LOS_COLUMNS = ["frame", "sta", "los_east", "los_north", "los_up", "layover_shadow"]


def read_frame_los(frame: int, stations, bbox, search=cmr.search) -> list[dict]:
    """Look vector and layover/shadow flag at each station, from the frame's static GeoTIFFs.

    Layout read on 19 Dec 2026 (probe run 50393742938): *_line_of_sight_enu.tif has 3 float32 bands,
    east/north/up of the unit vector from ground to satellite, nodata 0; *_layover_shadow_mask.tif
    is uint8, 0 = not masked, 1 shadow, 2 layover, 3 both, 255 fill.
    """
    import rasterio
    from pyproj import Transformer

    from watchtower.fetch import resolve_signed_url
    from watchtower.radar.remote import token

    st = [g for g in search(STATIC_NAME, bbox, any_file=True) if f"_F{frame:05d}_" in g["name"]]
    if not st:
        raise RuntimeError(f"{SOURCE_ID}: no static layers listed for frame {frame}")
    pick = lambda end: next((u for u in st[0]["urls"] if u.endswith(end)), None)  # noqa: E731
    los, mask = pick("_line_of_sight_enu.tif"), pick("_layover_shadow_mask.tif")
    if not los or not mask:
        raise RuntimeError(f"{SOURCE_ID}: frame {frame} static files changed: {st[0]['urls']}")
    tok = token()
    out = {sta: {"frame": frame, "sta": sta} for sta, _, _ in stations}
    for url, names in ((los, ("los_east", "los_north", "los_up")), (mask, ("layover_shadow",))):
        with rasterio.open("/vsicurl/" + resolve_signed_url(url, tok)) as r:
            tr = Transformer.from_crs("EPSG:4326", r.crs, always_xy=True)
            for sta, lon, lat in stations:
                row, col = r.index(*tr.transform(lon, lat))
                v = r.read(window=rasterio.windows.Window(col, row, 1, 1))[:, 0, 0]
                for n, x in zip(names, v):
                    out[sta][n] = None if x == r.nodata else (int(x) if n == "layover_shadow" else round(float(x), 6))
    return list(out.values())


def pick_stations(data_dir: Path, poly) -> list[tuple[str, float, float]]:
    """Checked GPS stations inside the frame, longest records first."""
    cat = pd.read_csv(data_dir / "catalogues" / "ngl_gps_stations.csv", dtype={"sta": str})
    chk = pd.read_csv(data_dir / "summaries" / "ngl_gps_series_checks.csv", dtype={"sta": str})
    ok = cat[cat.sta.isin(chk.loc[chk.passed.astype(bool), "sta"])]
    ok = ok[[cmr.inside(lo, la, poly) for lo, la in zip(ok.lon, ok.lat)]]
    ok = ok.sort_values(["num_solutions", "sta"], ascending=[False, True]).head(MAX_STATIONS_PER_FRAME)
    return [(s, float(lo), float(la)) for s, lo, la in zip(ok.sta, ok.lon, ok.lat)]


def _write_csv_gz(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as z:  # mtime=0: same data, same bytes
        z.write(df.to_csv(index=False).encode())
    path.write_bytes(buf.getvalue())


def write_series(base: Path, prog: dict, tables: dict, new: pd.DataFrame) -> None:
    """Chart file: per frame one date list, and per station values aligned to it (null = no value)."""
    out = {"units": "mm", "kind": "line-of-sight displacement, positive = towards the satellite",
           "reference": "relative to the frame's first date and to NASA's reference pixel; station differences are exact",
           "source": "NASA JPL OPERA DISP-S1 (CC BY 4.0), contains modified Copernicus Sentinel data", "frames": {}}
    for frame, old in tables.items():
        df = pd.concat([old, new[new.frame == frame]]) if len(new) else old
        if not len(df):
            continue
        df = df.drop_duplicates(["reference", "secondary", "sta"], keep="last")
        ser = disp.station_series(df)
        dates = sorted(ser.date.unique())
        fp = prog["frames"][str(frame)]
        frame_out = {"geometry": fp.get("geometry"), "dates": [pd.Timestamp(d).strftime("%Y-%m-%d") for d in dates],
                     "stations": {}}
        for sta, lon, lat in fp["stations"]:
            s = ser[ser.sta == sta].set_index("date")["los_m"].reindex(dates)
            frame_out["stations"][sta] = {"lon": lon, "lat": lat,
                                          "mm": [None if pd.isna(v) else round(v * 1000, 1) for v in s]}
        out["frames"][str(frame)] = frame_out
    (base / "series.json").write_text(json.dumps(out, separators=(",", ":"), sort_keys=True) + "\n")


def load(out_dir: Path, search=cmr.search, reader=read_product, los_reader=read_frame_los,
         workers: int = WORKERS, budget_s: float = TIME_BUDGET_S) -> dict:
    require_loadable(SOURCE_ID)
    t0 = time.time()
    lon, lat = PILOT_POINT
    listed = [g for g in cmr.latest_versions(search(SHORT_NAME, (lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01)))
              if g["frame"] in FRAMES]
    base = out_dir / "radar" / SOURCE_ID
    prog_path = base / "progress.json"
    prog = json.loads(prog_path.read_text()) if prog_path.exists() else {"frames": {}}

    tables, tasks, by_frame = {}, [], {}
    for frame in FRAMES:
        gs = by_frame[frame] = [g for g in listed if g["frame"] == frame]
        if not gs:
            continue
        fp = prog["frames"].setdefault(str(frame), {})
        if not fp.get("stations"):  # chosen once per frame, then kept, so every product reads the same set
            fp["stations"] = [list(s) for s in pick_stations(out_dir, gs[0]["polygon"])]
        csv = base / f"F{frame}.csv.gz"
        old = pd.read_csv(csv, dtype={"sta": str, "reference": str, "secondary": str, "version": str,
                                      "generated": str}) if csv.exists() else pd.DataFrame(columns=COLUMNS)
        latest = {(g["ref"], g["sec"]): (g["version"], g["gen"]) for g in gs}
        # Drop rows from products NASA has since reprocessed; those are read again below.
        keep = [latest.get((r, s)) == (v, gen) for r, s, v, gen in
                zip(old.reference, old.secondary, old.version, old.generated)]
        tables[frame] = old[keep] if len(old) else old
        have = set(zip(tables[frame].reference, tables[frame].secondary))
        stations = [tuple(s) for s in fp["stations"]]
        fp["products_listed"] = len(gs)
        fp["footprint"] = [[round(x, 4), round(y, 4)] for x, y in gs[0]["polygon"]]  # lon, lat outline, for maps
        if not stations:  # no checked GPS station in this frame yet: nothing to read
            continue
        if not fp.get("geometry"):  # read once from a product's metadata
            fp["geometry"] = reader(gs[-1], [])["meta"]
        tasks += [(g, stations) for g in gs if (g["ref"], g["sec"]) not in have]
    los_path = base / "los.csv"
    los = pd.read_csv(los_path, dtype={"sta": str}) if los_path.exists() else pd.DataFrame(columns=LOS_COLUMNS)
    have_los = set(zip(los.frame.astype(int), los.sta)) if len(los) else set()
    new_los = []
    for frame in tables:
        missing = [tuple(s) for s in prog["frames"][str(frame)]["stations"] if (frame, s[0]) not in have_los]
        if missing:
            new_los += los_reader(frame, missing, (lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01))
    if new_los:
        los = pd.concat([los, pd.DataFrame(new_los, columns=LOS_COLUMNS)]).sort_values(["frame", "sta"])
        los_path.parent.mkdir(parents=True, exist_ok=True)
        los[LOS_COLUMNS].to_csv(los_path, index=False)

    tasks.sort(key=lambda t: (t[0]["sec"], t[0]["frame"]))  # oldest first, so series grow without gaps

    new_rows, failures, nbytes, done = [], [], 0, 0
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
                prog["frames"][str(res["frame"])].setdefault("geometry", res["meta"])
                new_rows += res["rows"]
                nbytes += res["bytes"] or 0
                done += 1
            except Exception as e:  # recorded, retried next run
                failures.append(f"{g['name']}: {type(e).__name__}: {e}"[:300])

    new = pd.DataFrame(new_rows, columns=COLUMNS)
    for frame, old in tables.items():
        df = pd.concat([old, new[new.frame == frame]]) if len(new) else old
        df = df.drop_duplicates(["reference", "secondary", "sta"], keep="last").sort_values(["reference", "secondary", "sta"])
        _write_csv_gz(df[COLUMNS], base / f"F{frame}.csv.gz")
        fp = prog["frames"][str(frame)]
        fp["products_read"] = int(df[["reference", "secondary"]].drop_duplicates().shape[0])
        fp["last_secondary"] = last = df.secondary.max() if len(df) else None
        have = set(zip(df.reference, df.secondary))
        # Listed products up to the newest one read that are still missing (failed reads). 0 = no holes.
        fp["holes"] = sum(1 for g in by_frame[frame] if last and g["sec"] <= last and (g["ref"], g["sec"]) not in have)
    write_series(base, prog, tables, new)
    prog_path.parent.mkdir(parents=True, exist_ok=True)
    prog_path.write_text(json.dumps(prog, indent=1, sort_keys=True) + "\n")
    if failures and not done:
        raise RuntimeError(f"{SOURCE_ID}: every product failed; first: {failures[0]}")
    return {"source_id": SOURCE_ID, "frames": len(tables), "products_listed": len(listed),
            "products_read_this_run": done, "products_failed_this_run": len(failures),
            "products_left": len(tasks) - done - len(failures), "megabytes_fetched": round(nbytes / 1e6, 1),
            "minutes": round((time.time() - t0) / 60, 1), "failures_sample": failures[:3]}
