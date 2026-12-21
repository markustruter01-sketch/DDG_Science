"""Where does NASA's 502 come from? Follows the redirect chain by hand and prints each host and status (no secrets)."""
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
sys.path.insert(0, "pipeline")
from watchtower.fetch import USER_AGENT  # noqa: E402
from watchtower.loaders.opera_disp_s1 import SHORT_NAME  # noqa: E402
from watchtower.radar import cmr  # noqa: E402
from watchtower.radar.remote import token  # noqa: E402

g = [g for g in cmr.search(SHORT_NAME, (-118.35, 33.73, -118.33, 33.75)) if g["frame"] == 18904][-1]
tok = token()
print("token length", len(tok), "dots", tok.count("."))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


op = urllib.request.build_opener(NoRedirect())
try:
    op.open(urllib.request.Request(g["url"], headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0"}), timeout=60)
except urllib.error.HTTPError as e:
    print("no-token", e.code, "->", urllib.parse.urlsplit(e.headers.get("Location") or "").netloc)
static = [x for x in cmr.search("OPERA_L3_DISP-S1-STATIC_V1", (-118.35, 33.73, -118.33, 33.75), any_file=True)][:1]
for x in static:
    try:
        op.open(urllib.request.Request(x["urls"][0], headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0",
                                                             "Authorization": f"Bearer {tok}"}), timeout=60)
        print("static first hop OK")
    except urllib.error.HTTPError as e:
        print("static first hop", e.code, urllib.parse.urlsplit(x["urls"][0]).netloc, e.read(120))
url = g["url"]
for step in range(6):
    host = urllib.parse.urlsplit(url).netloc
    h = {"User-Agent": USER_AGENT, "Range": "bytes=0-0"}
    if host.endswith(("earthdata.nasa.gov", "asf.alaska.edu", "earthdatacloud.nasa.gov")):
        h["Authorization"] = f"Bearer {tok}"
    try:
        r = op.open(urllib.request.Request(url, headers=h), timeout=60)
        print(step, host, r.status, "final")
        break
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location")
        body = e.read(300).decode("utf-8", "replace").replace("\n", " ")
        print(step, host, e.code, "->", urllib.parse.urlsplit(loc).netloc if loc else None, "| body:", body[:200])
        if not loc:
            break
        url = urllib.parse.urljoin(url, loc)
