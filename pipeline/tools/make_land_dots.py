"""Build the dashboard globe's land dots from Natural Earth land outlines.

Input: land-110m.json from the npm package world-atlas 2.0.2 (TopoJSON of
Natural Earth 1:110m land; Natural Earth data is public domain).
Output: JSON of evenly spaced points on the sphere that fall on land.

    python make_land_dots.py land-110m.json out.json [count]
"""
import json
import math
import sys

from shapely.geometry import Point, shape
from shapely.ops import unary_union
from shapely.prepared import prep


def decode(topo):
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)

    def ring(idxs):
        out = []
        for i in idxs:
            pts = arcs[i] if i >= 0 else arcs[~i][::-1]
            out += pts[1:] if out else pts
        return out

    polys = []
    for g in topo["objects"]["land"]["geometries"]:
        coords = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]]
        for poly in coords:
            polys.append(shape({"type": "Polygon", "coordinates": [ring(r) for r in poly]}).buffer(0))
    return unary_union(polys)


def main(src, dst, count=16000):
    land = prep(decode(json.load(open(src))))
    golden = math.pi * (3 - math.sqrt(5))
    dots = []
    for i in range(count):
        z = 1 - 2 * (i + 0.5) / count
        lat = math.degrees(math.asin(z))
        lon = (math.degrees(golden * i) + 180) % 360 - 180
        if land.contains(Point(lon, lat)):
            dots.append([round(lat, 2), round(lon, 2)])
    json.dump({"meta": {"source": "Natural Earth 1:110m land (public domain), via npm world-atlas 2.0.2",
                        "method": f"Fibonacci sphere, {count} samples, kept if on land",
                        "generator": "pipeline/tools/make_land_dots.py"},
               "dots": dots}, open(dst, "w"), separators=(",", ":"))
    print(len(dots), "land dots of", count)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], *(int(a) for a in sys.argv[3:4]))
