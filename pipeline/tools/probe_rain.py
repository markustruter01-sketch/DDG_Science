"""WP3: can gridMET (US, about 4 km, daily, no login) serve one point? And publish nothing; copy the CC BY failure library to an artifact."""
import json
import urllib.parse
import urllib.request

for base in ("https://thredds.northwestknowledge.net/thredds/ncss/grid/agg_met_pr_1979_CurrentYear_CONUS.nc", "https://thredds.northwestknowledge.net/thredds/ncss/grid/MET/pr/pr_2017.nc",
             "http://thredds.northwestknowledge.net:8080/thredds/ncss/agg_met_pr_1979_CurrentYear_CONUS.nc", "http://thredds.northwestknowledge.net:8080/thredds/ncss/grid/MET/pr/pr_2017.nc"):
    u = base + "?" + urllib.parse.urlencode({"var": "precipitation_amount", "latitude": 35.866, "longitude": -121.43, "time_start": "2017-01-05T00:00:00Z", "time_end": "2017-01-12T00:00:00Z", "accept": "csv"})
    try:
        with urllib.request.urlopen(u, timeout=60) as r:
            print("RAIN", base, r.status, r.read(900).decode().replace("\n", " / "))
    except Exception as e:
        print("RAIN", base, type(e).__name__, str(e)[:150], getattr(e, "read", lambda: b"")()[:200])
for u in ("https://www.climatologylab.org/gridmet.html", "https://www.northwestknowledge.net/metdata/data/"):
    try:
        t = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read().decode("utf8", "replace")
        for k in ("public domain", "Creative Commons", "CC0", "licen", "pr_2026", "pr_2017"):
            i = t.find(k)
            print("LIC", u, k, i, " ".join(t[max(0, i - 200):i + 250].split()) if i >= 0 else "")
    except Exception as e:
        print("LIC", u, type(e).__name__, e)
json.dump({}, open("/dev/null", "w"))
open("code.zip", "wb").write(urllib.request.urlopen("https://zenodo.org/records/16400500/files/code.zip?download=1", timeout=120).read())
