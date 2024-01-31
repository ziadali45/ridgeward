"""Commerce cohort reports: cancellation.

Payment mix and the daily series live in ``commerce_cohorts_money``.

Cancellation states money by the service cohort that created
the obligation, rather than by the area window alone.
Definitions still come from the owning areas; nothing here
re-prices a booking.
"""

from __future__ import annotations

import sqlite3

from ridgeward import commerce_common as cc
from ridgeward import validation

# Cancellation cohorts per area: service-date window, then
# bookings, cancellations, no-shows, fees kept, refunds paid.
# Ticketing and parking lose a sale by refund, retail by void,
# events by withdrawal; each is named for what it is in the
# basis rather than relabelled a cancellation it never was.
_CANCEL_SOURCES: tuple[tuple[str, str, str], ...] = (
    (
        "ticketing",
        "sold_on_refunded",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(refunded_on IS NOT NULL), 0) AS cancelled, "
        "0 AS no_shows, 0 AS fee_cents, COALESCE(SUM(refund_cents), 0) AS refund_cents "
        "FROM ticket_sales WHERE (? IS NULL OR sold_on >= ?) AND (? IS NULL OR sold_on <= ?)",
    ),
    (
        "retail",
        "opened_at_voided",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'voided'), 0) AS cancelled, "
        "0 AS no_shows, 0 AS fee_cents, 0 AS refund_cents FROM retail_sales "
        "WHERE (? IS NULL OR date(opened_at) >= ?) AND (? IS NULL OR date(opened_at) <= ?)",
    ),
    (
        "dining",
        "starts_at",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(status = 'no_show'), 0) AS no_shows, 0 AS fee_cents, "
        "0 AS refund_cents FROM dining_reservations "
        "WHERE (? IS NULL OR date(starts_at) >= ?) AND (? IS NULL OR date(starts_at) <= ?)",
    ),
    (
        "lodge",
        "check_in_on",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(status = 'no_show'), 0) AS no_shows, "
        "COALESCE(SUM(cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refund_cents FROM lodge_reservations "
        "WHERE (? IS NULL OR check_in_on >= ?) AND (? IS NULL OR check_in_on <= ?)",
    ),
    (
        "banquet",
        "starts_at",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "0 AS no_shows, COALESCE(SUM(cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refund_cents FROM banquet_bookings "
        "WHERE (? IS NULL OR date(starts_at) >= ?) AND (? IS NULL OR date(starts_at) <= ?)",
    ),
    (
        "spa",
        "starts_at",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(status = 'no_show'), 0) AS no_shows, "
        "COALESCE(SUM(cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refund_cents FROM spa_bookings "
        "WHERE (? IS NULL OR date(starts_at) >= ?) AND (? IS NULL OR date(starts_at) <= ?)",
    ),
    (
        "school",
        "starts_at",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(status = 'no_show'), 0) AS no_shows, "
        "COALESCE(SUM(cancel_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refund_cents FROM lesson_bookings "
        "WHERE (? IS NULL OR date(starts_at) >= ?) AND (? IS NULL OR date(starts_at) <= ?)",
    ),
    ("rentals", "none", ""),
    (
        "tours",
        "departure_day",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(b.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(b.status = 'no_show'), 0) AS no_shows, "
        "COALESCE(SUM(b.cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(b.refund_cents), 0) AS refund_cents FROM tour_bookings b "
        "JOIN tour_departures t ON t.id = b.departure_id "
        "WHERE (? IS NULL OR date(t.starts_at) >= ?) AND (? IS NULL OR date(t.starts_at) <= ?)",
    ),
    (
        "parking",
        "sold_on_refunded",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'refunded'), 0) AS cancelled, "
        "0 AS no_shows, 0 AS fee_cents, COALESCE(SUM(refund_cents), 0) AS refund_cents "
        "FROM parking_permits WHERE (? IS NULL OR sold_on >= ?) AND (? IS NULL OR sold_on <= ?)",
    ),
    (
        "events",
        "entered_on_withdrawn",
        "SELECT COUNT(*) AS bookings, "
        "COALESCE(SUM(status IN ('withdrawn', 'refunded')), 0) AS cancelled, "
        "0 AS no_shows, 0 AS fee_cents, "
        "COALESCE(SUM(fee_refunded_cents), 0) AS refund_cents FROM event_entries "
        "WHERE (? IS NULL OR entered_on >= ?) AND (? IS NULL OR entered_on <= ?)",
    ),
    (
        "kids",
        "session_date",
        "SELECT COUNT(*) AS bookings, COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "0 AS no_shows, COALESCE(SUM(cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refund_cents FROM kids_enrolments "
        "WHERE (? IS NULL OR session_date >= ?) AND (? IS NULL OR session_date <= ?)",
    ),
)


def cancellation(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    threshold_bps: int = 3000,
) -> dict[str, object]:
    """Bookings lost to cancellation and no-show, by service cohort.

    ``lost_bps`` is cancellations plus no-shows over bookings
    whose service fell in the window; ``fee_recovery_bps`` is
    fees kept over fees plus refunds, the share of the lost
    money the house actually held. An area losing more than
    the threshold of its bookings exits 1.
    """
    threshold = validation.require_int(threshold_bps, "threshold_bps", minimum=0, maximum=10_000)
    start, end = cc.window(from_on, to_on)
    rows: list[dict[str, object]] = []
    for area, basis, sql in _CANCEL_SOURCES:
        figures = {"bookings": 0, "cancelled": 0, "no_shows": 0, "fee_cents": 0, "refund_cents": 0}
        if sql:
            found = cc.query(conn, sql, (start, start, end, end))[0]
            figures = {field: int(found[field]) for field in figures}
        lost = figures["cancelled"] + figures["no_shows"]
        rows.append(
            {
                "area": area,
                "basis": basis,
                **figures,
                "lost": lost,
                "lost_bps": cc.bps(lost, figures["bookings"]),
                "fee_recovery_bps": cc.bps(
                    figures["fee_cents"], figures["fee_cents"] + figures["refund_cents"]
                ),
                "over_threshold": cc.bps(lost, figures["bookings"]) > threshold,
            }
        )
    totals = cc.row_totals(
        rows, ("bookings", "cancelled", "no_shows", "lost", "fee_cents", "refund_cents")
    )
    totals["lost_bps"] = cc.bps(totals["lost"], totals["bookings"])
    totals["fee_recovery_bps"] = cc.bps(
        totals["fee_cents"], totals["fee_cents"] + totals["refund_cents"]
    )
    attention = sum(1 for row in rows if row["over_threshold"])
    return cc.window_payload(
        rows, totals, attention, from_on=start, to_on=end, threshold_bps=threshold
    )
