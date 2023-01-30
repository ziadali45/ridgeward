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


def occupancy(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Room-nights sold against room-nights available, per room type.

    A stay contributes only its nights inside the window, so
    a ten-night stay in a three-night window counts three.
    Held, confirmed, in-house, and completed stays count as
    sold; cancelled and no-show nights were never occupied.
    A type selling every available room-night is attention:
    the next guest for it is turned away.
    """
    start, end, days = _window(from_on, to_on)
    first = timeutil.parse_stored_date(start)
    last_exclusive = timeutil.parse_stored_date(end) + timedelta(days=1)
    sold: dict[int, dict[str, int]] = {}
    for row in conn.execute(
        "SELECT room_type_id, check_in_on, check_out_on, party_size, room_total_cents "
        "FROM lodge_reservations WHERE status IN "
        "('held', 'confirmed', 'checked_in', 'checked_out') "
        "AND check_in_on < ? AND check_out_on > ?",
        (timeutil.format_date(last_exclusive), start),
    ).fetchall():
        stay_in = max(timeutil.parse_stored_date(str(row["check_in_on"])), first)
        stay_out = min(timeutil.parse_stored_date(str(row["check_out_on"])), last_exclusive)
        nights = max(0, (stay_out - stay_in).days)
        bucket = sold.setdefault(
            int(row["room_type_id"]),
            {"stays": 0, "room_nights_sold": 0, "guest_nights": 0, "room_cents": 0},
        )
        bucket["stays"] += 1
        bucket["room_nights_sold"] += nights
        bucket["guest_nights"] += nights * int(row["party_size"])
        total_nights = (
            timeutil.parse_stored_date(str(row["check_out_on"]))
            - timeutil.parse_stored_date(str(row["check_in_on"]))
        ).days
        bucket["room_cents"] += ratio_round(
            int(row["room_total_cents"]) * nights, total_nights
        ) if total_nights else 0
    rows: list[dict[str, object]] = []
    sold_out = 0
    for row in conn.execute(
        "SELECT t.id, t.code, t.status, p.code AS property_code, "
        "(SELECT COUNT(*) FROM lodge_rooms r WHERE r.room_type_id = t.id "
        "AND r.status != 'retired') AS rooms FROM lodge_room_types t "
        "JOIN lodge_properties p ON p.id = t.property_id ORDER BY t.code"
    ).fetchall():
        rooms = int(row["rooms"])
        available = rooms * days
        bucket = sold.get(int(row["id"]), {"stays": 0, "room_nights_sold": 0,
                                          "guest_nights": 0, "room_cents": 0})
        full = available > 0 and bucket["room_nights_sold"] >= available
        sold_out += 1 if full else 0
        rows.append({
            "room_type_code": str(row["code"]), "property_code": str(row["property_code"]),
            "status": str(row["status"]), "rooms": rooms, "days": days,
            "room_nights_available": available, **bucket,
            "occupancy_pct_x10": (
                ratio_round(bucket["room_nights_sold"] * 1_000, available) if available else 0
            ),
            "sold_out": full,
        })
    available_total = sum(num(row, "room_nights_available") for row in rows)
    sold_total = sum(num(row, "room_nights_sold") for row in rows)
    return {
        "from_on": start, "to_on": end, "days": days, "rows": rows,
        "room_nights_available": available_total, "room_nights_sold": sold_total,
        "guest_nights": sum(num(row, "guest_nights") for row in rows),
        "occupancy_pct_x10": (
            ratio_round(sold_total * 1_000, available_total) if available_total else 0
        ),
        "sold_out_types": sold_out, "attention": sold_out,
    }


_MONEY_FIELDS = tuple(
    "room_cents charges_cents fee_cents refund_cents deposit_cents payments_cents net_cents"
    .split()
)


def revenue(
    conn: sqlite3.Connection, *, grouping: str = "room_type",
    from_on: str | None = None, to_on: str | None = None,
) -> dict[str, object]:
    """Reservation revenue by property, room type, or check-in day.

    Every reservation checking in during the window counts,
    cancelled and no-show included, with charges, fees,
    refunds, deposits, and folio payments shown rather than
    netted away. Net is room plus charges plus fees minus
    refunds: what the house keeps from those stays.
    """
    grouping = validation.require_choice(grouping, "by", REVENUE_GROUPINGS)
    start, end = window_bounds(from_on, to_on)
    group_sql = {"property": "p.code", "room_type": "t.code", "day": "v.check_in_on"}[grouping]
    rows = conn.execute(
        f"SELECT {group_sql} AS grp, COUNT(*) AS reservations, "
        "COALESCE(SUM(v.nights), 0) AS nights, "
        "COALESCE(SUM(v.party_size), 0) AS guests, "
        "COALESCE(SUM(v.room_total_cents), 0) AS room_cents, "
        "COALESCE(SUM((SELECT COALESCE(SUM(c.total_cents), 0) FROM lodge_folio_charges c "
        "WHERE c.reservation_id = v.id)), 0) AS charges_cents, "
        "COALESCE(SUM(v.cancellation_fee_cents + v.early_fee_cents + v.late_fee_cents), 0) "
        "AS fee_cents, "
        "COALESCE(SUM(v.refund_cents), 0) AS refund_cents, "
        "COALESCE(SUM(v.deposit_paid_cents), 0) AS deposit_cents, "
        "COALESCE(SUM((SELECT COALESCE(SUM(pay.amount_cents), 0) "
        "FROM lodge_folio_payments pay WHERE pay.reservation_id = v.id "
        "AND pay.purpose = 'folio')), 0) AS payments_cents "
        "FROM lodge_reservations v "
        "JOIN lodge_properties p ON p.id = v.property_id "
        "JOIN lodge_room_types t ON t.id = v.room_type_id "
        "WHERE (? IS NULL OR v.check_in_on >= ?) AND (? IS NULL OR v.check_in_on <= ?) "
        f"GROUP BY {group_sql} ORDER BY grp",
        (start, start, end, end),
    ).fetchall()
    totals: dict[str, int] = dict.fromkeys(("reservations", "nights", "guests"), 0)
    report_rows: list[dict[str, object]] = []
    for row in rows:
        entry: dict[str, object] = {"group": str(row["grp"])}
        for field in ("reservations", "nights", "guests"):
            entry[field] = int(row[field])
            totals[field] += int(row[field])
        for field in _MONEY_FIELDS[:-1]:
            entry[field] = int(row[field])
        entry["net_cents"] = (
            int(row["room_cents"]) + int(row["charges_cents"])
            + int(row["fee_cents"]) - int(row["refund_cents"])
        )
        # Early/late fees already live in charges; the fee
        # column above double-counts them beside cancellation
        # fees, so net restates from the charge-inclusive side.
        report_rows.append(entry)
    for field in _MONEY_FIELDS:
        totals[field] = sum(num(entry, field) for entry in report_rows)
    return {
        "rows": report_rows, "by": grouping, "from_on": start, "to_on": end,
        "totals": {
            **totals,
            "net_per_night_cents": (
                ratio_round(totals["net_cents"], totals["nights"]) if totals["nights"] else 0
            ),
        },
        "refunds_total": totals["refund_cents"],
    }
