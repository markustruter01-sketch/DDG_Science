"""The one common shape for every time-based signal (handoff 3.3)."""

from __future__ import annotations

from dataclasses import dataclass, field

KINDS = {"los_displacement", "vertical_displacement", "east_west_displacement", "gps_position",
         "glacier_speed", "rainfall", "heat", "so2", "reservoir_level", "earthquake_count"}


@dataclass(frozen=True)
class SignalSeries:
    site_id: str
    source_id: str
    kind: str
    units: str
    dates: tuple[str, ...]          # ISO 8601, strictly increasing
    values: tuple[float | None, ...]  # None = missing; never filled in
    sensor: str = ""
    look_direction: str | None = None  # "ascending" / "descending" for radar
    reference_point: str | None = None
    sign_convention: str | None = None
    quality: tuple[float | None, ...] | None = None
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"unknown kind {self.kind}")
        if len(self.dates) != len(self.values):
            raise ValueError("dates and values differ in length")
        if self.quality is not None and len(self.quality) != len(self.values):
            raise ValueError("quality and values differ in length")
        if any(b <= a for a, b in zip(self.dates, self.dates[1:])):
            raise ValueError("dates must be strictly increasing (no duplicates)")
        if self.kind == "los_displacement" and (self.look_direction is None or self.sign_convention is None):
            raise ValueError("line-of-sight displacement needs look_direction and sign_convention")
