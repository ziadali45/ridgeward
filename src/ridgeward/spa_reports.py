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

from ridgeward import timeutil, validation
from ridgeward.dining_common import (
    as_of_date,
    day_summary,
    ratio_round,
    status_counts,
    window_bounds,
)
from ridgeward.spa_shifts import shift_minutes_in_window
from ridgeward.ticketing_common import num
from ridgeward.vocab_spa import (
    BOOKING_STATUSES,
    OPERATING_MINUTES_PER_DAY,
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
    report, day_text = day_summary(conn, as_of, _SUMMARY_SQL, _SUMMARY_FIELDS_TEXT)
    report["rooms_by_status"] = status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM spa_rooms WHERE ? IS NOT NULL GROUP BY status",
        day_text,
        ROOM_STATUSES,
    )
    report["bookings_by_status_on_day"] = status_counts(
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
    start, end = window_bounds(from_on, to_on)
    group_sql = {
        "treatment": "t.code",
        "therapist": "th.code",
        "room": "r.code",
        "day": "date(b.starts_at)",
    }[grouping]
    rows = conn.execute(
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
        "JOIN spa_rooms r ON r.id = b.room_id "
        "WHERE (? IS NULL OR date(b.starts_at) >= ?) "
        "AND (? IS NULL OR date(b.starts_at) <= ?) "
        f"GROUP BY {group_sql} ORDER BY grp",
        (start, start, end, end),
    ).fetchall()
    totals: dict[str, int] = dict.fromkeys(("bookings", "guests", *_MONEY_FIELDS), 0)
    report_rows: list[dict[str, object]] = []
    for row in rows:
        entry: dict[str, object] = {"group": str(row["grp"])}
        for field in totals:
            entry[field] = int(row[field])
            totals[field] += int(row[field])
        guests = totals_guest_count = int(row["guests"])
        entry["net_per_guest_cents"] = (
            ratio_round(int(row["net_cents"]), guests) if totals_guest_count else 0
        )
        report_rows.append(entry)
    package_row = conn.execute(
        "SELECT COUNT(*) AS packages_sold, "
        "COALESCE(SUM(price_cents), 0) AS package_sales_cents, "
        "COALESCE(SUM(sessions_total), 0) AS sessions_sold "
        "FROM spa_packages WHERE (? IS NULL OR purchased_on >= ?) "
        "AND (? IS NULL OR purchased_on <= ?)",
        (start, start, end, end),
    ).fetchone()
    return {
        "rows": report_rows,
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "totals": {
            **totals,
            "net_per_guest_cents": (
                ratio_round(totals["net_cents"], totals["guests"]) if totals["guests"] else 0
            ),
            "packages_sold": int(package_row["packages_sold"]),
            "package_sales_cents": int(package_row["package_sales_cents"]),
            "sessions_sold": int(package_row["sessions_sold"]),
        },
        "refunds_total": totals["refund_cents"],
    }


def _window_days(start: str | None, end: str | None) -> int:
    """Inclusive days in a report window, defaulting to today."""
    first = timeutil.parse_stored_date(start) if start else as_of_date(None)
    last = timeutil.parse_stored_date(end) if end else first
    if start and not end:
        last = first
    if end and not start:
        first = last
    return (last - first).days + 1


def utilisation(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Booked minutes against room and therapist capacity.

    Rooms divide by operating minutes per day across the
    window; therapists divide by their exact shift minutes
    starting in the window. Cancelled bookings hold nothing;
    no-shows held their slot and count.
    """
    start, end = window_bounds(from_on, to_on)
    days = _window_days(start, end)
    room_capacity = OPERATING_MINUTES_PER_DAY * days
    room_rows: list[dict[str, object]] = []
    maintenance = 0
    for row in conn.execute(
        "SELECT r.code, r.kind, r.status, r.capacity, "
        "COALESCE(SUM(CASE WHEN b.id IS NOT NULL THEN b.duration_minutes "
        "ELSE 0 END), 0) AS booked_minutes, "
        "COUNT(b.id) AS bookings "
        "FROM spa_rooms r LEFT JOIN spa_bookings b ON b.room_id = r.id "
        "AND b.status != 'cancelled' "
        "AND (? IS NULL OR date(b.starts_at) >= ?) "
        "AND (? IS NULL OR date(b.starts_at) <= ?) "
        "GROUP BY r.code, r.kind, r.status, r.capacity ORDER BY r.code",
        (start, start, end, end),
    ).fetchall():
        booked = int(row["booked_minutes"])
        maintenance += 1 if row["status"] == "maintenance" else 0
        room_rows.append(
            {
                "room_code": str(row["code"]),
                "kind": str(row["kind"]),
                "status": str(row["status"]),
                "capacity": int(row["capacity"]),
                "bookings": int(row["bookings"]),
                "booked_minutes": booked,
                "capacity_minutes": room_capacity,
                "utilisation_pct_x10": ratio_round(booked * 1_000, room_capacity),
            }
        )
    therapist_rows: list[dict[str, object]] = []
    for row in conn.execute(
        "SELECT th.id, th.code, th.status, "
        "COALESCE(SUM(CASE WHEN b.id IS NOT NULL THEN b.duration_minutes "
        "ELSE 0 END), 0) AS booked_minutes, COUNT(b.id) AS bookings "
        "FROM spa_therapists th LEFT JOIN spa_bookings b "
        "ON b.therapist_id = th.id AND b.status != 'cancelled' "
        "AND (? IS NULL OR date(b.starts_at) >= ?) "
        "AND (? IS NULL OR date(b.starts_at) <= ?) "
        "GROUP BY th.id, th.code, th.status ORDER BY th.code",
        (start, start, end, end),
    ).fetchall():
        booked = int(row["booked_minutes"])
        shift_minutes = shift_minutes_in_window(conn, int(row["id"]), start, end)
        therapist_rows.append(
            {
                "therapist_code": str(row["code"]),
                "status": str(row["status"]),
                "bookings": int(row["bookings"]),
                "booked_minutes": booked,
                "shift_minutes": shift_minutes,
                "utilisation_pct_x10": (
                    ratio_round(booked * 1_000, shift_minutes) if shift_minutes else 0
                ),
            }
        )
    return {
        "from_on": start,
        "to_on": end,
        "days": days,
        "operating_minutes_per_day": OPERATING_MINUTES_PER_DAY,
        "rooms": room_rows,
        "therapists": therapist_rows,
        "booked_minutes_total": sum(num(row, "booked_minutes") for row in room_rows),
        "attention": maintenance,
    }


def quality(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Water chemistry per pool over a window, in exact tenths.

    Averages round half up on the tenths figures themselves.
    A pool with no check in the window is named unchecked --
    silence is not clean water -- and counts as attention
    alongside every out-of-range check.
    """
    start, end = window_bounds(from_on, to_on)
    rows: list[dict[str, object]] = []
    unchecked = 0
    out_total = 0
    for row in conn.execute(
        "SELECT r.code, r.status, COUNT(w.id) AS checks, "
        "COALESCE(SUM(CASE WHEN w.in_range = 1 THEN 1 ELSE 0 END), 0) "
        "AS in_range_checks, "
        "COALESCE(SUM(CASE WHEN w.in_range = 0 THEN 1 ELSE 0 END), 0) "
        "AS out_of_range_checks, "
        "COALESCE(SUM(w.chlorine_x10), 0) AS chlorine_sum, "
        "COALESCE(SUM(w.ph_x10), 0) AS ph_sum, "
        "MIN(w.chlorine_x10) AS chlorine_min_x10, "
        "MAX(w.chlorine_x10) AS chlorine_max_x10, "
        "MIN(w.ph_x10) AS ph_min_x10, MAX(w.ph_x10) AS ph_max_x10 "
        "FROM spa_rooms r LEFT JOIN spa_water_checks w ON w.room_id = r.id "
        "AND (? IS NULL OR date(w.checked_at) >= ?) "
        "AND (? IS NULL OR date(w.checked_at) <= ?) "
        "WHERE r.kind = 'pool' GROUP BY r.code, r.status ORDER BY r.code",
        (start, start, end, end),
    ).fetchall():
        checks = int(row["checks"])
        out = int(row["out_of_range_checks"])
        out_total += out
        unchecked += 1 if checks == 0 else 0
        rows.append(
            {
                "room_code": str(row["code"]),
                "status": str(row["status"]),
                "checks": checks,
                "in_range_checks": int(row["in_range_checks"]),
                "out_of_range_checks": out,
                "avg_chlorine_x10": (
                    ratio_round(int(row["chlorine_sum"]), checks) if checks else None
                ),
                "avg_ph_x10": ratio_round(int(row["ph_sum"]), checks) if checks else None,
                "chlorine_min_x10": row["chlorine_min_x10"],
                "chlorine_max_x10": row["chlorine_max_x10"],
                "ph_min_x10": row["ph_min_x10"],
                "ph_max_x10": row["ph_max_x10"],
                "unchecked": checks == 0,
            }
        )
    return {
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "pools": len(rows),
        "checks_total": sum(num(row, "checks") for row in rows),
        "out_of_range_total": out_total,
        "unchecked_pools": unchecked,
        "attention": out_total + unchecked,
    }
