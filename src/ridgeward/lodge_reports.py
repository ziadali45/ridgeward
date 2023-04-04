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

from ridgeward import dining_common as dc
from ridgeward import timeutil, validation
from ridgeward.ticketing_common import num
from ridgeward.vocab_lodge import (
    HOUSEKEEPING_KINDS,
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
    report, day_text = dc.day_summary(conn, as_of, _SUMMARY_SQL, _SUMMARY_FIELDS)
    report["rooms_by_status"] = dc.status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM lodge_rooms WHERE ? IS NOT NULL GROUP BY status",
        day_text,
        ROOM_STATUSES,
    )
    report["reservations_by_status"] = dc.status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM lodge_reservations WHERE ? IS NOT NULL GROUP BY status",
        day_text,
        RESERVATION_STATUSES,
    )
    total = num(report, "rooms_total")
    report["ready_pct_x10"] = (
        dc.ratio_round(num(report, "rooms_ready") * 1_000, total) if total else 0
    )
    report["attention"] = (
        num(report, "tasks_overdue")
        + num(report, "rooms_out_of_service")
        + num(report, "no_shows_on_day")
    )
    return report


def _window(from_on: str | None, to_on: str | None) -> tuple[str, str, int]:
    """A report window with both ends stated, defaulting to today."""
    start, end = dc.window_bounds(from_on, to_on)
    first = timeutil.parse_stored_date(start) if start else dc.as_of_date(None)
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
        bucket["room_cents"] += (
            dc.ratio_round(int(row["room_total_cents"]) * nights, total_nights)
            if total_nights
            else 0
        )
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
        bucket = sold.get(
            int(row["id"]), {"stays": 0, "room_nights_sold": 0, "guest_nights": 0, "room_cents": 0}
        )
        full = available > 0 and bucket["room_nights_sold"] >= available
        sold_out += 1 if full else 0
        rows.append(
            {
                "room_type_code": str(row["code"]),
                "property_code": str(row["property_code"]),
                "status": str(row["status"]),
                "rooms": rooms,
                "days": days,
                "room_nights_available": available,
                **bucket,
                "occupancy_pct_x10": (
                    dc.ratio_round(bucket["room_nights_sold"] * 1_000, available)
                    if available
                    else 0
                ),
                "sold_out": full,
            }
        )
    available_total = sum(num(row, "room_nights_available") for row in rows)
    sold_total = sum(num(row, "room_nights_sold") for row in rows)
    return {
        "from_on": start,
        "to_on": end,
        "days": days,
        "rows": rows,
        "room_nights_available": available_total,
        "room_nights_sold": sold_total,
        "guest_nights": sum(num(row, "guest_nights") for row in rows),
        "occupancy_pct_x10": (
            dc.ratio_round(sold_total * 1_000, available_total) if available_total else 0
        ),
        "sold_out_types": sold_out,
        "attention": sold_out,
    }


_MONEY_FIELDS_TEXT = (
    "room_cents charges_cents fee_cents refund_cents deposit_cents payments_cents net_cents"
)
_MONEY_FIELDS = tuple(_MONEY_FIELDS_TEXT.split())


