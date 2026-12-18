"""Remote HDF5 access to NASA Earthdata files.

The Earthdata token is used once per file, only on NASA hosts, to obtain a short-lived
signed storage link (watchtower.fetch.resolve_signed_url). The byte-range reads then go
to that link with no credential attached.
"""

from __future__ import annotations

import os

from watchtower.fetch import clean_token, resolve_signed_url

BLOCK = 2 * 1024 * 1024  # bytes per range request. PROPOSED; tuned by the probe's timings.


def token() -> str:
    t = clean_token(os.environ.get("EARTHDATA_TOKEN"))
    if not t:
        raise RuntimeError("EARTHDATA_TOKEN is not set")
    return t


def open_remote(url: str, block: int = BLOCK, fs=None):
    """A seekable remote file. Its .cache keeps hit/miss and byte counts for the run report."""
    import fsspec

    fs = fs or fsspec.filesystem("https")
    return fs.open(resolve_signed_url(url, token()), mode="rb", block_size=block, cache_type="blockcache")


def open_h5(url: str, block: int = BLOCK, fs=None):
    import h5py

    return h5py.File(open_remote(url, block, fs), "r")


def bytes_fetched(f) -> int | None:
    c = getattr(f, "cache", None)
    return getattr(c, "total_requested_bytes", None)
