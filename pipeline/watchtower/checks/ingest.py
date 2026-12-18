"""Ingest checks. Run before every load; a failing check stops the load.

Nothing is cleaned here. The report states what was found; the loader stops on failure.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import pandas as pd

# A row-count change larger than this vs the previous load needs a human look.
# PROPOSED value, not read from any source.
ROW_SWING_REVIEW = 0.5


@dataclass
class CheckReport:
    source_id: str
    rows: int
    columns: list[str]
    null_rates: dict[str, float]
    duplicate_keys: int
    duplicate_rows: int
    date_min: str | None
    date_max: str | None
    type_problems: dict[str, int]
    encoding_problems: int
    failures: list[str] = field(default_factory=list)
    reviews: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.failures

    def to_dict(self) -> dict:
        return {**asdict(self), "passed": self.passed}


class IngestCheckFailed(RuntimeError):
    def __init__(self, report: CheckReport):
        super().__init__(f"{report.source_id}: " + "; ".join(report.failures))
        self.report = report


def run_checks(df: pd.DataFrame, source_id: str, *, key: list[str] | None = None,
               date_col: str | None = None, numeric_cols: list[str] | None = None,
               expected_range: tuple[str, str] | None = None,
               previous: dict | None = None) -> CheckReport:
    """Return a report. `previous` is the last passing report's dict for this source."""
    cols = list(df.columns)
    nulls = {c: float(df[c].isna().mean()) if len(df) else 0.0 for c in cols}
    dup_keys = int(df.duplicated(subset=key).sum()) if key else 0
    dup_rows = int(df.duplicated().sum())

    dmin = dmax = None
    failures, reviews = [], []
    if date_col:
        dates = pd.to_datetime(df[date_col], errors="coerce", utc=True)
        bad_dates = int(dates.isna().sum() - df[date_col].isna().sum())
        if bad_dates:
            failures.append(f"{bad_dates} unparseable dates in {date_col}")
        if dates.notna().any():
            dmin, dmax = dates.min().isoformat(), dates.max().isoformat()
        if expected_range and dmin and (dmin < expected_range[0] or dmax > expected_range[1]):
            failures.append(f"dates {dmin}..{dmax} outside expected {expected_range}")

    type_problems = {}
    for c in numeric_cols or []:
        coerced = pd.to_numeric(df[c], errors="coerce")
        n = int(coerced.isna().sum() - df[c].isna().sum())
        if n:
            type_problems[c] = n
            failures.append(f"{n} non-numeric values in {c}")

    enc = 0
    for c in cols:
        if not (pd.api.types.is_object_dtype(df[c]) or pd.api.types.is_string_dtype(df[c])):
            continue
        s = df[c].dropna().astype(str)
        enc += int(s.str.contains("\ufffd|Ã.|â€", regex=True).sum())
    if enc:
        failures.append(f"{enc} values with encoding damage")

    if not len(df):
        failures.append("no rows")
    if dup_keys:
        failures.append(f"{dup_keys} duplicate keys on {key}")
    if dup_rows:
        reviews.append(f"{dup_rows} fully repeated rows")

    if previous:
        if previous["columns"] != cols:
            failures.append(f"columns changed: was {previous['columns']}, now {cols}")
        for c in cols:
            if nulls[c] == 1.0 and previous.get("null_rates", {}).get(c, 1.0) < 1.0:
                failures.append(f"column {c} is now completely empty")
        prev_rows = previous.get("rows") or 0
        if prev_rows and abs(len(df) - prev_rows) / prev_rows > ROW_SWING_REVIEW:
            reviews.append(f"row count {len(df)} vs {prev_rows} last load")
        if dmin and previous.get("date_max") and dmin <= previous["date_max"]:
            reviews.append(f"dates overlap the previous load (previous max {previous['date_max']})")

    return CheckReport(source_id, len(df), cols, nulls, dup_keys, dup_rows, dmin, dmax,
                       type_problems, enc, failures, reviews)


def require_pass(report: CheckReport) -> CheckReport:
    if not report.passed:
        raise IngestCheckFailed(report)
    return report
