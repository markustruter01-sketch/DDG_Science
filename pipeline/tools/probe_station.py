"""Audit probe: print a GPS station's position by quarter and around a date. Prints derived medians only. Changes nothing."""
import sys

import pandas as pd

sys.path.insert(0, "pipeline")
from watchtower.fetch import get  # noqa: E402
from watchtower.loaders.ngl_gps import SERIES, parse_tenv3  # noqa: E402

for sta in ("SAWC", "HOTK"):
    g = parse_tenv3(get(SERIES.format(sta=sta)), sta)
    g = g[g.date >= "2021-01-01"]
    for c, c0 in (("east", "e0"), ("north", "n0"), ("up", "u0")):
        g[c + "_mm"] = (g[c0] + g[c] - (g[c0].iloc[0] + g[c].iloc[0])) * 1000
    q = g.groupby(g.date.dt.to_period("Q"))[["east_mm", "north_mm", "up_mm"]].median().round(0)
    q["days"] = g.groupby(g.date.dt.to_period("Q")).size()
    print(sta, "quarterly medians, mm since 2021-01")
    print(q.to_string())
    w = g[(g.date >= "2023-09-25") & (g.date <= "2023-11-05")]
    print(sta, "daily around the listed 2023 receiver change")
    print(w[["date", "east_mm", "north_mm", "up_mm"]].round(0).to_string(index=False))
