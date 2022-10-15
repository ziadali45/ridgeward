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

from ridgeward import timeutil, validation
from ridgeward.tour_common import as_of_date, date_range, num, ratio_round
from ridgeward.vocab_tour import (
    BOOKING_STATUSES,
    DEPARTURE_STATUSES,
    MAX_GUIDE_MINUTES_PER_DAY,
    REVENUE_GROUPINGS,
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
    "(SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
    "JOIN tour_departures t ON t.id = b.departure_id, d "
    "WHERE date(t.starts_at) = d.day AND b.status IN ('booked', 'checked_in')) "
    "AS live_guests_on_day, "
    "(SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
    "JOIN tour_departures t ON t.id = b.departure_id, d "
    "WHERE date(t.starts_at) = d.day AND b.status = 'checked_in') "
    "AS checked_in_guests_on_day, "
    "(SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
    "JOIN tour_departures t ON t.id = b.departure_id, d "
    "WHERE date(t.starts_at) = d.day AND b.status = 'no_show') AS no_show_guests_on_day, "
    "(SELECT COUNT(*) FROM tour_bookings b JOIN tour_departures t "
    "ON t.id = b.departure_id, d WHERE date(t.starts_at) = d.day "
    "AND b.status IN ('booked', 'checked_in') AND b.waiver_signed = 0) "
    "AS unsigned_bookings_on_day, "
    "(SELECT COALESCE(SUM(b.total_cents - b.refund_cents), 0) FROM tour_bookings b "
    "JOIN tour_departures t ON t.id = b.departure_id, d "
    "WHERE date(t.starts_at) = d.day) AS net_revenue_cents_on_day, "
    "(SELECT COALESCE(SUM(b.refund_cents), 0) FROM tour_bookings b "
    "JOIN tour_departures t ON t.id = b.departure_id, d "
    "WHERE date(t.starts_at) = d.day) AS refund_cents_on_day, "
    "(SELECT COALESCE(SUM(b.cancellation_fee_cents), 0) FROM tour_bookings b "
    "JOIN tour_departures t ON t.id = b.departure_id, d "
    "WHERE date(t.starts_at) = d.day) AS fee_cents_on_day, "
    "(SELECT COALESCE(SUM(b.discount_cents), 0) FROM tour_bookings b "
    "JOIN tour_departures t ON t.id = b.departure_id, d "
    "WHERE date(t.starts_at) = d.day) AS discount_cents_on_day, "
    "(SELECT COALESCE(SUM(e.beacon_issued + e.shovel_issued + e.probe_issued "
    "- e.beacon_returned - e.shovel_returned - e.probe_returned "
    "- e.beacon_lost - e.shovel_lost - e.probe_lost), 0) "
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
_MONEY_FIELDS = (
    "gross_cents",
    "discount_cents",
    "total_cents",
    "refund_cents",
    "fee_cents",
    "net_cents",
    "loss_fee_cents",
)


def _window(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    start_day, end_day = date_range(from_on, to_on)
    return (
        timeutil.format_date(start_day) if start_day else None,
        timeutil.format_date(end_day) if end_day else None,
    )


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    day = as_of_date(as_of)
    day_text = timeutil.format_date(day)
    row = conn.execute(_SUMMARY_SQL, (day_text,)).fetchone()
    report: dict[str, object] = {"as_of": day_text}
    for field in _SUMMARY_FIELDS_TEXT.split():
        report[field] = int(row[field])
    by_departure = dict.fromkeys(DEPARTURE_STATUSES, 0)
    for status_row in conn.execute(
        "SELECT status, COUNT(*) AS n FROM tour_departures "
        "WHERE date(starts_at) = ? GROUP BY status",
        (day_text,),
    ).fetchall():
        by_departure[str(status_row["status"])] = int(status_row["n"])
    report["departures_by_status_on_day"] = by_departure
    by_booking = dict.fromkeys(BOOKING_STATUSES, 0)
    for status_row in conn.execute(
        "SELECT b.status AS status, COUNT(*) AS n FROM tour_bookings b "
        "JOIN tour_departures t ON t.id = b.departure_id "
        "WHERE date(t.starts_at) = ? GROUP BY b.status",
        (day_text,),
    ).fetchall():
        by_booking[str(status_row["status"])] = int(status_row["n"])
    report["bookings_by_status_on_day"] = by_booking
    capacity = num(report, "capacity_on_day")
    live = num(report, "live_guests_on_day")
    report["occupancy_pct_x10_on_day"] = ratio_round(live * 1_000, capacity) if capacity else 0
    report["attention"] = (
        num(report, "weather_holds_on_day")
        + num(report, "unsigned_bookings_on_day")
        + num(report, "equipment_outstanding")
        + num(report, "serious_incidents_on_day")
        + num(report, "no_show_guests_on_day")
    )
    return report


def revenue(
    conn: sqlite3.Connection,
    *,
    by: str = "product",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Booking revenue by product, kind, or departure day.

    Every booking in the window counts, cancelled and no-show
    included, with refunds and fees shown rather than netted away;
    equipment loss fees ride alongside the group that earned them.
    """
    grouping = validation.require_choice(by, "by", REVENUE_GROUPINGS)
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
        entry["net_per_guest_cents"] = ratio_round(int(row["net_cents"]), guests) if guests else 0
        report_rows.append(entry)
    return {
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "totals": {
            **totals,
            "net_per_guest_cents": (
                ratio_round(totals["net_cents"], totals["guests"]) if totals["guests"] else 0
            ),
        },
        "refunds_total": totals["refund_cents"],
    }


def occupancy(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Per-departure fullness in a window, cancelled tours aside."""
    start, end = _window(from_on, to_on)
    rows = conn.execute(
        "SELECT t.code AS departure_code, p.code AS product_code, "
        "p.kind AS product_kind, t.starts_at AS starts_at, "
        "t.status AS status, t.capacity AS capacity, "
        "m.code AS guide_code, "
        "(SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
        "WHERE b.departure_id = t.id AND b.status IN ('booked', 'checked_in')) "
        "AS live_guests, "
        "(SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
        "WHERE b.departure_id = t.id AND b.status = 'checked_in') "
        "AS checked_in_guests, "
        "(SELECT COUNT(*) FROM tour_bookings b WHERE b.departure_id = t.id "
        "AND b.status IN ('booked', 'checked_in') AND b.waiver_signed = 0) "
        "AS unsigned_bookings "
        "FROM tour_departures t "
        "JOIN tour_products p ON p.id = t.product_id "
        "JOIN members m ON m.id = t.guide_member_id "
        "WHERE t.status != 'cancelled' "
        "AND (? IS NULL OR date(t.starts_at) >= ?) "
        "AND (? IS NULL OR date(t.starts_at) <= ?) "
        "ORDER BY t.starts_at, t.code",
        (start, start, end, end),
    ).fetchall()
    report_rows: list[dict[str, object]] = []
    capacity_total = 0
    live_total = 0
    attention = 0
    for row in rows:
        capacity = int(row["capacity"])
        live = int(row["live_guests"])
        capacity_total += capacity
        live_total += live
        attention += int(row["unsigned_bookings"]) + (1 if row["status"] == "weather_hold" else 0)
        report_rows.append(
            {
                "departure_code": str(row["departure_code"]),
                "product_code": str(row["product_code"]),
                "product_kind": str(row["product_kind"]),
                "guide_code": str(row["guide_code"]),
                "starts_at": str(row["starts_at"]),
                "status": str(row["status"]),
                "capacity": capacity,
                "live_guests": live,
                "checked_in_guests": int(row["checked_in_guests"]),
                "unsigned_bookings": int(row["unsigned_bookings"]),
                "seats_left": capacity - live,
                "is_full": live >= capacity,
                "occupancy_pct_x10": ratio_round(live * 1_000, capacity),
            }
        )
    return {
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "departures": len(report_rows),
        "full_departures": sum(1 for entry in report_rows if entry["is_full"]),
        "capacity_total": capacity_total,
        "live_guests_total": live_total,
        "occupancy_pct_x10": (
            ratio_round(live_total * 1_000, capacity_total) if capacity_total else 0
        ),
        "attention": attention,
    }


def guide_load(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Tour minutes and guests per guide per day, overloads flagged."""
    start, end = _window(from_on, to_on)
    rows = conn.execute(
        "SELECT m.code AS guide_code, m.name AS guide_name, "
        "date(t.starts_at) AS day, COUNT(*) AS departures, "
        "COALESCE(SUM(t.duration_minutes), 0) AS tour_minutes, "
        "COALESCE(SUM((SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
        "WHERE b.departure_id = t.id "
        "AND b.status IN ('booked', 'checked_in', 'no_show'))), 0) AS guests "
        "FROM tour_departures t JOIN members m ON m.id = t.guide_member_id "
        "WHERE t.status != 'cancelled' "
        "AND (? IS NULL OR date(t.starts_at) >= ?) "
        "AND (? IS NULL OR date(t.starts_at) <= ?) "
        "GROUP BY m.code, m.name, date(t.starts_at) "
        "ORDER BY day, tour_minutes DESC, m.code",
        (start, start, end, end),
    ).fetchall()
    report_rows: list[dict[str, object]] = []
    overloaded = 0
    for row in rows:
        minutes = int(row["tour_minutes"])
        over = minutes > MAX_GUIDE_MINUTES_PER_DAY
        overloaded += 1 if over else 0
        report_rows.append(
            {
                "guide_code": str(row["guide_code"]),
                "guide_name": str(row["guide_name"]),
                "day": str(row["day"]),
                "departures": int(row["departures"]),
                "tour_minutes": minutes,
                "guests": int(row["guests"]),
                "overloaded": over,
                "minutes_over": max(0, minutes - MAX_GUIDE_MINUTES_PER_DAY),
            }
        )
    return {
        "from_on": start,
        "to_on": end,
        "max_minutes_per_day": MAX_GUIDE_MINUTES_PER_DAY,
        "rows": report_rows,
        "guide_days": len(report_rows),
        "tour_minutes_total": sum(num(entry, "tour_minutes") for entry in report_rows),
        "guests_total": sum(num(entry, "guests") for entry in report_rows),
        "overloaded": overloaded,
    }
