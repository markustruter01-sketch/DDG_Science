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

import pandas as pd

from watchtower import __version__
from watchtower.provenance import git_commit

SCHEMA = 1


# Daily loaders. Slow, weekly sources run in their own workflow (see .github/workflows/weekly.yml).
LOADERS = ("smithsonian_gvp", "usgs_hans", "usgs_landslide_inventory", "usgs_earthquakes", "uglc", "ngl_gps")
WEEKLY = ("iffi", "usgs_slow_landslides", "gridmet_rain")
# Radar reads remote NASA files with a token; its own workflow (see .github/workflows/radar.yml).
RADAR = ("opera_disp_s1", "opera_disp_sites", "opera_disp_static", "opera_disp_control", "opera_disp_slow", "opera_disp_live")


def counters(data_dir: Path) -> dict:
    """Real counts read from the published data. Zero means measured as zero."""
    labels = labels_a = 0
    for f in sorted((data_dir / "labels").glob("*.csv*")):
        g = pd.read_csv(f, usecols=["grade"])["grade"]
        labels += len(g)
        labels_a += int((g == "A").sum())
    # Sources whose raw records may not be re-shared publish label counts in a summary instead.
    for name in ("iffi_points.json",):
        f = data_dir / "summaries" / name
        if f.exists():
            d = json.loads(f.read_text())
            labels += d["labels"]
            labels_a += d["labels_by_grade"]["A"]
    gps_series = radar_series = 0
    gps = data_dir / "summaries" / "ngl_gps_series_checks.csv"
    if gps.exists():
        gps_series = 3 * int(pd.read_csv(gps)["passed"].astype(bool).sum())  # east, north, up per station
    for f in sorted((data_dir / "radar" / "opera_disp_s1").glob("F*.csv.gz")):
        radar_series += pd.read_csv(f, usecols=["sta"])["sta"].nunique()  # one line-of-sight series per station per frame
    suites = {"event": 0, "quiet": 0, "synthetic": 0}
    ex = data_dir / "results" / "phase3" / "exploration.json"
    if ex.exists():
        for r in json.loads(ex.read_text())["suites"]["by"]:
            suites[r["kind"]] += r["series"]
    led = data_dir / "ledger" / "forward.jsonl"
    entries, started = 0, None
    if led.exists():
        lines = [ln for ln in led.read_text().splitlines() if ln.strip()]
        entries = len(lines)
        started = json.loads(lines[0])["written_at"] if lines else None
    return {"series": gps_series + radar_series, "seriesGps": gps_series, "seriesRadar": radar_series, "labels": labels,
            "labelsGradeA": labels_a, "suitesEvent": suites["event"], "suitesQuiet": suites["quiet"],
            "suitesSynthetic": suites["synthetic"], "ledgerEntries": entries, "ledgerStartedAt": started}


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
