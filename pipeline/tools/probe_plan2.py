"""Build plan 2, before any registration: (1) which passes and what geometry NASA has at the two gate sites (dates and geometry only,
no displacement layer is opened); (2) can our Earthdata token read IMERG rain at one point; (3) what the public failure library holds."""
import io
import json
import os
import urllib.parse
import urllib.request
import zipfile

from watchtower.accuracy.slow_sight import downslope_los
from watchtower.radar import cmr
from watchtower.radar.static import read_static

SITES = {"rolling-hills-estates": (-118.3888, 33.7637, "20220701", "20230708"), "mud-creek": (-121.4309, 35.86602, "20160701", "20170520")}
for n, (lon, lat, a, b) in SITES.items():
    gs = cmr.latest_versions(cmr.search("OPERA_L3_DISP-S1_V1", (lon - .01, lat - .01, lon + .01, lat + .01)))
    for f in sorted({g["frame"] for g in gs}):
        mine = [g for g in gs if g["frame"] == f]
        d = sorted(g["sec"][:8] for g in mine)
        w = [x for x in d if a <= x <= b]
        print("PASSES", n, f, "all", len(d), d[0], d[-1], "| in window", len(w), "last", w[-6:], "refs", sorted({g["ref"][:8] for g in mine if a <= g["sec"][:8] <= b}))
        try:
            for r in read_static(f, [(n, lon, lat)], (lon - .01, lat - .01, lon + .01, lat + .01), cmr.search):
                print("GEOM", n, f, json.dumps(r, default=str), "downslope", downslope_los((r["los_east"], r["los_north"], r["los_up"]), r["slope_deg"], r["aspect_deg"]))
        except Exception as e:
            print("GEOM failed", n, f, type(e).__name__, str(e)[:200])

tok = os.environ["EARTHDATA_TOKEN"].strip()


class Keep(urllib.request.HTTPRedirectHandler):           # the token goes to NASA hosts only
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        r = super().redirect_request(req, fp, code, msg, headers, newurl)
        if r and not (urllib.parse.urlparse(newurl).hostname or "").endswith(".nasa.gov"):
            r.headers.pop("Authorization", None)
        return r


op = urllib.request.build_opener(Keep)


def get(url, auth=True, n=None):
    q = urllib.request.Request(url, headers={"User-Agent": "ddg-kestrel", **({"Authorization": "Bearer " + tok} if auth else {})})
    with op.open(q, timeout=90) as r:
        return r.status, r.headers.get("Content-Type"), r.read(n) if n else r.read()


for v in ("GPM_3IMERGDL_07_precipitation", "GPM_3IMERGDF_07_precipitation"):
    try:
        s, t, b = get("https://api.giovanni.earthdata.nasa.gov/timeseries?" + urllib.parse.urlencode(
            {"data": v, "location": "[35.866,-121.431]", "time": "2016-07-01T00:00:00/2017-06-30T23:59:59"}))
        print("RAIN giovanni", v, s, t, len(b), b[:700].decode("utf8", "replace").replace("\n", " / "))
    except Exception as e:
        print("RAIN giovanni", v, type(e).__name__, str(e)[:200], getattr(e, "read", lambda: b"")()[:300])
gr = json.load(urllib.request.urlopen("https://cmr.earthdata.nasa.gov/search/granules.json?short_name=GPM_3IMERGDL&version=07&temporal=2017-01-08,2017-01-08", timeout=60))["feed"]["entry"][0]
for link in [x["href"] for x in gr["links"] if x["href"].startswith("https")][:6]:
    print("RAIN link", link)
    if link.endswith((".nc4", ".nc")):
        try:
            s, t, b = get(link)
            print("RAIN file", s, t, len(b), b[:8])
        except Exception as e:
            print("RAIN file", type(e).__name__, str(e)[:200])

s, t, b = get("https://zenodo.org/records/16400500/files/code.zip?download=1", auth=False)
z = zipfile.ZipFile(io.BytesIO(b))
print("LIB", s, len(b), len(z.namelist()), "files")
for i in z.infolist():
    if not i.is_dir():
        print("LIB ", i.file_size, i.filename)
