"""IFFI (Italian landslide inventory, ISPRA and regions): identification points as dated event labels.

Licence CC-BY-SA 4.0 (national INSPIRE record, read 18 Dec 2026). Cite: ISPRA and the regions,
Inventario dei Fenomeni Franosi in Italia (IFFI), idrogeo.isprambiente.it. Derived data must carry
the same licence, so raw records are not re-shared (summaries only) until the public-benchmark
licence check (roadmap P6).

Access read from the live ArcGIS service on 18 Dec 2026: layer 1 "IFFI_Punto_identificativo_frana",
620,796 features, at most 1,000 per request, fields include idfrana, regione, movimento (movement
type), attivita (activity state) and data (comma-separated dates; "1984--" = year only).
"""

from __future__ import annotations

import json
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from watchtower.fetch import get
from watchtower.sources import require_loadable

SOURCE_ID = "iffi"
LAYER = "https://sinacloud.isprambiente.it/arcgisina/rest/services/iffi/Progetto_IFFI_WMS_public/MapServer/1/query"
FIELDS = ["objectid", "idfrana", "regione", "movimento", "attivita", "data"]
PAGE = 1000                      # the service's maxRecordCount
PAUSE_SECONDS = 0.3              # between requests, to be polite. PROPOSED.
REFRESH = timedelta(days=7)      # full refresh at most weekly. PROPOSED.


def page_url(offset: int) -> str:
    q = {"where": "1=1", "outFields": ",".join(FIELDS), "orderByFields": "objectid", "resultOffset": offset,
         "resultRecordCount": PAGE, "returnGeometry": "true", "outSR": 4326, "f": "json"}
    return LAYER + "?" + urllib.parse.urlencode(q)


def events(data: str) -> list[tuple[str, str]]:
    """'1997-01-03,1984--,1996--' -> [('1997-01-03','day'), ('1984','year'), ('1996','year')]."""
    out = []
    for part in (data or "").split(","):
        p = part.strip()
        if not p:
            continue
        bits = [b for b in p.split("-")]
        y = bits[0] if bits and bits[0].isdigit() else None
        m = bits[1] if len(bits) > 1 and bits[1].isdigit() else None
        d = bits[2] if len(bits) > 2 and bits[2].isdigit() else None
        if y:
            out.append((p.rstrip("-"), "day" if m and d else "month" if m else "year"))
    return out


def grade_counts(df: pd.DataFrame) -> dict:
    """One label per dated event; a landslide with no date is one undated (D) label."""
    g = {"A": 0, "B": 0, "C": 0, "D": 0}
    for data in df["data"]:
        ev = events(data)
        if not ev:
            g["D"] += 1
        for _, precision in ev:
            g[{"day": "A", "month": "B", "year": "C"}[precision]] += 1
    return g


def load(out_dir: Path, fetch=get, now: datetime | None = None, pause: float = PAUSE_SECONDS) -> dict:
    require_loadable(SOURCE_ID)
    now = now or datetime.now(timezone.utc)
    out = out_dir / "summaries" / f"{SOURCE_ID}_points.json"
    if out.exists():
        prev = json.loads(out.read_text())
        if now - datetime.fromisoformat(prev["fetched_at"]) < REFRESH:
            return {"source_id": SOURCE_ID, "skipped": "refreshed less than 7 days ago", "landslides": prev["landslides"]}

    rows, offset = [], 0
    while True:
        page = json.loads(fetch(page_url(offset)))
        if "error" in page:
            raise RuntimeError(f"{SOURCE_ID}: service error at offset {offset}: {page['error']}")
        feats = page.get("features", [])
        rows += [{**f["attributes"], "lon": f.get("geometry", {}).get("x"), "lat": f.get("geometry", {}).get("y")}
                 for f in feats]
        if len(feats) < PAGE and not page.get("exceededTransferLimit"):
            break
        offset += len(feats)
        if pause:
            time.sleep(pause)
    df = pd.DataFrame(rows)
    if df.empty or df["objectid"].duplicated().any():
        raise RuntimeError(f"{SOURCE_ID}: {'no rows' if df.empty else 'duplicate objectid across pages'}")
    outside = int((~df["lat"].between(35, 48) | ~df["lon"].between(6, 19)).sum())
    g = grade_counts(df)
    slow_active = int((df["movimento"].str.contains("lento", case=False, na=False) &
                       df["attivita"].str.startswith("Attivo", na=False)).sum())
    summary = {
        "fetched_at": now.isoformat(), "landslides": len(df), "labels": sum(g.values()), "labels_by_grade": g,
        "outside_italy_box": outside, "slow_and_active": slow_active,
        "by_movement": df["movimento"].fillna("").str.strip().replace("", "n.d.").value_counts().head(20).to_dict(),
        "by_activity": df["attivita"].fillna("").str.strip().replace("", "n.d.").value_counts().head(12).to_dict(),
        "by_region": df["regione"].value_counts().to_dict(),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=1, sort_keys=True, ensure_ascii=False))
    return {"source_id": SOURCE_ID, "landslides": len(df), "labels": summary["labels"], "labels_by_grade": g,
            "slow_and_active": slow_active, "outside_italy_box": outside}
