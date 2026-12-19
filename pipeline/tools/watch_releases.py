"""Weekly watch for data releases the plan is waiting on. Writes summaries/release_watch.json; changes nothing else.

Watching: NASA OPERA DISP-NI (ground movement from the NISAR L-band radar, which sees through
vegetation). NASA's product page listed it for September 2026; earlier notes said February 2027.
Also: the InFORM model weights (github.com/ashutoshgi/InFORM, Apache 2.0). Its README on
15 Dec 2026 said the checkpoint download "will be added when the model weights are published".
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
    try:
        req = urllib.request.Request("https://api.github.com/repos/ashutoshgi/InFORM/releases",
                                     headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            rel = [{"tag": x.get("tag_name"), "published_at": x.get("published_at"),
                    "assets": [a.get("name") for a in x.get("assets", [])]} for x in json.load(r)]
        inform = {"releases": rel, "weights_listed": any(a.endswith((".pt", ".pth", ".safetensors")) for x in rel for a in x["assets"])}
    except Exception as e:  # recorded, never hidden
        inform = {"error": f"{type(e).__name__}: {e}"}
    out = Path(data_dir) / "summaries" / "release_watch.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"opera_disp_ni": {"listed_in_nasa_catalogue": bool(hits), "collections": hits},
                               "inform_model": inform},
                              indent=1, sort_keys=True) + "\n")
    print(out.read_text())


if __name__ == "__main__":
    main(sys.argv[1])
