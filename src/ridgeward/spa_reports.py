"""Spa reports: summary, revenue, utilisation, water quality.

Every figure is an exact integer -- cents, guests, minutes,
sessions, chemistry tenths -- from batch aggregate queries,
never a per-row lookup. Revenue is stated gross, discount,
add-ons, total, refund, fee, and net (total minus refund) so a
cancelled day reconciles to the cent instead of vanishing.
Utilisation divides booked minutes by operating minutes for
rooms and by shift minutes for therapists, in exact tenths of
a percent. Quality averages chemistry in tenths over the
window and names every pool with no check at all.

Problem reports answer negative: a summary with an open pool
lacking an in-range check that day, out-of-range chemistry, or
no-shows; a revenue window that refunded anything; a
utilisation window holding a room in maintenance; and a
quality window with out-of-range checks or unchecked pools all
exit 1.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import dining_reports_common as drc
from ridgeward import validation
from ridgeward.ticketing_common import num
from ridgeward.vocab_spa import (
    BOOKING_STATUSES,
    REVENUE_GROUPINGS,
    ROOM_STATUSES,
)


def _booking_day_total(expr: str, condition: str = "") -> str:
    """One booking aggregate over bookings starting on the day."""
    return (
        f"(SELECT COALESCE(SUM({expr}), 0) FROM spa_bookings b, d "
        f"WHERE date(b.starts_at) = d.day{condition})"
    )


_SUMMARY_SQL = (
    "WITH d AS (SELECT ? AS day) SELECT "
    "(SELECT COUNT(*) FROM spa_rooms WHERE status = 'open') AS rooms_open, "
    "(SELECT COUNT(*) FROM spa_rooms WHERE status = 'maintenance') "
    "AS rooms_maintenance, "
    "(SELECT COUNT(*) FROM spa_rooms WHERE kind = 'pool' AND status = 'open') "
    "AS pools_open, "
    "(SELECT COUNT(*) FROM spa_rooms WHERE kind = 'pool') AS pools_total, "
    "(SELECT COUNT(*) FROM spa_rooms r, d WHERE r.kind = 'pool' "
    "AND r.status = 'open' AND NOT EXISTS (SELECT 1 FROM spa_water_checks w "
    "WHERE w.room_id = r.id AND date(w.checked_at) = d.day AND w.in_range = 1 "
    "AND w.id = (SELECT w2.id FROM spa_water_checks w2 WHERE w2.room_id = r.id "
    "AND date(w2.checked_at) = d.day ORDER BY w2.checked_at DESC, w2.id DESC "
    "LIMIT 1))) AS pools_open_without_check, "
    "(SELECT COUNT(*) FROM spa_treatments WHERE status = 'active') "
    "AS treatments_active, "
    "(SELECT COUNT(*) FROM spa_therapists WHERE status = 'active') "
    "AS therapists_active, "
    "(SELECT COUNT(*) FROM spa_bookings b, d WHERE date(b.starts_at) = d.day) "
    "AS bookings_on_day, "
    + _booking_day_total("b.party_size", " AND b.status IN ('booked', 'confirmed')")
    + " AS live_guests_on_day, "
    + _booking_day_total("b.duration_minutes", " AND b.status != 'cancelled'")
    + " AS booked_minutes_on_day, "
    + _booking_day_total("b.addons_cents")
    + " AS addons_cents_on_day, "
    + _booking_day_total("b.discount_cents")
    + " AS discount_cents_on_day, "
    + _booking_day_total("b.cancellation_fee_cents")
    + " AS fee_cents_on_day, "
    + _booking_day_total("b.refund_cents")
    + " AS refund_cents_on_day, "
    + _booking_day_total("b.total_cents - b.refund_cents")
    + " AS net_revenue_cents_on_day, "
    "(SELECT COUNT(*) FROM spa_packages WHERE status = 'active') AS packages_active, "
    "(SELECT COALESCE(SUM(sessions_total - sessions_used), 0) "
    "FROM spa_packages WHERE status = 'active') AS package_sessions_remaining, "
    "(SELECT COUNT(*) FROM spa_water_checks w, d "
    "WHERE date(w.checked_at) = d.day) AS water_checks_on_day, "
    "(SELECT COUNT(*) FROM spa_water_checks w, d "
    "WHERE date(w.checked_at) = d.day AND w.in_range = 0) "
    "AS water_out_of_range_on_day, "
    "(SELECT COUNT(DISTINCT therapist_id) FROM spa_shifts s, d "
    "WHERE date(s.starts_at) = d.day) AS therapists_on_shift"
)
_SUMMARY_FIELDS_TEXT = (
    "rooms_open rooms_maintenance pools_open pools_total "
    "pools_open_without_check treatments_active therapists_active "
    "bookings_on_day live_guests_on_day booked_minutes_on_day "
    "net_revenue_cents_on_day refund_cents_on_day fee_cents_on_day "
    "discount_cents_on_day addons_cents_on_day packages_active "
    "package_sessions_remaining water_checks_on_day "
    "water_out_of_range_on_day therapists_on_shift"
)
_MONEY_FIELDS_TEXT = (
    "gross_cents discount_cents addons_cents total_cents refund_cents fee_cents net_cents"
)
_MONEY_FIELDS: tuple[str, ...] = tuple(_MONEY_FIELDS_TEXT.split())


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    report, day_text = drc.day_summary(conn, as_of, _SUMMARY_SQL, _SUMMARY_FIELDS_TEXT)
    report["rooms_by_status"] = drc.status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM spa_rooms WHERE ? IS NOT NULL GROUP BY status",
        day_text,
        ROOM_STATUSES,
    )
    report["bookings_by_status_on_day"] = drc.status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM spa_bookings WHERE date(starts_at) = ? GROUP BY status",
        day_text,
        BOOKING_STATUSES,
    )
    by_status = report["bookings_by_status_on_day"]
    no_shows = by_status["no_show"] if isinstance(by_status, dict) else 0
    report["attention"] = (
        num(report, "pools_open_without_check")
        + num(report, "water_out_of_range_on_day")
        + int(no_shows)
    )
    return report


def revenue(
    conn: sqlite3.Connection,
    *,
    grouping: str = "treatment",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Booking revenue by treatment, therapist, room, or day.

    Every booking in the window counts, cancelled and no-show
    included, with discounts, add-ons, refunds, and fees shown
    rather than netted away. Package sales in the window ride
    in the totals beside the booking money they will settle.
    """
    grouping = validation.require_choice(grouping, "by", REVENUE_GROUPINGS)
    start, end = dc.window_bounds(from_on, to_on)
    group_sql = {
        "treatment": "t.code",
        "therapist": "th.code",
        "room": "r.code",
        "day": "date(b.starts_at)",
    }[grouping]

    def derive(entry: dict[str, object]) -> None:
        entry["net_per_guest_cents"] = drc.per_unit(num(entry, "net_cents"), num(entry, "guests"))

    def extra(totals: dict[str, int]) -> dict[str, int]:
        package_row = conn.execute(
            "SELECT COUNT(*) AS packages_sold, "
            "COALESCE(SUM(price_cents), 0) AS package_sales_cents, "
            "COALESCE(SUM(sessions_total), 0) AS sessions_sold "
            "FROM spa_packages WHERE (? IS NULL OR purchased_on >= ?) "
            "AND (? IS NULL OR purchased_on <= ?)",
            (start, start, end, end),
        ).fetchone()
        return {
            "net_per_guest_cents": drc.per_unit(totals["net_cents"], totals["guests"]),
            "packages_sold": int(package_row["packages_sold"]),
            "package_sales_cents": int(package_row["package_sales_cents"]),
            "sessions_sold": int(package_row["sessions_sold"]),
        }

    return drc.booking_revenue(
        conn,
        f"SELECT {group_sql} AS grp, COUNT(*) AS bookings, "
        "COALESCE(SUM(b.party_size), 0) AS guests, "
        "COALESCE(SUM(b.gross_cents), 0) AS gross_cents, "
        "COALESCE(SUM(b.discount_cents), 0) AS discount_cents, "
        "COALESCE(SUM(b.addons_cents), 0) AS addons_cents, "
        "COALESCE(SUM(b.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(b.refund_cents), 0) AS refund_cents, "
        "COALESCE(SUM(b.cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(b.total_cents - b.refund_cents), 0) AS net_cents "
        "FROM spa_bookings b "
        "JOIN spa_treatments t ON t.id = b.treatment_id "
        "JOIN spa_therapists th ON th.id = b.therapist_id "
        "JOIN spa_rooms r ON r.id = b.room_id ",
        group_sql,
        _MONEY_FIELDS,
        drc.RevenueWindow(grouping, start, end),
        derive=derive,
        extra=extra,
    )
