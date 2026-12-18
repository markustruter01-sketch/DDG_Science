"""Probe: fetch a tiny sample from a source and print its shape.

Used to clear a registry row's open checks (field names, formats) by reading
the live service itself, before any loader is written. Reads at most
MAX_BYTES per URL. Only sources with no login are probed here.
"""

from __future__ import annotations

import urllib.request

from watchtower.sources import registry

MAX_BYTES = 9000

# One or two small requests per source. Kept beside the probe, not in the registry,
# because these are throwaway sample requests, not the loader's access method.
PROBES: dict[str, list[str]] = {
    "usgs_earthquakes": [
        "https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&starttime=2026-12-01&endtime=2026-12-02&minmagnitude=5",
    ],
    "usgs_hans": [
        "https://volcanoes.usgs.gov/vsc/api/hansApi/newest",
        "https://volcanoes.usgs.gov/hans-public/api/volcano/getElevatedVolcanoes",
    ],
    "smithsonian_gvp": [
        "https://webservices.volcano.si.edu/geoserver/GVP-VOTW/wfs?service=WFS&version=2.0.0&request=GetFeature"
        "&typeName=GVP-VOTW:Smithsonian_VOTW_Holocene_Eruptions&count=3&outputFormat=csv",
        "https://webservices.volcano.si.edu/geoserver/GVP-VOTW/wfs?service=WFS&version=2.0.0&request=GetFeature"
        "&typeName=GVP-VOTW:Smithsonian_VOTW_Holocene_Volcanoes&count=3&outputFormat=csv",
    ],
    "its_live": [
        "https://its-live-data.s3.amazonaws.com/datacubes/catalog_v02.json",
        "https://stac.itslive.cloud/collections",
    ],
    "ngl_gps": [
        "https://geodesy.unr.edu/gps/ngl.acn.IGS20.txt",
        "https://geodesy.unr.edu/NGLStationPages/DataHoldings.txt",
        "https://geodesy.unr.edu/NGLStationPages/llh.out",
        "https://geodesy.unr.edu/gps_timeseries/IGS20/tenv3/IGS20/P311.tenv3",
        "https://geodesy.unr.edu/gps_timeseries/tenv3/IGS20/P311.tenv3",
    ],
}
}


def probe(source_id: str) -> None:
    sources, _ = registry.load()
    if source_id not in sources:
        raise SystemExit(f"{source_id} is not in the registry")
    for url in PROBES[source_id]:
        print(f"\n=== {source_id} :: {url}")
        req = urllib.request.Request(url, headers={"User-Agent": "DDG-Science-probe/0.0 (github.com/markustruter01-sketch/DDG_Science)"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read(MAX_BYTES)
                print("status", r.status, "| type", r.headers.get("content-type"), "| length", r.headers.get("content-length"))
                print(body.decode("utf-8", errors="replace"))
        except Exception as e:  # a probe reports failures; it never hides them
            print("FAILED:", type(e).__name__, e)
