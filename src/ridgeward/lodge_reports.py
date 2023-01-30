"""Lodge reports: summary, occupancy, revenue, housekeeping.

Every figure is an exact integer -- cents, nights, guests,
minutes, tenths of a percent -- from batch aggregate queries.
Problem reports answer negative: a summary with overdue
housekeeping, rooms out of service, or no-shows that day; an
occupancy window with a sold-out room type; a revenue window
that refunded anything; and a housekeeping window with
overdue or inspection-waiting tasks all exit 1.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import timeutil, validation
from ridgeward.lodge_common import (
    as_of_date,
    day_summary,
    num,
    ratio_round,
    status_counts,
    window_bounds,
)
from ridgeward.vocab_lodge import (
    HOUSEKEEPING_KINDS,
    HOUSEKEEPING_STATUSES,
    RESERVATION_STATUSES,
    REVENUE_GROUPINGS,
    ROOM_STATUSES,
)

_SUMMARY_SQL = (
    "WITH d AS (SELECT ? AS day) SELECT "
    "(SELECT COUNT(*) FROM lodge_properties WHERE status = 'open') AS properties_open, "
    "(SELECT COUNT(*) FROM lodge_rooms WHERE status != 'retired') AS rooms_total, "
    "(SELECT COUNT(*) FROM lodge_rooms WHERE status = 'ready') AS rooms_ready, "
    "(SELECT COUNT(*) FROM lodge_rooms WHERE status = 'dirty') AS rooms_dirty, "
    "(SELECT COUNT(*) FROM lodge_rooms WHERE status = 'occupied') AS rooms_occupied, "
    "(SELECT COUNT(*) FROM lodge_rooms WHERE status IN ('maintenance', 'out_of_service')) "
    "AS rooms_out_of_service, "
    "(SELECT COUNT(*) FROM lodge_reservations v, d WHERE v.check_in_on = d.day "
    "AND v.status = 'confirmed') AS arrivals_on_day, "
    "(SELECT COUNT(*) FROM lodge_reservations v, d WHERE v.check_out_on = d.day "
    "AND v.status = 'checked_in') AS departures_on_day, "
    "(SELECT COUNT(*) FROM lodge_reservations v, d WHERE v.status = 'checked_in' "
    "AND v.check_in_on <= d.day AND v.check_out_on > d.day) AS in_house, "
    "(SELECT COALESCE(SUM(v.party_size), 0) FROM lodge_reservations v, d "
    "WHERE v.status = 'checked_in' AND v.check_in_on <= d.day "
    "AND v.check_out_on > d.day) AS guests_in_house, "
    "(SELECT COUNT(*) FROM lodge_reservations v, d WHERE v.check_in_on = d.day "
    "AND v.status = 'no_show') AS no_shows_on_day, "
    "(SELECT COALESCE(SUM(v.room_total_cents), 0) FROM lodge_reservations v, d "
    "WHERE v.check_in_on = d.day AND v.status NOT IN ('cancelled', 'no_show')) "
    "AS room_cents_on_day, "
    "(SELECT COALESCE(SUM(v.deposit_paid_cents), 0) FROM lodge_reservations v "
    "WHERE v.status IN ('held', 'confirmed')) AS deposits_held_cents, "
    "(SELECT COUNT(*) FROM lodge_housekeeping_tasks h "
    "WHERE h.status IN ('pending', 'in_progress')) AS tasks_open, "
    "(SELECT COUNT(*) FROM lodge_housekeeping_tasks h WHERE h.status = 'cleaned') "
    "AS tasks_awaiting_inspection, "
    "(SELECT COUNT(*) FROM lodge_housekeeping_tasks h, d WHERE h.due_on < d.day "
    "AND h.status IN ('pending', 'in_progress', 'cleaned')) AS tasks_overdue"
)
_SUMMARY_FIELDS = (
    "properties_open rooms_total rooms_ready rooms_dirty rooms_occupied "
    "rooms_out_of_service arrivals_on_day departures_on_day in_house "
    "guests_in_house no_shows_on_day room_cents_on_day deposits_held_cents "
    "tasks_open tasks_awaiting_inspection tasks_overdue"
)


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    report, day_text = day_summary(conn, as_of, _SUMMARY_SQL, _SUMMARY_FIELDS)
    report["rooms_by_status"] = status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM lodge_rooms WHERE ? IS NOT NULL GROUP BY status",
        day_text, ROOM_STATUSES,
    )
    report["reservations_by_status"] = status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM lodge_reservations "
        "WHERE ? IS NOT NULL GROUP BY status",
        day_text, RESERVATION_STATUSES,
    )
    total = num(report, "rooms_total")
    report["ready_pct_x10"] = ratio_round(num(report, "rooms_ready") * 1_000, total) if total else 0
    report["attention"] = (
        num(report, "tasks_overdue") + num(report, "rooms_out_of_service")
        + num(report, "no_shows_on_day")
    )
    return report


def _window(from_on: str | None, to_on: str | None) -> tuple[str, str, int]:
    """A report window with both ends stated, defaulting to today."""
    start, end = window_bounds(from_on, to_on)
    first = timeutil.parse_stored_date(start) if start else as_of_date(None)
    last = timeutil.parse_stored_date(end) if end else first
    if start and not end:
        last = first
    if end and not start:
        first = last
    return timeutil.format_date(first), timeutil.format_date(last), (last - first).days + 1
