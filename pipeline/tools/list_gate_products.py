"""WP2: the frozen product lists for the two gate drafts (names, dates and links only; no file is opened)."""
import base64
import gzip
import json

from watchtower.accuracy.gate import products_for

d = {"gate-mud-creek-v1": products_for(11116, -121.4309, 35.86602, "20160701", "20170519"),
     "gate-rolling-hills-v1": products_for(36540, -118.3888, 33.7637, "20161101", "20230630")}
b = base64.b64encode(gzip.compress(json.dumps(d).encode())).decode()
for i in range(0, len(b), 3000):
    print("LIST", b[i:i + 3000])
