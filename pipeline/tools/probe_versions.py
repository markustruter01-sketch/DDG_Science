"""Metadata only: for the pilot frames, every product VERSION NASA lists, to see when each pass first became available.
Prints counts and delays; changes nothing."""

import sys
from collections import defaultdict
from datetime import datetime, timezone

sys.path.insert(0, "pipeline")
from watchtower.loaders import opera_disp_s1 as L  # noqa: E402
from watchtower.radar import cmr  # noqa: E402

lon, lat = -120.0, 35.9
gs = cmr.search(L.SHORT_NAME, (lon - 0.01, lat - 0.01, lon + 0.01, lat + 0.01))
print("granules listed (all versions):", len(gs))
print("example:", {k: gs[0][k] for k in ("name", "version", "gen", "sec", "inserted")})
by = defaultdict(list)
for g in gs:
    by[(g["frame"], g["sec"])].append(g)
vers = defaultdict(int)
for v in by.values():
    vers[len({x["version"] for x in v})] += 1
print("passes by number of versions listed:", dict(vers))
P = lambda s: datetime.strptime(s, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
rows = []
for (f, sec), v in by.items():
    first_gen = min(P(x["gen"]) for x in v)
    ins = [datetime.fromisoformat(x["inserted"].replace("Z", "+00:00")) for x in v if x.get("inserted")]
    rows.append((P(sec), f, (first_gen - P(sec)).total_seconds() / 86400, ((min(ins) - P(sec)).total_seconds() / 86400) if ins else None,
                 sorted({x["version"] for x in v})))
rows.sort()
newest = rows[-1][0]
for months in (3, 6, 12):
    r = [x for x in rows if (newest - x[0]).days <= months * 30]
    d = sorted(x[2] for x in r)
    i = sorted(x[3] for x in r if x[3] is not None)
    q = lambda a, p: a[min(len(a) - 1, int(p * len(a)))] if a else None
    print(f"last {months} months: passes {len(r)}; first generation delay days median {q(d,.5):.1f} p90 {q(d,.9):.1f}; "
          f"first CMR insert delay median {q(i,.5)} p90 {q(i,.9)}")
for x in rows[-12:]:
    print("pass", x[0].date(), "F", x[1], "first-gen delay", round(x[2], 1), "insert delay", None if x[3] is None else round(x[3], 1), "versions", x[4])