def revenue(
    conn: sqlite3.Connection,
    *,
    grouping: str = "room_type",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Reservation revenue by property, room type, or check-in day.

    Every reservation checking in during the window counts,
    cancelled and no-show included, with charges, fees,
    refunds, deposits, and folio payments shown rather than
    netted away. Net is room (cancelled and no-show stays excluded)
    plus charges plus cancellation fees; refunds are
    deposit money returned, shown beside the net, not
    subtracted from revenue that never included it.
    """
    grouping = validation.require_choice(grouping, "by", REVENUE_GROUPINGS)
    start, end = dc.window_bounds(from_on, to_on)
    group_sql = {"property": "p.code", "room_type": "t.code", "day": "v.check_in_on"}[grouping]
    rows = conn.execute(
        f"SELECT {group_sql} AS grp, COUNT(*) AS reservations, "
        "COALESCE(SUM(v.nights), 0) AS nights, "
        "COALESCE(SUM(v.party_size), 0) AS guests, "
        "COALESCE(SUM(CASE WHEN v.status IN ('cancelled', 'no_show') THEN 0 "
        "ELSE v.room_total_cents END), 0) AS room_cents, "
        "COALESCE(SUM((SELECT COALESCE(SUM(c.total_cents), 0) FROM lodge_folio_charges c "
        "WHERE c.reservation_id = v.id)), 0) AS charges_cents, "
        "COALESCE(SUM(v.cancellation_fee_cents), 0) "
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
            int(row["room_cents"]) + int(row["charges_cents"]) + int(row["fee_cents"])
        )
        # Early/late fees live inside charges, so the fee
        # column is cancellation/no-show money only and net
        # counts every cent exactly once.
        report_rows.append(entry)
    for field in _MONEY_FIELDS:
        totals[field] = sum(num(entry, field) for entry in report_rows)
    return {
        "rows": report_rows,
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "totals": {
            **totals,
            "net_per_night_cents": (
                dc.ratio_round(totals["net_cents"], totals["nights"]) if totals["nights"] else 0
            ),
        },
        "refunds_total": totals["refund_cents"],
    }


def housekeeping(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
    as_of: str | None = None,
) -> dict[str, object]:
    """Housekeeping load by kind over a due-date window.

    Averages use actual minutes where recorded and fall back
    to estimates nowhere: a task without actuals contributes
    to counts but not to the average, so the figure never
    invents work. Overdue and inspection-waiting tasks are
    attention, because both block a room earning ``ready``.
    """
    start, end = dc.window_bounds(from_on, to_on)
    day = timeutil.format_date(dc.as_of_date(as_of))
    rows: list[dict[str, object]] = []
    for row in conn.execute(
        "SELECT kind, COUNT(*) AS tasks, "
        "COALESCE(SUM(CASE WHEN status IN ('pending', 'in_progress') THEN 1 ELSE 0 END), 0) "
        "AS open_tasks, "
        "COALESCE(SUM(CASE WHEN status = 'cleaned' THEN 1 ELSE 0 END), 0) AS awaiting, "
        "COALESCE(SUM(CASE WHEN status = 'inspected' THEN 1 ELSE 0 END), 0) AS inspected, "
        "COALESCE(SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END), 0) AS cancelled, "
        "COALESCE(SUM(inspection_attempts), 0) AS inspection_attempts, "
        "COALESCE(SUM(estimated_minutes), 0) AS estimated_minutes, "
        "COALESCE(SUM(actual_minutes), 0) AS actual_minutes, "
        "COALESCE(SUM(CASE WHEN actual_minutes IS NOT NULL THEN 1 ELSE 0 END), 0) "
        "AS timed_tasks, "
        "COALESCE(SUM(CASE WHEN due_on < ? AND status IN "
        "('pending', 'in_progress', 'cleaned') THEN 1 ELSE 0 END), 0) AS overdue "
        "FROM lodge_housekeeping_tasks "
        "WHERE (? IS NULL OR due_on >= ?) AND (? IS NULL OR due_on <= ?) "
        "GROUP BY kind ORDER BY kind",
        (day, start, start, end, end),
    ).fetchall():
        timed = int(row["timed_tasks"])
        rows.append(
            {
                "kind": str(row["kind"]),
                "tasks": int(row["tasks"]),
                "open_tasks": int(row["open_tasks"]),
                "awaiting_inspection": int(row["awaiting"]),
                "inspected": int(row["inspected"]),
                "cancelled": int(row["cancelled"]),
                "inspection_attempts": int(row["inspection_attempts"]),
                "estimated_minutes": int(row["estimated_minutes"]),
                "actual_minutes": int(row["actual_minutes"]),
                "timed_tasks": timed,
                "avg_actual_minutes_x10": (
                    dc.ratio_round(int(row["actual_minutes"]) * 10, timed) if timed else None
                ),
                "overdue": int(row["overdue"]),
            }
        )
    by_kind = {str(row["kind"]): row for row in rows}
    for kind in HOUSEKEEPING_KINDS:
        by_kind.setdefault(
            kind,
            {
                "kind": kind,
                "tasks": 0,
                "open_tasks": 0,
                "awaiting_inspection": 0,
                "inspected": 0,
                "cancelled": 0,
                "inspection_attempts": 0,
                "estimated_minutes": 0,
                "actual_minutes": 0,
                "timed_tasks": 0,
                "avg_actual_minutes_x10": None,
                "overdue": 0,
            },
        )
    ordered = [by_kind[kind] for kind in HOUSEKEEPING_KINDS]
    overdue_total = sum(num(row, "overdue") for row in ordered)
    awaiting_total = sum(num(row, "awaiting_inspection") for row in ordered)
    return {
        "from_on": start,
        "to_on": end,
        "as_of": day,
        "rows": ordered,
        "tasks_total": sum(num(row, "tasks") for row in ordered),
        "inspected_total": sum(num(row, "inspected") for row in ordered),
        "overdue_total": overdue_total,
        "awaiting_inspection": awaiting_total,
        "rooms_dirty": int(
            conn.execute("SELECT COUNT(*) AS n FROM lodge_rooms WHERE status = 'dirty'").fetchone()[
                "n"
            ]
        ),
        "rooms_ready": int(
            conn.execute("SELECT COUNT(*) AS n FROM lodge_rooms WHERE status = 'ready'").fetchone()[
                "n"
            ]
        ),
        "attention": overdue_total + awaiting_total,
    }
