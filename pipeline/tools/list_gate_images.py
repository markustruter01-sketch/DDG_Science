"""Second gate: the frozen image list for Mud Creek (names, dates and links only; no file is opened)."""
import base64
import gzip
import json

from watchtower.loaders import opera_cslc as C

im = [g for g in C.search(-121.4309, 35.86602) if g["burst"] == "T042-088927-IW2" and "20160701" <= g["date"][:8] <= "20170519"]
b = base64.b64encode(gzip.compress(json.dumps(im).encode())).decode()
for i in range(0, len(b), 3000):
    print("LIST", b[i:i + 3000])
