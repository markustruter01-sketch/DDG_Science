"""Budget guard: a job stops before it would cross a free-tier limit.

Limits come only from the source registry. Usage is recorded per limit window
in a JSON file so separate runs within one job share the count.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from watchtower import project_flags
from watchtower.sources.registry import Limit, load

WINDOW_FORMATS = {  # strftime key that identifies the current window
    "minute": "%Y-%m-%dT%H:%M",
    "hour": "%Y-%m-%dT%H",
    "day": "%Y-%m-%d",
    "month": "%Y-%m",
}


class BudgetExceeded(RuntimeError):
    pass


def _window_key(per: str, now: datetime) -> str | None:
    if per in WINDOW_FORMATS:
        return now.strftime(WINDOW_FORMATS[per])
    if per == "10 minutes":
        return now.strftime("%Y-%m-%dT%H:") + f"{now.minute // 10}"
    return None  # per-query, per-job etc.: checked per call, not accumulated


class Budget:
    def __init__(self, state_path: Path, margin: float | None = None):
        self.path = state_path
        self.margin = float(margin if margin is not None else project_flags()["budget_margin"])
        self.state: dict = json.loads(state_path.read_text()) if state_path.exists() else {}
        sources, platforms = load()
        self.limits: dict[str, tuple[Limit, ...]] = {k: v.limits for k, v in sources.items()}
        self.limits.update({k: v["limits"] for k, v in platforms.items()})

    def spend(self, item_id: str, unit: str, amount: float, now: datetime | None = None) -> None:
        """Record use; raise BudgetExceeded *before* recording if any limit would be crossed."""
        now = now or datetime.now(timezone.utc)
        if item_id not in self.limits:
            raise BudgetExceeded(f"{item_id} is not in the registry")
        pending = []
        for lim in self.limits[item_id]:
            if lim.unit != unit:
                continue
            cap = lim.amount * self.margin
            key = _window_key(lim.per, now)
            used = self.state.get(item_id, {}).get(f"{lim.per}|{key}", 0) if key else 0
            if used + amount > cap:
                raise BudgetExceeded(
                    f"{item_id}: {used + amount:g} {unit} per {lim.per} would pass "
                    f"{cap:g} ({self.margin:.0%} of the free limit {lim.amount:g})")
            if key:
                pending.append(f"{lim.per}|{key}")
        for k in pending:
            self.state.setdefault(item_id, {})[k] = self.state.get(item_id, {}).get(k, 0) + amount
        self.path.write_text(json.dumps(self.state, indent=1, sort_keys=True))
