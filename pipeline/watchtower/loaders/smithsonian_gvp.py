"""Smithsonian Global Volcanism Program: Holocene eruptions as event labels.

Licence: CC0 except where indicated (terms page read 18 Dec 2026). Cite GVP.
Field names read from the live WFS on 18 Dec 2026 (see registry probe_note).
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd

from watchtower.checks import require_pass, run_checks
from watchtower.fetch import get
from watchtower.labels import COLUMNS
from watchtower.sources import require_loadable

SOURCE_ID = "smithsonian_gvp"
WFS = ("https://webservices.volcano.si.edu/geoserver/GVP-VOTW/wfs?service=WFS&version=2.0.0"
       "&request=GetFeature&outputFormat=csv&typeName=GVP-VOTW:")
ERUPTIONS = WFS + "Smithsonian_VOTW_Holocene_Eruptions"
VOLCANOES = WFS + "Smithsonian_VOTW_Holocene_Volcanoes"


def _int_or_none(v):
    return None if pd.isna(v) else int(v)


def grade(row) -> tuple[str, str]:
    """(precision, grade). Month or day 0 or empty means unknown (read from the data)."""
    month = _int_or_none(row.StartDateMonth) or 0
    day = _int_or_none(row.StartDateDay) or 0
    precision = "day" if month and day else "month" if month else "year"
    uncertain = not pd.isna(row.StartDateYearUncertainty) or not pd.isna(row.StartDateYearModifier)
    if row.Activity_Type != "Confirmed Eruption" or uncertain:
        return precision, "D"
    return precision, {"day": "A", "month": "B", "year": "C"}[precision]


def to_labels(eruptions: pd.DataFrame, volcanoes: pd.DataFrame) -> pd.DataFrame:
    places = volcanoes.set_index("Volcano_Number")[["Volcano_Name", "Latitude", "Longitude"]]
    rows = []
    for r in eruptions.itertuples(index=False):
        precision, g = grade(r)
        month = _int_or_none(r.StartDateMonth) or None
        day = _int_or_none(r.StartDateDay) or None
        place = places.loc[r.Volcano_Number] if r.Volcano_Number in places.index else None
        rows.append({
            "label_id": f"gvp-{int(r.Eruption_Number)}",
            "source_id": SOURCE_ID,
            "hazard": "volcano",
            "kind": "eruption_start",
            "site_ref": f"gvp-volcano-{int(r.Volcano_Number)}",
            "site_name": r.Volcano_Name,
            "lat": None if place is None else float(place.Latitude),
            "lon": None if place is None else float(place.Longitude),
            "start_year": _int_or_none(r.StartDateYear),
            "start_month": month,
            "start_day": day if month else None,
            "precision": precision,
            "grade": g,
            "note": r.Activity_Type,
        })
    out = pd.DataFrame(rows, columns=COLUMNS)
    for c in ("start_year", "start_month", "start_day"):
        out[c] = out[c].astype("Int64")
    return out.sort_values("label_id").reset_index(drop=True)


def load(out_dir: Path) -> dict:
    require_loadable(SOURCE_ID)
    checks_dir = out_dir / "checks"
    prev_path = checks_dir / f"{SOURCE_ID}_eruptions.json"
    previous = json.loads(prev_path.read_text()) if prev_path.exists() else None

    eruptions = pd.read_csv(io.BytesIO(get(ERUPTIONS)))
    volcanoes = pd.read_csv(io.BytesIO(get(VOLCANOES)))
    rep_e = require_pass(run_checks(eruptions, SOURCE_ID, key=["Eruption_Number"],
                                    numeric_cols=["Volcano_Number", "Eruption_Number", "StartDateYear"],
                                    previous=previous))
    require_pass(run_checks(volcanoes, SOURCE_ID, key=["Volcano_Number"],
                            numeric_cols=["Volcano_Number", "Latitude", "Longitude"]))

    labels = to_labels(eruptions, volcanoes)
    missing_place = int(labels["lat"].isna().sum())
    (out_dir / "labels").mkdir(parents=True, exist_ok=True)
    checks_dir.mkdir(parents=True, exist_ok=True)
    labels.to_csv(out_dir / "labels" / f"{SOURCE_ID}_eruptions.csv", index=False)
    prev_path.write_text(json.dumps(rep_e.to_dict(), indent=1, sort_keys=True))
    return {"source_id": SOURCE_ID, "rows_in": len(eruptions), "labels_out": len(labels),
            "labels_by_grade": labels["grade"].value_counts().sort_index().to_dict(),
            "without_place": missing_place, "check_reviews": rep_e.reviews}
