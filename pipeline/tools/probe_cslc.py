"""Own radar processing, step 0. Does NASA's coregistered radar image archive (OPERA CSLC-S1) cover our ground back to 2016, what is in a
file, and what does a small window cost? Lists names and dates at Mud Creek (held out: NO file there is opened) and opens one file at an
OPEN training slide only."""
import json
import re
import time
import urllib.parse
import urllib.request

import h5py
import numpy as np

from watchtower.radar.remote import bytes_fetched, open_remote

API = "https://cmr.earthdata.nasa.gov/search/granules.umm_json?"


def search(lon, lat, short="OPERA_L2_CSLC-S1_V1"):
    out, after = [], None
    while True:
        q = urllib.request.Request(API + urllib.parse.urlencode({"short_name": short, "point": f"{lon},{lat}", "page_size": 2000}))
        if after:
            q.add_header("CMR-Search-After", after)
        with urllib.request.urlopen(q, timeout=90) as r:
            items, after = json.load(r)["items"], r.headers.get("CMR-Search-After")
        out += items
        if not items or not after:
            return out


def show(tag, items):
    by = {}
    for i in items:
        n = i["umm"]["GranuleUR"]
        m = re.search(r"_(T\d+-\d+-IW\d)_(\d{8})T", n)
        if m:
            by.setdefault(m.group(1), set()).add(m.group(2))
    for b, d in sorted(by.items()):
        d = sorted(d)
        print("COVER", tag, b, len(d), d[0], d[-1], "| Jul 2016-20 May 2017:", len([x for x in d if "20160701" <= x < "20170520"]),
              "| by year", {y: sum(x.startswith(y) for x in d) for y in sorted({x[:4] for x in d})})


show("mud-creek", search(-121.4309, 35.86602))
open_site = json.load(open("../site.json")) if False else (-118.37, 33.74)
items = search(*open_site)
show("palos-verdes", items)
if items:
    u = sorted(items, key=lambda i: i["umm"]["GranuleUR"])[len(items) // 2]["umm"]
    urls = [x["URL"] for x in u["RelatedUrls"] if x["URL"].endswith(".h5")]
    print("FILE", u["GranuleUR"], urls, [x for x in u.get("DataGranule", {}).get("ArchiveAndDistributionInformation", [])][:2])
    url = next(x for x in urls if x.startswith("https"))
    t = time.time()
    f = open_remote(url, 256 * 1024)
    with h5py.File(f, "r") as h:
        def see(n, o):
            if isinstance(o, h5py.Dataset) and o.ndim >= 1 and o.size > 1:
                print("LAYER", n, o.shape, o.dtype, o.chunks, str(o.attrs.get("long_name", o.attrs.get("description", "")))[:140])
        h.visititems(see)
        d = h["data/VV"]
        b0 = bytes_fetched(f)
        r, c = d.shape[0] // 2, d.shape[1] // 2
        a = d[r:r + 256, c:c + 256]
        print("COST open", b0, "window 256x256", bytes_fetched(f) - b0, "seconds", round(time.time() - t, 1), "finite", float(np.isfinite(a).mean()),
              "dx", float(h["data/x_coordinates"][1] - h["data/x_coordinates"][0]), "dy", float(h["data/y_coordinates"][1] - h["data/y_coordinates"][0]))
