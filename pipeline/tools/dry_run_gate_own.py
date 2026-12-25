"""Dry run of the second gate's whole path on an OPEN slide 30 km up the coast (wc474), never on Mud Creek. Prints counts and timings only."""
import json
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", "data", "https://github.com/markustruter01-sketch/DDG_Science", "/tmp/data"], check=True)
import pandas as pd  # noqa: E402

from watchtower.accuracy import gate_own as W  # noqa: E402
from watchtower.lab.places import closed_ground  # noqa: E402
from watchtower.loaders import opera_cslc as C  # noqa: E402
from watchtower.suites import slow  # noqa: E402

if __name__ == "__main__":
    D, s = Path("/tmp/data"), "wc474"
    assert not slow.held_out(s)
    th = {**json.loads(Path("experiments/drafts/gate-mud-creek-own-v1.json").read_text())["spec"]["thresholds"], "outline": s}
    r = pd.read_csv(D / "context/usgs_slow_landslides.csv").set_index("name").loc[s]
    dates = {p["date"][:8] for p in th["products"]}
    im = [g for g in C.search(r.lon, r.lat) if g["burst"] == "T042-088926-IW2" and "20160701" <= g["date"][:8] <= "20170519"]
    m, t = th["window_margin_m"] / 111200, time.time()
    k = np.cos(np.radians(r.lat))
    with ProcessPoolExecutor(8) as ex:
        z, d, a, n = W.W.read_site(s, im, (r.min_lon - m / k, r.min_lat - m, r.max_lon + m / k, r.max_lat + m), ex)
    shapes = W.W.lay_out(s, a["x"], a["y"], a["epsg"], W.W.outlines(D), closed_ground(D)[1], controls=th["controls_sought"])["shapes"]
    out = W.judge(d, W.O.measure(z, d, shapes, th["max_step"], th["max_gap_days"], th["downhill_sign"]), th)
    print("DRY images", len(im), "window", z.shape, "copies", len(shapes) - 1, "usable", out["controls_usable"], "steps", out["steady_steps_counted"],
          "verdict given", "verdict" in out, "MB", round(n / 1e6), "seconds", round(time.time() - t))
