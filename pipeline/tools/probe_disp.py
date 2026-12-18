"""Probe one OPERA DISP-S1 granule: list its layout and time a small remote read. Run on GitHub Actions."""
import json
import sys
import time
import urllib.request

sys.path.insert(0, "pipeline")
from watchtower.radar.remote import https_fs, open_h5  # noqa: E402

CMR = "https://cmr.earthdata.nasa.gov/search/granules.umm_json?short_name=OPERA_L3_DISP-S1_V1&point={lon},{lat}&page_size=2000"
lon, lat = float(sys.argv[1]), float(sys.argv[2])
umm = json.loads(urllib.request.urlopen(CMR.format(lon=lon, lat=lat), timeout=60).read())
items = umm["items"]
frames = {}
for it in items:
    name = it["umm"]["GranuleUR"]
    frames.setdefault(name.split("_")[4], []).append(it)
print("granules at point:", len(items), "| frames:", {k: len(v) for k, v in frames.items()})
it = items[0]["umm"]
print("example name:", it["GranuleUR"])
all_nc = [u["URL"] for u in it["RelatedUrls"] if u["URL"].startswith("https") and u["URL"].endswith(".nc")]
print("all https .nc urls:", all_nc)
urls = [u for u in all_nc if "earthdatacloud.nasa.gov" in u]
print("data urls:", urls[:2])
print("other related types:", sorted({(u.get("Type"), u["URL"].rsplit(".", 1)[-1]) for u in it["RelatedUrls"]}))
fs = https_fs()
t0 = time.time()
with open_h5(urls[0], fs) as h:
    t1 = time.time()
    print(f"open: {t1 - t0:.1f}s")
    def show(name, obj):
        if hasattr(obj, "shape"):
            print(f"  {name} shape={obj.shape} dtype={obj.dtype} chunks={obj.chunks} comp={obj.compression}",
                  {k: (v.decode() if isinstance(v, bytes) else (str(v)[:160])) for k, v in obj.attrs.items()
                   if k not in ("DIMENSION_LIST", "REFERENCE_LIST")})
    h.visititems(show)
    print("root attrs:", {k: str(v)[:200] for k, v in h.attrs.items()})
    for g in ("identification", "metadata"):
        if g in h:
            for k in list(h[g].keys())[:60]:
                try:
                    v = h[g][k][()]
                    print(f"  {g}/{k} =", (v.decode() if isinstance(v, bytes) else str(v))[:200])
                except Exception as e:
                    print(f"  {g}/{k} (group or unreadable: {type(e).__name__})")
    x, y = h["x"][()], h["y"][()]
    print("x", x[0], x[-1], len(x), "y", y[0], y[-1], len(y))
    t2 = time.time()
    r, c = len(y) // 2, len(x) // 2
    win = h["displacement"][r - 2:r + 3, c - 2:c + 3]
    print(f"5x5 window read: {time.time() - t2:.1f}s values {win.ravel()[:5]}")
print(f"total {time.time() - t0:.1f}s")
