"""Metadata only: newest DISP-S1 pass listed and its listing date, for the pilot frames and a sample of slow-slide and volcano frames."""
import json
import sys
from collections import defaultdict
sys.path.insert(0, "pipeline")
from watchtower.loaders.opera_disp_s1 import SHORT_NAME  # noqa: E402
from watchtower.radar import cmr  # noqa: E402

pts = {"pilot P311": (-118.6, 37.0), "Coso": (-117.8, 36.0), "Long Valley": (-118.87, 37.7), "Kilauea": (-155.28, 19.41), "Mauna Loa": (-155.6, 19.47),
       "Eel River CA": (-123.5, 40.1), "Big Sur": (-121.4, 35.9), "Palos Verdes": (-118.36, 33.74), "Poas": (-84.23, 10.2), "Popocatepetl": (-98.62, 19.02),
       "Yellowstone": (-110.6, 44.6), "Three Sisters": (-121.8, 44.1), "Masaya": (-86.16, 11.98), "Campi check none": (14.1, 40.8)}
for n, (x, y) in pts.items():
    fr = defaultdict(list)
    for g in cmr.search(SHORT_NAME, (x - .01, y - .01, x + .01, y + .01)):
        if cmr.inside(x, y, g["polygon"]):
            fr[g["frame"]].append(g)
    for f, gs in sorted(fr.items()):
        s = max(gs, key=lambda g: g["sec"])
        print("ROW", json.dumps([n, f, len({g['sec'] for g in gs}), min(g["sec"] for g in gs)[:8], s["sec"][:8], (s.get("inserted") or "")[:10]]))
