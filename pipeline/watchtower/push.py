"""Signed push of compact results to the dashboard's ingest endpoint (handoff 4.4, 4.7).

The request body is canonical JSON. The signature is HMAC-SHA256 over
"<timestamp>.<body>" with the shared key in the INGEST_SIGNING_KEY secret.
The dashboard must verify the signature and reject old timestamps.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time
import urllib.request

from watchtower.canonical import canonical

MAX_SKEW_SECONDS = 300  # PROPOSED replay window; the dashboard enforces the same value


def sign(body: bytes, timestamp: str, key: str) -> str:
    return hmac.new(key.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


def verify(body: bytes, timestamp: str, signature: str, key: str, now: float | None = None) -> bool:
    if abs((now if now is not None else time.time()) - float(timestamp)) > MAX_SKEW_SECONDS:
        return False
    return hmac.compare_digest(sign(body, timestamp, key), signature)


def build_request(url: str, record: dict, key: str, now: float | None = None) -> urllib.request.Request:
    body = canonical(record)
    ts = str(int(now if now is not None else time.time()))
    return urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "X-Watchtower-Timestamp": ts,
        "X-Watchtower-Signature": sign(body, ts, key),
    })


def push(record: dict) -> int:
    """Send one record. Needs DASHBOARD_INGEST_URL and INGEST_SIGNING_KEY in the environment."""
    url, key = os.environ.get("DASHBOARD_INGEST_URL"), os.environ.get("INGEST_SIGNING_KEY")
    if not url or not key:
        raise RuntimeError("DASHBOARD_INGEST_URL and INGEST_SIGNING_KEY must both be set")
    with urllib.request.urlopen(build_request(url, record, key), timeout=30) as resp:
        return resp.status
