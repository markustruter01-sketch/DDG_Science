"""Weekly watch for data releases the plan is waiting on. Writes summaries/release_watch.json; changes nothing else.

Watching: NASA OPERA DISP-NI (ground movement from the NISAR L-band radar, which sees through
vegetation). NASA's product page listed it for September 2026; earlier notes said February 2027.
"""

import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, "pipeline")
from watchtower.fetch import USER_AGENT  # noqa: E402

URL = "https://cmr.earthdata.nasa.gov/search/collections.json?keyword=OPERA%20DISP-NI&page_size=50"


def main(data_dir: str) -> None:
    with urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": USER_AGENT}), timeout=60) as r:
        entries = json.load(r)["feed"]["entry"]
    hits = [{"short_name": e.get("short_name"), "title": e.get("title"), "time_start": e.get("time_start")}
            for e in entries if "DISP-NI" in (e.get("short_name", "") + e.get("title", "")).upper().replace("_", "-")]
    out = Path(data_dir) / "summaries" / "release_watch.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"opera_disp_ni": {"listed_in_nasa_catalogue": bool(hits), "collections": hits}},
                              indent=1, sort_keys=True) + "\n")
    print(out.read_text())


if __name__ == "__main__":
    main(sys.argv[1])
