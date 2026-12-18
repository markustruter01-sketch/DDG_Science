"""One HTTP client for every loader: identifies us, has a timeout, never retries silently."""

from __future__ import annotations

import urllib.parse
import urllib.request

USER_AGENT = "DDG-Kestrel/0.0 (+https://github.com/markustruter01-sketch/DDG_Science)"


def get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


class _DropAuthOnHostChange(urllib.request.HTTPRedirectHandler):
    """NASA data links redirect to signed cloud-storage URLs, which reject a second credential."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            new.remove_header("Authorization")
        return new


def earthdata_opener(token: str) -> urllib.request.OpenerDirector:
    """Sends the Earthdata token to NASA hosts only, never onward to a redirect target elsewhere."""

    class _Auth(urllib.request.BaseHandler):
        def http_request(self, req):
            host = urllib.parse.urlsplit(req.full_url).netloc
            if host.endswith(".earthdatacloud.nasa.gov") or host.endswith(".earthdata.nasa.gov"):
                req.add_unredirected_header("Authorization", f"Bearer {token}")
            return req

        https_request = http_request

    return urllib.request.build_opener(_Auth(), _DropAuthOnHostChange())


def clean_token(raw: str | None) -> str | None:
    """Tolerate the usual paste slips: spaces, line breaks, quotes, or a leading 'Bearer'."""
    if not raw:
        return None
    t = raw.strip().strip('"').strip("'").strip()
    if t.lower().startswith("bearer "):
        t = t[7:].strip()
    return t or None


def token_shape(t: str | None) -> str:
    """Describe a token without revealing it (Earthdata tokens are JWTs: three dot-separated parts)."""
    if not t:
        return "missing"
    return f"length {len(t)}, {t.count('.') + 1} parts, {'looks like a JWT' if t.startswith('eyJ') and t.count('.') == 2 else 'NOT JWT-shaped'}"
