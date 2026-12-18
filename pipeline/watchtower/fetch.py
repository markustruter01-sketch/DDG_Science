"""One HTTP client for every loader: identifies us, has a timeout, never retries silently."""

from __future__ import annotations

import urllib.request

USER_AGENT = "DDG-Kestrel/0.0 (+https://github.com/markustruter01-sketch/DDG_Science)"


def get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()
