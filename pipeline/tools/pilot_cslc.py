"""Raw-radar pilot: OPEN training slides only. Saves small complex windows as a build artifact so the processing can be developed offline."""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", "data", "https://github.com/markustruter01-sketch/DDG_Science", "/tmp/data"], check=True)
import pandas as pd  # noqa: E402

from watchtower.lab.places import closed_ground  # noqa: E402
from watchtower.loaders import opera_cslc as C  # noqa: E402
from watchtower.suites import slow  # noqa: E402

D, FIRST, LAST = Path("/tmp/data"), "20160701", "20181001"
SITES = "wc459 wc383 wc472 wc014 wc314 wc447 wc108 wc471 wc411 wc271 wc046 wc565 wc326 wc122 wc322 wc100 wc473 wc474 wc475".split()
MARGIN = 0.007


def one(job):
    n, g, box = job
    for k in range(3):
        try:
            return n, C.read_window(g, box)
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            time.sleep(2 + 5 * k)
    return n, {"failed": err, "name": g["name"]}


if __name__ == "__main__":
    assert not any(slow.held_out(s) for s in SITES)
    inv = pd.read_csv(D / "context/usgs_slow_landslides.csv").set_index("name")
    frames = json.loads((D / "radar/slow/frames.json").read_text())["by_site"]
    listing = json.loads((D / "radar/slow/listing.json").read_text())
    boxes, points = closed_ground(D)
    jobs, meta = [], {}
    for s in SITES:
        r = inv.loc[s]
        box = (r.min_lon - MARGIN * 1.25, r.min_lat - MARGIN, r.max_lon + MARGIN * 1.25, r.max_lat + MARGIN)
        im = C.search(r.lon, r.lat)
        b = C.matching_burst(im, {g["sec"][:8] for g in listing[str(frames[s]["frame"])]})
        mine = [g for g in im if g["burst"] == b and FIRST <= g["date"][:8] < LAST]
        meta[s] = {"burst": b, "images": len(mine), "box": box, "los": frames[s]["downslope_los"]}
        print("SITE", s, json.dumps(meta[s]), flush=True)
        jobs += [(s, g, box) for g in mine]
    t, got, bad, nbytes = time.time(), {}, [], 0
    with ProcessPoolExecutor(12) as ex:
        for f in as_completed([ex.submit(one, j) for j in jobs]):
            n, w = f.result()
            if "failed" in w:
                bad.append(w)
            else:
                got.setdefault(n, []).append(w)
                nbytes += w["bytes"]
    print("READ", len(jobs), "failed", len(bad), bad[:3], "MB", round(nbytes / 1e6), "minutes", round((time.time() - t) / 60, 1))
    os.makedirs("pilot", exist_ok=True)
    for n, ws in got.items():
        ws.sort(key=lambda w: w["date"])
        ws = [w for w in ws if w["z"].shape == ws[0]["z"].shape and w["x"][0] == ws[0]["x"][0] and w["y"][0] == ws[0]["y"][0]]
        z = np.stack([w["z"] for w in ws])
        k = float(np.nanmedian(np.abs(z))) or 1.0
        np.savez_compressed(f"pilot/{n}.npz", re=(z.real / k).astype(np.float16), im=(z.imag / k).astype(np.float16), date=[w["date"] for w in ws],
                            x=ws[0]["x"], y=ws[0]["y"], epsg=ws[0]["epsg"], burst=meta[n]["burst"], los=meta[n]["los"])
        print("SAVED", n, z.shape, os.path.getsize(f"pilot/{n}.npz") // 1000, "kB", flush=True)
    subprocess.run([sys.executable, "-m", "zipfile", "-c", "code.zip", "pilot"], check=True)
