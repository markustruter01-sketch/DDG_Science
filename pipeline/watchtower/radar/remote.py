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


def open_h5(url: str, fs=None):
    import fsspec
    import h5py

    fs = fs or fsspec.filesystem("https")
    signed = resolve_signed_url(url, token())
    f = fs.open(signed, mode="rb", block_size=BLOCK, cache_type="blockcache")
    return h5py.File(f, "r")
