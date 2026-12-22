"""Lock slow-speedup-v1 after the review of 23 Dec 2026. Refuses if any site lacks a cover measurement or any movement
value was already read. Usage: python pipeline/tools/lock_slow_speedup.py <data_dir> [--dry]"""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, "pipeline")
import pandas as pd  # noqa: E402

from watchtower.experiments.registry import register  # noqa: E402
from watchtower.suites import slow  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
data = Path(sys.argv[1])
d = data / "radar/slow_heldout"
by = json.loads((d / "frames.json").read_text())["by_site"]
miss = [k for k, v in by.items() if v.get("coverage") is None]
if miss or list(d.glob("F*.csv.gz")):
    sys.exit(f"REFUSED: {len(miss)} sites without cover, frames {sorted({by[k]['frame'] for k in miss})}; movement files {len(list(d.glob('F*.csv.gz')))}")
held = set(slow.sites(data, "heldout").name)
if not set(by) <= held:
    sys.exit("REFUSED: a site outside the held-out half is in frames.json")
draft = ROOT / "experiments/drafts/slow-speedup-v1.json"
spec = json.loads(draft.read_text())
th = spec["thresholds"]
seen = pd.read_csv(data / "context/usgs_slow_landslides.csv").set_index("name").seen_by
n = Counter("excluded (review O1)" if k in th["excluded_sites"] else "poor geometry" if abs(v["downslope_los"]) < th["min_geometry_share"]
            else "cover under half" if v["coverage"] < th["min_coverage"] else "ALOS only" if seen[k] not in th["judged_seen_by"]
            else "judged" for k, v in by.items())
listing = json.loads((d / "listing.json").read_text())
for k in ("frames", "listing"):
    th[f"{k}_sha256"] = hashlib.sha256((d / f"{k}.json").read_bytes()).hexdigest()
counts = (f"Counts at lock: {len(held)} held-out sites, {len(by)} with a frame, {len(listing)} frames, "
          f"{sum(map(len, listing.values())):,} product reads frozen; " + ", ".join(f"{k}: {v}" for k, v in sorted(n.items())) + ".")
spec["suite_set"] = spec["suite_set"].replace("Counts filled at lock.", counts)
print(counts)
if "--dry" not in sys.argv:
    draft.write_text(json.dumps(spec, indent=1, sort_keys=True) + "\n")
    reg = register(ROOT / "experiments/registered", spec)
    print("LOCKED", reg["locked_at"], reg["spec_hash"][:12])
