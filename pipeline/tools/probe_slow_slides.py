"""Probe the USGS slow-moving landslide inventory (doi:10.5066/P9OY7FZK) on ScienceBase. Prints facts; changes nothing."""

import io
import json
import sys
import zipfile

sys.path.insert(0, "pipeline")
from watchtower.fetch import get  # noqa: E402

ITEM = "https://www.sciencebase.gov/catalog/item/5f7c952382ce1d74e7db53c3?format=json"
item = json.loads(get(ITEM))
print("title:", item.get("title"))
for f in item.get("files", []):
    print("file:", f.get("name"), f.get("size"), f.get("contentType"), f.get("url"))
url = next(f["url"] for f in item["files"] if f["name"].endswith(".zip"))
z = zipfile.ZipFile(io.BytesIO(get(url)))
for n in z.namelist():
    print("member:", n, z.getinfo(n).file_size)
prj = [n for n in z.namelist() if n.endswith(".prj")]
for n in prj:
    print("prj", n, z.read(n)[:400])
import shapefile  # noqa: E402
for shp in [n for n in z.namelist() if n.endswith(".shp")]:
    base = shp[:-4]
    r = shapefile.Reader(shp=io.BytesIO(z.read(shp)), shx=io.BytesIO(z.read(base + ".shx")), dbf=io.BytesIO(z.read(base + ".dbf")))
    print(shp, "shapeType", r.shapeTypeName, "records", len(r), "bbox", r.bbox)
    print("fields", r.fields[1:])
    for rec in r.records()[:3]:
        print("record", rec.as_dict())
    s0 = r.shape(0)
    print("first shape points", len(s0.points), s0.points[:2])
