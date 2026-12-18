"""USGS volcano notices: today's list of elevated US volcanoes (official status).

USGS data are US public domain. The API page says it is free but built for USGS
apps, with no guarantee of continued support. This endpoint gives current status
only, so we keep one snapshot per run: the history builds forward from today.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from watchtower.checks import require_pass, run_checks
from watchtower.fetch import get
from watchtower.sources import require_loadable

SOURCE_ID = "usgs_hans"
URL = "https://volcanoes.usgs.gov/hans-public/api/volcano/getElevatedVolcanoes"
KEEP = ["vnum", "volcano_name", "obs_abbr", "alert_level", "color_code", "notice_identifier", "sent_utc"]


def load(out_dir: Path, now: datetime | None = None) -> dict:
    require_loadable(SOURCE_ID)
    now = now or datetime.now(timezone.utc)
    rows = json.loads(get(URL))
    df = pd.DataFrame(rows)
    rep = require_pass(run_checks(df, SOURCE_ID, key=["vnum"], numeric_cols=["vnum"]))
    missing = [c for c in KEEP if c not in df.columns]
    if missing:
        raise RuntimeError(f"{SOURCE_ID}: fields missing from the API answer: {missing}")
    snap = df[KEEP].assign(fetched_at=now.isoformat()).sort_values("vnum")

    hist = out_dir / "official" / "usgs_elevated_history.csv"
    hist.parent.mkdir(parents=True, exist_ok=True)
    if hist.exists():
        old = pd.read_csv(hist, dtype=str)
        new = snap.astype(str)
        seen = set(zip(old["vnum"], old["notice_identifier"]))
        new = new[[(v, n) not in seen for v, n in zip(new["vnum"], new["notice_identifier"])]]
        pd.concat([old, new]).to_csv(hist, index=False)
        added = len(new)
    else:
        snap.to_csv(hist, index=False)
        added = len(snap)
    (out_dir / "official" / "usgs_elevated_latest.json").write_text(
        json.dumps({"fetched_at": now.isoformat(), "volcanoes": snap.drop(columns="fetched_at").to_dict("records")},
                   indent=1, sort_keys=True))
    return {"source_id": SOURCE_ID, "elevated_now": len(snap), "new_notices_recorded": added,
            "check_reviews": rep.reviews}
