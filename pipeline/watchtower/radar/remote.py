"""Remote HDF5 access to NASA Earthdata files with an Earthdata bearer token.

The token goes to NASA's download host only. The data host redirects to signed
cloud-storage links; aiohttp drops the Authorization header on that cross-host
redirect (checked by the probe: the byte range comes back from the storage host).
"""

from __future__ import annotations

import os

from watchtower.fetch import USER_AGENT, clean_token

BLOCK = 4 * 1024 * 1024  # bytes per range request. PROPOSED; tuned by the probe's timings.


def https_fs():
    import fsspec

    token = clean_token(os.environ.get("EARTHDATA_TOKEN"))
    if not token:
        raise RuntimeError("EARTHDATA_TOKEN is not set")
    return fsspec.filesystem("https", client_kwargs={"headers": {"Authorization": f"Bearer {token}",
                                                                   "User-Agent": USER_AGENT}})


def open_h5(url: str, fs=None):
    import h5py

    fs = fs or https_fs()
    f = fs.open(url, mode="rb", block_size=BLOCK, cache_type="blockcache")
    return h5py.File(f, "r")
