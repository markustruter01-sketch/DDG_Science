"""Print the shape of the Nevada Geodetic Lab steps list (known GPS jumps). Changes nothing."""
import sys
import urllib.request

sys.path.insert(0, "pipeline")
from watchtower.fetch import USER_AGENT  # noqa: E402

URL = "https://geodesy.unr.edu/NGLStationPages/steps.txt"
with urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": USER_AGENT}), timeout=120) as r:
    lines = r.read().decode("latin-1").splitlines()
print("lines", len(lines))
for ln in lines[:8]:
    print(repr(ln))
for sta in ("SAWC", "HOTK", "KNOL", "P595"):
    print(sta, [ln for ln in lines if ln.startswith(sta)][:6])
