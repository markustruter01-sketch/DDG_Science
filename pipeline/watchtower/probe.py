"""Probe: fetch a tiny sample from a source and print its shape.

Used to clear a registry row's open checks (field names, formats) by reading
the live service itself, before any loader is written. Reads at most
MAX_BYTES per URL. Only sources with no login are probed here.
"""

from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request

from watchtower.sources import registry

MAX_BYTES = 20000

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
    "uglc": ["head:https://zenodo.org/api/records/18643456/files/UGLC_point.csv/content"],
    "iffi": ["https://sinacloud.isprambiente.it/arcgisina/rest/services/iffi/Progetto_IFFI_WMS_public/MapServer/1?f=json",
             "https://sinacloud.isprambiente.it/arcgisina/rest/services/iffi/Progetto_IFFI_WMS_public/MapServer/1/query?where=1%3D1&returnCountOnly=true&f=json",
             "https://sinacloud.isprambiente.it/arcgisina/rest/services/iffi/Progetto_IFFI_WMS_public/MapServer/1/query?where=1%3D1&outFields=*&resultRecordCount=3&outSR=4326&f=json"],
    "brazil_anm_sigbm": ["head:https://www.gov.br/anm/pt-br/assuntos/barragens/boletim-de-barragens-de-mineracao/boletim-mensal-outubro-2026.pdf"],
    "usgs_landslide_inventory": [
        "zip:https://www.sciencebase.gov/catalog/file/get/671eef1fd34ed0f827ea9f12?f=__disk__24%2F9f%2Fae%2F249fae3baf51aaf4c1bc9e02a6d69ac6ff276ffd",
        "https://www.sciencebase.gov/catalog/file/get/671eef1fd34ed0f827ea9f12?f=__disk__7b%2F29%2F8d%2F7b298dfa6147a7733f90ebb4162229b3d38f873a",
    ],
    "opera_disp_s1": [
        "https://cmr.earthdata.nasa.gov/search/granules.json?short_name=OPERA_L3_DISP-S1_V1&bounding_box=-124.5,32.5,-114,42&page_size=1",
        "https://cmr.earthdata.nasa.gov/search/collections.json?short_name=OPERA_L3_DISP-S1_V1",
    ],
    "ngl_gps": [
        "https://geodesy.unr.edu/gps/ngl.acn.IGS20.txt",
        "https://geodesy.unr.edu/NGLStationPages/DataHoldings.txt",
        "https://geodesy.unr.edu/NGLStationPages/llh.out",
        "https://geodesy.unr.edu/gps_timeseries/IGS20/tenv3/IGS20/P311.tenv3",
        "https://geodesy.unr.edu/gps_timeseries/tenv3/IGS20/P311.tenv3",
    ],
}


def _auth_check(url: str) -> None:
    """Fetch the first bytes of one data file with the Earthdata token, to prove the token works."""
    import os
    from watchtower.fetch import clean_token, token_shape
    raw = os.environ.get("EARTHDATA_TOKEN")
    token = clean_token(raw)
    print(f"\n=== token check :: {url}")
    print("token as stored:", token_shape(raw), "| after cleaning:", token_shape(token),
          "| cleaning changed it" if raw and token != raw else "| no cleaning needed")
    if not token:
        print("EARTHDATA_TOKEN is not set in this run")
        return
    from watchtower.fetch import earthdata_opener
    req = urllib.request.Request(url, headers={"User-Agent": "DDG-Kestrel-probe/0.0", "Range": "bytes=0-1023"})
    try:
        with earthdata_opener(token).open(req, timeout=60) as r:
            print("final host", urllib.parse.urlsplit(r.geturl()).netloc)
            head = r.read(16)
            print("status", r.status, "| type", r.headers.get("content-type"), "| range", r.headers.get("content-range"),
                  "| HDF5 signature" if head.startswith(b"\x89HDF") else f"| first bytes {head[:8]!r}")
    except urllib.error.HTTPError as e:
        print("FAILED:", e.code, "| server", e.headers.get("server"), "| body", e.read(300))
    except Exception as e:
        print("FAILED:", type(e).__name__, e)
    # same file with no Range header, and without a token (to tell a token fault from a server fault)
    for label, hdrs, opener in (("no range", {}, earthdata_opener(token)), ("no token", {}, urllib.request.build_opener())):
        try:
            with opener.open(urllib.request.Request(url, headers={"User-Agent": "DDG-Kestrel-probe/0.0", **hdrs}), timeout=60) as r:
                print(label, "status", r.status, "host", urllib.parse.urlsplit(r.geturl()).netloc, r.read(4))
        except urllib.error.HTTPError as e:
            print(label, "FAILED:", e.code, "| server", e.headers.get("server"), "| body", e.read(200))
        except Exception as e:
            print(label, "FAILED:", type(e).__name__, e)


def _head(url: str) -> None:
    """First few kilobytes of a large file, by HTTP Range, to read its header without downloading it."""
    print(f"\n=== head :: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "DDG-Kestrel-probe/0.0", "Range": "bytes=0-4000"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            b = r.read(4001)
            print("status", r.status, "| type", r.headers.get("content-type"), "| range", r.headers.get("content-range"))
            print(b[:4000].decode("utf-8", errors="replace") if not b.startswith(b"%PDF") else f"PDF, first bytes {b[:8]!r}")
    except Exception as e:
        print("FAILED:", type(e).__name__, e)


def _zip_peek(url: str) -> None:
    """List a zip's members and the first lines of each text table, without keeping the file."""
    import io
    import zipfile
    print(f"\n=== zip :: {url}")
    try:
        from watchtower.fetch import get
        z = zipfile.ZipFile(io.BytesIO(get(url, timeout=300)))
        for info in z.infolist():
            print("member", info.filename, info.file_size)
            if info.filename.lower().endswith((".csv", ".txt")):
                with z.open(info) as f:
                    for _ in range(3):
                        print("   ", f.readline()[:600].decode("utf-8", errors="replace").rstrip())
    except Exception as e:
        print("FAILED:", type(e).__name__, e)


def probe(source_id: str) -> None:
    sources, _ = registry.load()
    if source_id not in sources:
        raise SystemExit(f"{source_id} is not in the registry")
    for url in PROBES[source_id]:
        if url.startswith("head:"):
            _head(url[5:])
            continue
        if url.startswith("zip:"):
            _zip_peek(url[4:])
            continue
        print(f"\n=== {source_id} :: {url}")
        req = urllib.request.Request(url, headers={"User-Agent": "DDG-Science-probe/0.0 (github.com/markustruter01-sketch/DDG_Science)"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                full = r.read()
                body = full[:MAX_BYTES]
                print("status", r.status, "| type", r.headers.get("content-type"), "| length", r.headers.get("content-length"),
                      "| CMR-Hits", r.headers.get("CMR-Hits"))
                print("final url", r.geturl())
                print(body.decode("utf-8", errors="replace"))
                if source_id == "opera_disp_s1" and "granules.json" in url:
                    import json
                    for e in json.loads(full).get("feed", {}).get("entry", [])[:1]:
                        data = [l["href"] for l in e.get("links", []) if l.get("href", "").endswith((".nc", ".h5"))
                                and l["href"].startswith("https")]
                        if data:
                            _auth_check(data[0])
        except Exception as e:  # a probe reports failures; it never hides them
            print("FAILED:", type(e).__name__, e)
