"""Tour reports: day summary, revenue, occupancy, and guide load.

Every figure is an exact integer -- cents, guests, seats, minutes,
kit units -- from batch aggregate queries, never a per-row lookup.
Revenue is stated gross, discount, total, refund, fee, and net
(total minus refund) so a weather-cancelled day reconciles to the
cent instead of vanishing. Occupancy derives fullness from live
guests against snapshotted capacity, and guide load flags any
guide over the daily tour-minute ceiling however the day splits.

Problem reports answer negative: a summary with weather holds,
unsigned waivers, outstanding kit, serious incidents, or no-shows
on the day; an occupancy window holding a hold or an unsigned
manifest; a guide-load window with an overloaded guide; and a
revenue window that refunded anything all exit 1.
"""

from __future__ import annotations

import sqlite3
from functools import partial

from ridgeward import dining_reports_common as drc
from ridgeward.dining_reports_common import dc, timeutil, validation
from ridgeward.tour_common import EQUIPMENT_OUTSTANDING
from ridgeward.vocab_tour import (
    BOOKING_STATUSES,
    DEPARTURE_STATUSES,
    REVENUE_GROUPINGS,
)

_day_booking_sum = partial(
    drc.day_sum,
    "tour_bookings b JOIN tour_departures t ON t.id = b.departure_id",
    "date(t.starts_at)",
)


_SUMMARY_SQL = (
    "WITH d AS (SELECT ? AS day) SELECT "
    "(SELECT COUNT(*) FROM tour_products WHERE status = 'active') AS products_active, "
    "(SELECT COUNT(*) FROM tour_products WHERE status = 'retired') AS products_retired, "
    "(SELECT COUNT(*) FROM tour_departures, d WHERE date(starts_at) = d.day) "
    "AS departures_on_day, "
    "(SELECT COUNT(*) FROM tour_departures, d WHERE date(starts_at) = d.day "
    "AND status = 'weather_hold') AS weather_holds_on_day, "
    "(SELECT COUNT(*) FROM tour_departures, d WHERE date(starts_at) = d.day "
    "AND status = 'cancelled') AS departures_cancelled_on_day, "
    "(SELECT COALESCE(SUM(capacity), 0) FROM tour_departures, d "
    "WHERE date(starts_at) = d.day AND status != 'cancelled') AS capacity_on_day, "
    "(SELECT COUNT(*) FROM tour_bookings b JOIN tour_departures t "
    "ON t.id = b.departure_id, d WHERE date(t.starts_at) = d.day) AS bookings_on_day, "
    + _day_booking_sum("b.party_size", " AND b.status IN ('booked', 'checked_in')")
    + " AS live_guests_on_day, "
    + _day_booking_sum("b.party_size", " AND b.status = 'checked_in'")
    + " AS checked_in_guests_on_day, "
    + _day_booking_sum("b.party_size", " AND b.status = 'no_show'")
    + " AS no_show_guests_on_day, "
    "(SELECT COUNT(*) FROM tour_bookings b JOIN tour_departures t "
    "ON t.id = b.departure_id, d WHERE date(t.starts_at) = d.day "
    "AND b.status IN ('booked', 'checked_in') AND b.waiver_signed = 0) "
    "AS unsigned_bookings_on_day, "
    + _day_booking_sum("b.total_cents - b.refund_cents")
    + " AS net_revenue_cents_on_day, "
    + _day_booking_sum("b.refund_cents")
    + " AS refund_cents_on_day, "
    + _day_booking_sum("b.cancellation_fee_cents")
    + " AS fee_cents_on_day, "
    + _day_booking_sum("b.discount_cents")
    + " AS discount_cents_on_day, "
    f"(SELECT COALESCE(SUM({EQUIPMENT_OUTSTANDING}), 0) "
    "FROM tour_equipment_issues e) AS equipment_outstanding, "
    "(SELECT COALESCE(SUM(loss_fee_cents), 0) FROM tour_equipment_issues) "
    "AS loss_fee_cents_total, "
    "(SELECT COUNT(*) FROM tour_incidents, d WHERE date(occurred_at) = d.day) "
    "AS incidents_on_day, "
    "(SELECT COUNT(*) FROM tour_incidents, d WHERE date(occurred_at) = d.day "
    "AND severity IN ('serious', 'critical')) AS serious_incidents_on_day, "
    "(SELECT COUNT(*) FROM tour_incidents, d WHERE date(occurred_at) = d.day "
    "AND kind = 'turnaround') AS turnarounds_on_day, "
    "(SELECT COUNT(DISTINCT guide_member_id) FROM tour_departures, d "
    "WHERE date(starts_at) = d.day AND status != 'cancelled') AS guides_on_day"
)
_SUMMARY_FIELDS_TEXT = (
    "products_active products_retired departures_on_day "
    "weather_holds_on_day departures_cancelled_on_day capacity_on_day "
    "bookings_on_day live_guests_on_day checked_in_guests_on_day "
    "no_show_guests_on_day unsigned_bookings_on_day "
    "net_revenue_cents_on_day refund_cents_on_day fee_cents_on_day "
    "discount_cents_on_day equipment_outstanding loss_fee_cents_total "
    "incidents_on_day serious_incidents_on_day turnarounds_on_day "
    "guides_on_day"
)
_MONEY_FIELDS_TEXT = (
    "gross_cents discount_cents total_cents refund_cents fee_cents net_cents loss_fee_cents"
)
_MONEY_FIELDS: tuple[str, ...] = tuple(_MONEY_FIELDS_TEXT.split())


