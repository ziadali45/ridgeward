"""Commerce forward reports: pipeline, lead time, and summary.

Where exposure states obligations on an anchor date, these
leaves state shape over time: booked revenue by service
month, how far ahead guests book, and one summary that rolls
the commerce attention counts into a single answer.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import validation

# Booked pipeline sources: area, service month, bookings,
# total, and paid where a ledger exists. Live statuses only;
# a cancelled booking is not pipeline however far out it sits.
_PIPELINE_SOURCES: tuple[tuple[str, str], ...] = (
    (
        "lodge",
        "SELECT substr(check_in_on, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(room_total_cents) AS total_cents, SUM(deposit_paid_cents) AS paid_cents "
        "FROM lodge_reservations WHERE status IN ('held', 'confirmed', 'checked_in') "
        "AND check_in_on >= ? GROUP BY month",
    ),
    (
        "banquet",
        "SELECT substr(b.starts_at, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(b.total_cents) AS total_cents, "
        "SUM((SELECT COALESCE(SUM(pay.amount_cents), 0) FROM banquet_payments pay "
        "WHERE pay.booking_id = b.id)) AS paid_cents FROM banquet_bookings b "
        "WHERE b.status IN ('enquiry', 'confirmed') AND date(b.starts_at) >= ? "
        "GROUP BY month",
    ),
    (
        "spa",
        "SELECT substr(starts_at, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(total_cents) AS total_cents, 0 AS paid_cents FROM spa_bookings "
        "WHERE status IN ('booked', 'confirmed') AND date(starts_at) >= ? GROUP BY month",
    ),
    (
        "school",
        "SELECT substr(starts_at, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(total_cents) AS total_cents, 0 AS paid_cents FROM lesson_bookings "
        "WHERE status IN ('booked', 'confirmed') AND date(starts_at) >= ? GROUP BY month",
    ),
    (
        "tours",
        "SELECT substr(t.starts_at, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(b.total_cents) AS total_cents, 0 AS paid_cents FROM tour_bookings b "
        "JOIN tour_departures t ON t.id = b.departure_id "
        "WHERE b.status = 'booked' AND date(t.starts_at) >= ? GROUP BY month",
    ),
    (
        "kids",
        "SELECT substr(session_date, 1, 7) AS month, COUNT(*) AS bookings, "
        "SUM(total_cents) AS total_cents, 0 AS paid_cents FROM kids_enrolments "
        "WHERE status = 'enrolled' AND session_date >= ? GROUP BY month",
    ),
)


def pipeline(
    conn: sqlite3.Connection,
    *,
    as_of: str | None = None,
    months: int = 6,
) -> dict[str, object]:
    """Booked future revenue by service month and area.

    The horizon runs a stated number of calendar months from
    the anchor month; months with nothing booked still state
    zero so a gap in the pipeline is visible. Paid figures
    exist only where a ledger does (lodge, banquet); other
    areas state totals with paid zero, labelled by the same
    convention deposit exposure uses.
    """

    anchor = cc.as_of_day(as_of)
    horizon = validation.require_int(months, "months", minimum=1, maximum=24)
    month_keys: list[str] = []
    year, month = anchor.year, anchor.month
    for _ in range(horizon):
        month_keys.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            year, month = year + 1, 1
    wanted = set(month_keys)
    rows: list[dict[str, object]] = []
    for area, sql in _PIPELINE_SOURCES:
        for found in cc.query(conn, sql, (cc.day_text(anchor),)):
            if str(found["month"]) not in wanted:
                continue
            total = int(found["total_cents"])
            paid = int(found["paid_cents"])
            rows.append(
                {
                    "month": str(found["month"]),
                    "area": area,
                    "bookings": int(found["bookings"]),
                    "total_cents": total,
                    "paid_cents": paid,
                    "balance_cents": total - paid,
                    "coverage_bps": cc.bps(paid, total),
                }
            )
    rows.sort(key=lambda row: (str(row["month"]), str(row["area"])))
    month_totals = []
    for key in month_keys:
        month_rows = [row for row in rows if row["month"] == key]
        month_totals.append(
            {
                "month": key,
                "bookings": sum(cc.num(row, "bookings") for row in month_rows),
                "total_cents": sum(cc.num(row, "total_cents") for row in month_rows),
                "paid_cents": sum(cc.num(row, "paid_cents") for row in month_rows),
                "balance_cents": sum(cc.num(row, "balance_cents") for row in month_rows),
            }
        )
    return {
        "as_of": cc.day_text(anchor),
        "months": horizon,
        "rows": rows,
        "month_totals": month_totals,
        "totals": {
            "bookings": sum(cc.num(row, "bookings") for row in rows),
            "total_cents": sum(cc.num(row, "total_cents") for row in rows),
            "paid_cents": sum(cc.num(row, "paid_cents") for row in rows),
            "balance_cents": sum(cc.num(row, "balance_cents") for row in rows),
        },
        "attention": sum(
            1 for entry in month_totals if cc.num(entry, "total_cents") == 0
        ),
    }
