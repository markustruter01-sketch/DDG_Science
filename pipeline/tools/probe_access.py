"""Probe NASA access now: one DISP-S1 product header and one static layer for frame 18904. Prints status only."""
import sys
import time
sys.path.insert(0, "pipeline")
from watchtower.loaders.opera_disp_s1 import SHORT_NAME  # noqa: E402
from watchtower.loaders.opera_disp_slow import read_header  # noqa: E402
from watchtower.radar import cmr  # noqa: E402
from watchtower.radar.static import read_static  # noqa: E402

gs = [g for g in cmr.search(SHORT_NAME, (-118.35, 33.73, -118.33, 33.75)) if g["frame"] == 18904]
print("listed", len(gs))
for g in (gs[0], gs[-1]):
    t = time.time()
    try:
        h = read_header({**g}, tries=1)
        print("header OK", g["name"][:60], len(h["x"]), round(time.time() - t, 1), "s")
    except Exception as e:
        print("header FAIL", g["name"][:60], type(e).__name__, str(e)[:200])
try:
    print("static OK", read_static(18904, [("t", -118.34, 33.74)], (-118.35, 33.73, -118.33, 33.75))[0].get("los_up"))
except Exception as e:
    print("static FAIL", type(e).__name__, str(e)[:200])