def _window(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    start_day, end_day = dc.date_range(from_on, to_on)
    return (
        timeutil.format_date(start_day) if start_day else None,
        timeutil.format_date(end_day) if end_day else None,
    )


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    report, day_text = drc.day_summary(conn, as_of, _SUMMARY_SQL, _SUMMARY_FIELDS_TEXT)
    report["departures_by_status_on_day"] = drc.status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM tour_departures "
        "WHERE date(starts_at) = ? GROUP BY status",
        day_text,
        DEPARTURE_STATUSES,
    )
    report["bookings_by_status_on_day"] = drc.status_counts(
        conn,
        "SELECT b.status AS status, COUNT(*) AS n FROM tour_bookings b "
        "JOIN tour_departures t ON t.id = b.departure_id "
        "WHERE date(t.starts_at) = ? GROUP BY b.status",
        day_text,
        BOOKING_STATUSES,
    )
    capacity = dc.num(report, "capacity_on_day")
    live = dc.num(report, "live_guests_on_day")
    report["occupancy_pct_x10_on_day"] = dc.ratio_round(live * 1_000, capacity) if capacity else 0
    report["attention"] = (
        dc.num(report, "weather_holds_on_day")
        + dc.num(report, "unsigned_bookings_on_day")
        + dc.num(report, "equipment_outstanding")
        + dc.num(report, "serious_incidents_on_day")
        + dc.num(report, "no_show_guests_on_day")
    )
    return report


def revenue(
    conn: sqlite3.Connection,
    *,
    grouping: str = "product",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Booking revenue by product, kind, or departure day.

    Every booking in the window counts, cancelled and no-show
    included, with refunds and fees shown rather than netted away;
    equipment loss fees ride alongside the group that earned them.
    """
    grouping = validation.require_choice(grouping, "by", REVENUE_GROUPINGS)
    start, end = _window(from_on, to_on)
    group_sql = {"product": "p.code", "kind": "p.kind", "day": "date(t.starts_at)"}[grouping]
    rows = conn.execute(
        f"SELECT {group_sql} AS grp, COUNT(*) AS bookings, "
        "COALESCE(SUM(b.party_size), 0) AS guests, "
        "COALESCE(SUM(b.gross_cents), 0) AS gross_cents, "
        "COALESCE(SUM(b.discount_cents), 0) AS discount_cents, "
        "COALESCE(SUM(b.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(b.refund_cents), 0) AS refund_cents, "
        "COALESCE(SUM(b.cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(b.total_cents - b.refund_cents), 0) AS net_cents, "
        "COALESCE(SUM(e.loss_fee_cents), 0) AS loss_fee_cents "
        "FROM tour_bookings b "
        "JOIN tour_departures t ON t.id = b.departure_id "
        "JOIN tour_products p ON p.id = t.product_id "
        "LEFT JOIN tour_equipment_issues e ON e.booking_id = b.id "
        "WHERE (? IS NULL OR date(t.starts_at) >= ?) "
        "AND (? IS NULL OR date(t.starts_at) <= ?) "
        f"GROUP BY {group_sql} ORDER BY grp",
        (start, start, end, end),
    ).fetchall()
    report_rows: list[dict[str, object]] = []
    totals: dict[str, int] = {"bookings": 0, "guests": 0, **dict.fromkeys(_MONEY_FIELDS, 0)}
    for row in rows:
        entry: dict[str, object] = {"group": str(row["grp"])}
        for field in ("bookings", "guests", *_MONEY_FIELDS):
            entry[field] = int(row[field])
            totals[field] += int(row[field])
        guests = int(row["guests"])
        entry["net_per_guest_cents"] = (
            dc.ratio_round(int(row["net_cents"]), guests) if guests else 0
        )
        report_rows.append(entry)
    return {
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "totals": {
            **totals,
            "net_per_guest_cents": (
                dc.ratio_round(totals["net_cents"], totals["guests"]) if totals["guests"] else 0
            ),
        },
        "refunds_total": totals["refund_cents"],
    }
