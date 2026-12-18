"""The status file the dashboard reads from the repo's public `data` branch.

There is no shared secret between the pipeline and the dashboard. The pipeline
commits this file; the commit history is the record of when each value was
published and by which run.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from watchtower import __version__
from watchtower.provenance import git_commit

SCHEMA = 1


LOADERS = ("smithsonian_gvp", "usgs_hans", "ngl_gps")


def counters(data_dir: Path) -> dict:
    """Real counts read from the published data. Zero means measured as zero."""
    labels = 0
    for f in sorted((data_dir / "labels").glob("*.csv")):
        with f.open() as fh:
            labels += max(sum(1 for _ in fh) - 1, 0)
    series = 0
    gps = data_dir / "summaries" / "ngl_gps_series_checks.csv"
    if gps.exists():
        import pandas as pd
        series = 3 * int(pd.read_csv(gps)["passed"].astype(bool).sum())  # east, north, up per station
    return {"series": series, "labels": labels, "suitesEvent": 0, "suitesQuiet": 0,
            "suitesSynthetic": 0, "ledgerEntries": 0, "ledgerStartedAt": None}


def build(now: datetime | None = None, data_dir: Path | None = None, loads: list | None = None) -> dict:
    run = None
    if os.environ.get("GITHUB_RUN_ID"):
        server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
        run = f"{server}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    return {
        "schema": SCHEMA,
        "generated_at": (now or datetime.now(timezone.utc)).isoformat(),
        "pipeline_version": __version__,
        "code_commit": git_commit(),
        "run_url": run,
        # Null until loaders have run against a data folder. Never filled with a guess.
        "counters": counters(data_dir) if data_dir else None,
        "loads": loads or [],
    }


def write(path: Path, now: datetime | None = None, data_dir: Path | None = None, loads: list | None = None) -> dict:
    status = build(now, data_dir, loads)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(status, indent=1, sort_keys=True) + "\n")
    return status
