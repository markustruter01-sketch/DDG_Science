"""List (metadata only, no radar values) the OPERA DISP-S1 frames and products over the slow-mover TRAINING half.
Used to size the read before the slow-mover question is drafted. Prints counts; changes nothing."""

import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, "pipeline")
from watchtower.loaders import usgs_slow_landslides  # noqa: E402
from watchtower.loaders.opera_disp_s1 import SHORT_NAME  # noqa: E402
from watchtower.radar import cmr  # noqa: E402
from watchtower.suites import slow  # noqa: E402

d = Path(tempfile.mkdtemp())
print(usgs_slow_landslides.load(d))
tr, ho = slow.sites(d, "train"), slow.sites(d, "heldout")
print("train", len(tr), "heldout", len(ho))
listed = {}
for la, lo in sorted({(int(a // 1), int(b // 1)) for a, b in zip(tr.lat, tr.lon)}):
    for g in cmr.latest_versions(cmr.search(SHORT_NAME, (lo, la, lo + 1, la + 1))):
        listed.setdefault(g["frame"], {})[(g["ref"], g["sec"])] = g
per_frame, sites_in, blocks = {}, Counter(), 0
for f, gs in listed.items():
    poly = next(iter(gs.values()))["polygon"]
    here = [s for s in tr.itertuples() if cmr.inside(s.lon, s.lat, poly)]
    if here:
        per_frame[f] = (len(gs), len(here), min(k[1] for k in gs), max(k[1] for k in gs))
        for s in here:
            sites_in[s.name] += 1
print("frames with training sites:", len(per_frame))
print("product reads (products x frame, each read covers all its sites):", sum(v[0] for v in per_frame.values()))
print("training sites in no frame:", len(tr) - len(sites_in), " in 1:", sum(1 for v in sites_in.values() if v == 1),
      " in 2+:", sum(1 for v in sites_in.values() if v >= 2))
for f, v in sorted(per_frame.items()):
    print(f"F{f}: products {v[0]}, sites {v[1]}, secondaries {v[2]}..{v[3]}")
