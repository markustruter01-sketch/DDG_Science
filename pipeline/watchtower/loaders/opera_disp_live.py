"""Live watch: new radar at the slow-slide sites already opened (training half of slow-v1), as NASA lists it.

History is the frozen read of slow-sight-v1 (radar/slow, never touched here). This loader adds only passes newer than the last
one frozen for each frame, in the same blocks, and stores them in radar/live. Held-out slides are not read.
NASA lists some of these frames 1-3 days after the pass and others weeks later (probe of 22 Dec 2026).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from watchtower.loaders.opera_disp_s1 import SHORT_NAME, WORKERS
from watchtower.loaders.opera_disp_slow import OUT as SLOW
from watchtower.loaders.opera_disp_tiles import _load, merge, read_tiles, run_pool
from watchtower.radar import cmr
from watchtower.sources import require_loadable

OUT = Path("radar") / "live"
TIME_BUDGET_S = 15 * 60


def blocks(choice: dict) -> dict[int, list[tuple[str, float, float]]]:
    """frame -> one site per block (lowest name): slides that share a 7.7 km block share one read."""
    first: dict[tuple, tuple] = {}
    for name, c in sorted(choice["by_site"].items()):
        if c.get("site_cell") is not None and c.get("block_row") is not None:
            first.setdefault((int(c["frame"]), c["block_row"], c["block_col"]), (name, c["lon"], c["lat"]))
    out: dict[int, list] = {}
    for (f, _, _), pt in first.items():
        out.setdefault(f, []).append(pt)
    return out


def load(out_dir: Path, search=cmr.search, reader=read_tiles, workers: int = WORKERS, budget_s: float = TIME_BUDGET_S) -> dict:
    require_loadable("opera_disp_s1")
    t0 = time.time()
    if not (out_dir / SLOW / "listing.json").exists():
        return {"source_id": "opera_disp_live", "skipped": "no frozen slow-slide read yet"}
    want = blocks(json.loads((out_dir / SLOW / "frames.json").read_text()))
    frozen = {int(f): max(g["sec"] for g in gs) for f, gs in json.loads((out_dir / SLOW / "listing.json").read_text()).items()}
    listed: dict[int, dict] = {}
    failures = []
    for f, pts in want.items():
        _, lo, la = pts[0]
        try:
            for g in cmr.latest_versions(search(SHORT_NAME, (lo - 0.01, la - 0.01, lo + 0.01, la + 0.01))):
                if g["frame"] == f and g["sec"] > frozen[f]:
                    listed.setdefault(f, {})[(g["ref"], g["sec"])] = g
        except Exception as e:
            failures.append(f"F{f} listing: {type(e).__name__}: {e}"[:200])
    base, store, tasks = out_dir / OUT, {}, []
    for f, d in listed.items():
        store[f] = _load(base, f)
        meta = store[f][0]
        have = set(zip(meta.reference, meta.secondary, meta.sta))
        for g in d.values():
            todo = [p for p in want[f] if (g["ref"], g["sec"], p[0]) not in have]
            if todo:
                tasks.append((g, todo))
    tasks.sort(key=lambda t: (t[0]["sec"], t[0]["frame"]))
    new, bad, done, nbytes = run_pool(tasks, reader, workers, budget_s - (time.time() - t0))
    merge(base, store, new)
    failures += bad
    base.mkdir(parents=True, exist_ok=True)
    newest = {str(f): max([g["sec"] for g in listed.get(f, {}).values()] or [frozen[f]])[:8] for f in want}
    (base / "progress.json").write_text(json.dumps({"reads_left": len(tasks) - done, "frames": len(want), "blocks": sum(map(len, want.values())),
                                                    "newest_pass_by_frame": newest}, indent=1, sort_keys=True) + "\n")
    if failures and tasks and not done:
        raise RuntimeError(f"opera_disp_live: every product failed; first: {failures[0]}")
    return {"source_id": "opera_disp_live", "frames": len(want), "blocks": sum(map(len, want.values())), "product_reads_this_run": done,
            "product_reads_left": len(tasks) - done, "failed": len(failures), "megabytes_fetched": round(nbytes / 1e6, 1),
            "minutes": round((time.time() - t0) / 60, 1), "failures_sample": failures[:3]}
