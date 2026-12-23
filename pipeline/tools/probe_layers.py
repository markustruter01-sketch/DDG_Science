"""WP1 step 1 and 2 (build plan 2). One real DISP-S1 file: every layer with its type, chunk size and stated meaning. Then the cost
of full-resolution reads at five TRAINING slides: bytes and seconds per layer. Prints no movement value. (Arguments are ignored.)"""

import time

import h5py
import numpy as np

from watchtower.loaders.opera_disp_s1 import BLOCK as REQ
from watchtower.loaders.opera_disp_s1 import SHORT_NAME
from watchtower.radar import cmr, disp
from watchtower.radar.remote import bytes_fetched, open_remote
from watchtower.suites.slow import held_out

SITES = {"wc475": (-121.4584, 35.8834, None), "wc472": (-120.6401, 34.894, None), "wc459": (-118.7146, 34.5499, None),
         "wc108": (-123.6661, 40.511, None), "wc406": (-123.0885, 39.5771, None)}
LAYERS = ("displacement", "short_wavelength_displacement", "recommended_mask", "temporal_coherence", "phase_similarity",
          "connected_component_labels", "persistent_scatterer_mask", "timeseries_inversion_residuals", "estimated_phase_quality",
          "shp_counts", "water_mask")

assert not any(held_out(s) for s in SITES)
first = True
for s, (lon, lat, _) in SITES.items():
    gs = cmr.latest_versions(cmr.search(SHORT_NAME, (lon - .01, lat - .01, lon + .01, lat + .01)))
    g = sorted(gs, key=lambda g: g["sec"])[-1]
    f = open_remote(g["url"], REQ)
    t0 = time.time()
    with h5py.File(f, "r") as h:
        if first:
            print("FILE", g["name"], "version", g["version"])

            def show(name, o):
                if isinstance(o, h5py.Dataset):
                    a = {k: (v.decode() if isinstance(v, bytes) else v) for k, v in o.attrs.items()
                         if k in ("long_name", "description", "units", "standard_name")}
                    print(f"  {name} | {o.dtype} | {o.shape} | chunks {o.chunks} | {o.compression} | {a}")
            h.visititems(show)
            first = False
        x, y = h["x"][:], h["y"][:]
        w = h["spatial_ref"].attrs["crs_wkt"]
        r, c = disp.rowcol(x, y, w.decode() if isinstance(w, bytes) else w, lon, lat)
        r0, c0 = r // 256 * 256, c // 256 * 256
        print(f"SITE {s} frame {g['frame']} open {time.time() - t0:.1f}s {(bytes_fetched(f) or 0) / 1e6:.2f} MB; pixel {r},{c}; "
              f"to block edge {min(r - r0, r0 + 255 - r, c - c0, c0 + 255 - c)} px")
        for n in LAYERS:
            if n not in h:
                print("   absent", n)
                continue
            b, t = bytes_fetched(f) or 0, time.time()
            a = h[n][r0:r0 + 256, c0:c0 + 256]
            print(f"   {n}: {((bytes_fetched(f) or 0) - b) / 1e6:.2f} MB {time.time() - t:.1f}s, {np.isfinite(a.astype(float)).mean():.0%} filled")
    f.close()
