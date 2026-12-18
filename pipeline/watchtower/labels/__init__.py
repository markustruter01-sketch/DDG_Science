"""Event labels: real-world events with place, date, and a grade (handoff 3.4).

Every label table has these columns, in this order. Unknown values stay empty.
"""

COLUMNS = [
    "label_id", "source_id", "hazard", "kind", "site_ref", "site_name",
    "lat", "lon", "start_year", "start_month", "start_day", "precision", "grade", "note",
]

# Grades. PROPOSED rule set (18 Dec 2026), applied per source in its loader:
#   A  place known, date known to the day, event confirmed  -> counts toward headline results
#   B  date known to the month
#   C  date known to the year only
#   D  event not confirmed, or date uncertain
GRADES = ("A", "B", "C", "D")
