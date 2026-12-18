"""Probe NASA OPERA DISP-S1 at one place before building the loader. Prints facts; changes nothing.

Answers: how the reference date chains between ministacks, whether the grid and reference
pixel stay fixed within a frame, how many checked GPS stations sit in the frame, how many bytes
and seconds a small-window read costs, and what the static layers (look vectors) look like.
"""

from __future__ import annotations

import io
import sys
import time
import urllib.request
from collections import OrderedDict

import numpy as np
import pandas as pd

sys.path.insert(0, "pipeline")
from watchtower.fetch import USER_AGENT  # noqa: E402
from watchtower.radar import cmr, disp  # noqa: E402
from watchtower.radar.remote import bytes_fetched, open_remote  # noqa: E402

DATA = "https://raw.githubusercontent.com/markustruter01-sketch/DDG_Science/data/"
LAYERS = ("displacement", "recommended_mask", "temporal_coherence",
          "corrections/ionospheric_delay", "corrections/solid_earth_tide")


def raw(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}), timeout=120) as r:
        return r.read()


def stations_in(poly) -> pd.DataFrame:
    cat = pd.read_csv(io.BytesIO(raw(DATA + "catalogues/ngl_gps_stations.csv")), dtype={"sta": str})
    chk = pd.read_csv(io.BytesIO(raw(DATA + "summaries/ngl_gps_series_checks.csv")), dtype={"sta": str})
    ok = cat[cat.sta.isin(chk.loc[chk.passed.astype(bool), "sta"])]
    return ok[[cmr.inside(lo, la, poly) for lo, la in zip(ok.lon, ok.lat)]]


def read_windows(url: str, sts: pd.DataFrame, block: int):
    import h5py

    t0 = time.time()
    f = open_remote(url, block)
    h = h5py.File(f, "r")
    x, y = h["x"][:], h["y"][:]
    wkt = h["spatial_ref"].attrs["crs_wkt"]
    wkt = wkt.decode() if isinstance(wkt, bytes) else wkt
    refpt = {k: str(v) for k, v in h["corrections/reference_point"].attrs.items() if k in ("rows", "cols", "latitudes", "longitudes")}
    t_open = time.time() - t0
    rows = []
    for s in sts.itertuples():
        rc = disp.rowcol(x, y, wkt, s.lon, s.lat)
        if rc is None:
            continue
        r, c = rc
        sl = (slice(r - 1, r + 2), slice(c - 1, c + 2))
        vals = {k: h[k][sl] for k in LAYERS}
        med, centre, n = disp.window_stats(vals["displacement"], vals["recommended_mask"])
        rows.append({"sta": s.sta, "row": r, "col": c, "median_good_m": med, "centre_m": centre, "good": n,
                     "tcoh": float(vals["temporal_coherence"][1, 1]),
                     "iono_m": float(vals["corrections/ionospheric_delay"][1, 1]),
                     "set_m": float(vals["corrections/solid_earth_tide"][1, 1])})
    out = {"open_s": round(t_open, 1), "total_s": round(time.time() - t0, 1), "bytes": bytes_fetched(f),
           "x0": x[0], "y0": y[0], "shape": (len(y), len(x)), "refpt": refpt, "rows": rows}
    h.close()
    return out


def main(lon: float, lat: float) -> None:
    t0 = time.time()
    gr = cmr.latest_versions(cmr.search("OPERA_L3_DISP-S1_V1", (lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01)))
    frames = OrderedDict()
    for g in gr:
        frames.setdefault(g["frame"], []).append(g)
    print("frames:", {k: len(v) for k, v in frames.items()}, f"search {time.time() - t0:.1f}s")
    frame, gs = max(frames.items(), key=lambda kv: len(kv[1]))
    print(f"\n== frame {frame}: {len(gs)} granules after keeping latest version")

    groups = OrderedDict()
    for g in gs:
        groups.setdefault(g["ref"], []).append(g["sec"])
    seen_sec, prev_last = set(), None
    for ref, secs in groups.items():
        chain = "first" if prev_last is None else ("=prev last sec" if ref == prev_last else
                                                    ("=an earlier sec" if ref in seen_sec else "NOT a previous sec"))
        print(f"  ref {ref}: {len(secs):3d} products, sec {secs[0]} .. {secs[-1]}  [{chain}]")
        seen_sec.update(secs)
        prev_last = secs[-1]

    sts = stations_in(gs[0]["polygon"])
    print(f"\nchecked GPS stations inside frame {frame}: {len(sts)}")
    sample = sts.head(10)
    for block in (256 * 1024, 1024 * 1024):
        r = read_windows(gs[0]["url"], sample, block)
        print(f"\nblock {block // 1024} KB: open {r['open_s']}s total {r['total_s']}s bytes {r['bytes']} "
              f"for {len(r['rows'])} stations x {len(LAYERS)} layers")
    print("grid", r["x0"], r["y0"], r["shape"], "refpt", r["refpt"])
    print(pd.DataFrame(r["rows"]).to_string(index=False))
    later = list(groups)[len(groups) // 2]
    g2 = next(g for g in gs if g["ref"] == later)
    r2 = read_windows(g2["url"], sample.head(3), 256 * 1024)
    print(f"\nlater ministack {g2['name']}: grid {r2['x0']} {r2['y0']} {r2['shape']} refpt {r2['refpt']}")
    print("grid same:", (r2["x0"], r2["y0"], r2["shape"]) == (r["x0"], r["y0"], r["shape"]),
          "refpt same:", r2["refpt"] == r["refpt"])

    print("\n== static layers")
    try:
        st = cmr.search("OPERA_L3_DISP-S1-STATIC_V1", (lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01), any_file=True)
        print("static granules:", [(s["name"], s["url"]) for s in st][:6])
        s = next((s for s in st if f"F{frame:05d}" in s["name"]), st[0] if st else None)
        if s:
            import h5py
            h = h5py.File(open_remote(s["url"], 256 * 1024), "r")
            h.visititems(lambda n, o: print(" ", n, getattr(o, "shape", ""), getattr(o, "dtype", ""),
                                            {k: str(v)[:120] for k, v in o.attrs.items()}) if hasattr(o, "shape") else None)
    except Exception as e:
        print("static failed:", type(e).__name__, e)
        print(raw("https://cmr.earthdata.nasa.gov/search/collections.json?keyword=DISP-S1-STATIC&page_size=20")[:1500])
    print(f"\ntotal {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main(float(sys.argv[1]), float(sys.argv[2]))
