"""Lock slow-sight-v1 after Fable's review (21 Dec 2026). Reads radar/slow/frames.json and listing.json from a data
checkout, refuses if any site lacks a cover measurement, fills the draft's counts and fingerprints, then registers.
Usage: python pipeline/tools/lock_slow_sight.py <data_dir> [--dry]"""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "pipeline")
import pandas as pd  # noqa: E402

from watchtower.experiments.registry import register  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
data = Path(sys.argv[1])
fj, lj = data / "radar/slow/frames.json", data / "radar/slow/listing.json"
fr = json.loads(fj.read_text())
miss = [k for k, v in fr["by_site"].items() if v.get("coverage") is None]
if miss:
    sys.exit(f"REFUSED: {len(miss)} sites have no cover measurement (frames {sorted({fr['by_site'][k]['frame'] for k in miss})})")
inv = pd.read_csv(data / "context/usgs_slow_landslides.csv").set_index("name")
draft = ROOT / "experiments/drafts/slow-sight-v1.json"
spec = json.loads(draft.read_text())
th = spec["thresholds"]
n = Counter()
for k, v in fr["by_site"].items():
    g = abs(v["downslope_los"]) >= th["min_geometry_share"]
    c = v["coverage"] >= th["min_coverage"]
    s = inv.loc[k, "seen_by"] in th["judged_seen_by"]
    n["judged" if g and c and s else ("poor geometry" if not g else "cover under half" if not c else "ALOS only")] += 1
listing = json.loads(lj.read_text())
reads = sum(len(x) for x in listing.values())
th["frame_choice_sha256"] = hashlib.sha256(fj.read_bytes()).hexdigest()
th["listing_sha256"] = hashlib.sha256(lj.read_bytes()).hexdigest()
counts = (f"After Fable's review (21 Dec 2026, businesses/ddg-science/review-slow-sight-v1-2026-12-21.md): 302 training sites "
          f"in {len(listing)} frames, {reads:,} product reads frozen in radar/slow/listing.json (sha256 {th['listing_sha256']}). "
          f"Frame choice and each cell's slide cover in radar/slow/frames.json (sha256 {th['frame_choice_sha256']}). "
          f"Judged: {n['judged']} sites (geometry share at least 0.2, site cell at least half slide, seen moving by ALOS-2 or both). "
          f"Reported, not judged: {n['cover under half']} with cover under half, {n['ALOS only']} seen by ALOS only (2007-2011), "
          f"{n['poor geometry']} with poor geometry.")
spec["suite_set"] = spec["suite_set"].split(" After Fable's review")[0] + " " + counts
spec["primary_measure"] = spec["primary_measure"].replace(
    "the series of the cell holding the outline's centroid", "the series of the registered site cell (the cell of the centroid's "
    "block that the outline fills most, from frames.json)").replace(
    "SEEN MOVING: v has the expected sign, |v| >= 5 mm/yr and |v| >= 3 SE.",
    "SEEN MOVING: v has the expected sign, |v| >= 5 mm/yr, and the yearly speed has the expected sign in at least 80% of the "
    "years that have one (review R3; the draft's 3 SE rule is reported beside it, not judged).")
spec["pass_bar"] = (
    "Counted per site (the landform is the unit). Judged sites only (geometry share at least 0.2, site cell at least half "
    "slide, seen moving by ALOS-2 or both). PASS if all three hold: (1) S >= 0.50; (2) S - C >= 0.25; (3) with one site per "
    "7.7 km block (the lowest name) among judged usable sites with at least 10 usable control cells, S >= 0.50, S - C >= 0.25, "
    "and an exact one-sided binomial test of seen sites against rate C gives p < 0.01 (review R4). INSUFFICIENT if fewer than "
    "30 judged sites are usable, or fewer than 20 of them have at least 10 usable control cells. Otherwise FAIL. All numbers "
    "are Claude's choices (PROPOSED), reviewed by Fable on 21 Dec 2026. The control cells are this check's noise budget.")
s2 = (" Disclosed (review S2): training site wc457 (26,100 m2) is about 7 km from the Palos Verdes points and may lie in a "
      "block read for that check; its value was never looked at on its own, and it is not judged (cover under half).")
if "wc457" not in spec["held_out_split"]:
    spec["held_out_split"] += s2
spec["description"] += (" Reported, not judged (review S3): the seen share with the sign ignored, because the expected sign "
                        "comes from one 30 m terrain pixel at the centroid.") if "S3" not in spec["description"] else ""
draft.write_text(json.dumps(spec, indent=1, sort_keys=True) + "\n")
print(counts)
if "--dry" not in sys.argv:
    reg = register(ROOT / "experiments/registered", spec)
    print("LOCKED", reg["locked_at"], reg["spec_hash"][:12])
