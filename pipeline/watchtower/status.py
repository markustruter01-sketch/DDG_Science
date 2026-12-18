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


def build(now: datetime | None = None) -> dict:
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
        # Null until a loader produces real counts. Never filled with a guess.
        "counters": None,
    }


def write(path: Path, now: datetime | None = None) -> dict:
    status = build(now)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(status, indent=1, sort_keys=True) + "\n")
    return status
