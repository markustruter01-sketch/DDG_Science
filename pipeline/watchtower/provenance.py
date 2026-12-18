"""Provenance stamp: every output says where it came from (handoff D26)."""

from __future__ import annotations

import hashlib
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from watchtower import __version__

HOW = {"VERIFIED", "REVIEW", "INFERRED", "PROPOSED", "MEASURED", "DUMMY"}


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_commit() -> str:
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "uncommitted"


def stamp(record: dict, *, sources: list[dict], how: str) -> dict:
    """sources: [{"id", "file_ids", "checksums", "retrieved_at"}]. Returns a new dict."""
    if how not in HOW:
        raise ValueError(f"how must be one of {sorted(HOW)}")
    return {**record, "provenance": {
        "sources": sources,
        "how": how,
        "pipeline_version": __version__,
        "git_commit": git_commit(),
        "stamped_at": datetime.now(timezone.utc).isoformat(),
    }}
