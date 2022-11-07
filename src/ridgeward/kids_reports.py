"""Kids club reports: day summary, attendance, ratio, revenue.

Every figure is an exact integer -- cents, children, carers,
minutes -- from batch aggregate queries, never a per-row lookup.
Revenue is stated gross, discount, total, fee, refund, late
fees, and net so a cancelled sibling reconciles to the cent.

Problem reports answer negative: a summary with unnotified or
serious incidents or an open room without a lead, an attendance
window with late pickups or children still present, a ratio
window with a breached room, and a revenue window that refunded
anything all exit 1.
"""

from __future__ import annotations

import sqlite3

from ridgeward import timeutil, validation
from ridgeward.kids_common import (
    as_of_date,
    carer_counts,
    day_summary,
    enrolled_children,
    num,
    present_children,
    ratio_round,
    required_carers,
    status_counts,
    window,
)
from ridgeward.vocab_kids import AGE_BANDS, ENROLMENT_STATUSES, REVENUE_GROUPINGS


def _day_enrolment_sum(expr: str, condition: str = "") -> str:
    """One enrolment aggregate over sessions on the day.

    The expression and condition are literal fragments from the
    summary definition below, never user input.
    """
    return (
        f"(SELECT COALESCE(SUM({expr}), 0) FROM kids_enrolments e, d "
        f"WHERE e.session_date = d.day{condition})"
    )


_SUMMARY_SQL = (
    "WITH d AS (SELECT ? AS day) SELECT "
    "(SELECT COUNT(*) FROM kids_rooms WHERE status = 'open') AS rooms_open, "
    "(SELECT COUNT(*) FROM kids_rooms WHERE status = 'closed') AS rooms_closed, "
    "(SELECT COUNT(*) FROM kids_rooms WHERE status = 'maintenance') AS rooms_maintenance, "
    "(SELECT COUNT(*) FROM kids_programmes WHERE status = 'active') AS programmes_active, "
    "(SELECT COUNT(*) FROM kids_enrolments, d WHERE session_date = d.day) "
    "AS enrolments_on_day, "
    "(SELECT COUNT(*) FROM kids_enrolments, d WHERE session_date = d.day "
    "AND status = 'enrolled') AS enrolled_on_day, "
    "(SELECT COUNT(*) FROM kids_attendance a JOIN kids_enrolments e "
    "ON e.id = a.enrolment_id, d WHERE e.session_date = d.day "
    "AND a.status = 'present') AS present_on_day, "
    "(SELECT COUNT(*) FROM kids_attendance a JOIN kids_enrolments e "
    "ON e.id = a.enrolment_id, d WHERE e.session_date = d.day "
    "AND a.status = 'checked_out') AS checked_out_on_day, "
    "(SELECT COUNT(*) FROM kids_enrolments e, d WHERE e.session_date = d.day "
    "AND e.status = 'enrolled' AND NOT EXISTS "
    "(SELECT 1 FROM kids_attendance a WHERE a.enrolment_id = e.id)) AS not_arrived_on_day, "
    "(SELECT COUNT(*) FROM kids_carers, d WHERE duty_date = d.day "
    "AND status = 'present') AS carers_present_on_day, "
    "(SELECT COUNT(*) FROM kids_carers, d WHERE duty_date = d.day "
    "AND status = 'present' AND role = 'lead') AS leads_present_on_day, "
    "(SELECT COUNT(*) FROM kids_rooms r, d WHERE r.status = 'open' AND NOT EXISTS "
    "(SELECT 1 FROM kids_carers c WHERE c.room_id = r.id AND c.duty_date = d.day "
    "AND c.status = 'present' AND c.role = 'lead')) AS open_rooms_without_lead, "
    + _day_enrolment_sum("e.price_cents")
    + " AS gross_cents_on_day, "
    + _day_enrolment_sum("e.discount_cents")
    + " AS discount_cents_on_day, "
    + _day_enrolment_sum("e.total_cents - e.refund_cents")
    + " AS net_revenue_cents_on_day, "
    + _day_enrolment_sum("e.refund_cents")
    + " AS refund_cents_on_day, "
    "(SELECT COALESCE(SUM(a.late_fee_cents), 0) FROM kids_attendance a "
    "JOIN kids_enrolments e ON e.id = a.enrolment_id, d "
    "WHERE e.session_date = d.day) AS late_fee_cents_on_day, "
    "(SELECT COUNT(*) FROM kids_incidents, d WHERE date(occurred_at) = d.day) "
    "AS incidents_on_day, "
    "(SELECT COUNT(*) FROM kids_incidents, d WHERE date(occurred_at) = d.day "
    "AND severity IN ('serious', 'critical')) AS serious_incidents_on_day, "
    "(SELECT COUNT(*) FROM kids_incidents, d WHERE date(occurred_at) = d.day "
    "AND parent_notified = 0) AS unnotified_incidents_on_day"
)
_SUMMARY_FIELDS_TEXT = (
    "rooms_open rooms_closed rooms_maintenance programmes_active "
    "enrolments_on_day enrolled_on_day present_on_day checked_out_on_day "
    "not_arrived_on_day carers_present_on_day leads_present_on_day "
    "open_rooms_without_lead gross_cents_on_day discount_cents_on_day "
    "net_revenue_cents_on_day refund_cents_on_day late_fee_cents_on_day "
    "incidents_on_day serious_incidents_on_day unnotified_incidents_on_day"
)


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    report, day_text = day_summary(conn, as_of, _SUMMARY_SQL, _SUMMARY_FIELDS_TEXT)
    report["enrolments_by_status_on_day"] = status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM kids_enrolments WHERE session_date = ? GROUP BY status",
        day_text,
        ENROLMENT_STATUSES,
    )
    enrolled = num(report, "enrolled_on_day")
    arrived = num(report, "present_on_day") + num(report, "checked_out_on_day")
    report["arrival_pct_x10_on_day"] = ratio_round(arrived * 1_000, enrolled) if enrolled else 0
    report["attention"] = (
        num(report, "unnotified_incidents_on_day")
        + num(report, "serious_incidents_on_day")
        + num(report, "open_rooms_without_lead")
    )
    return report


_ATTENDANCE_FIELDS_TEXT = (
    "enrolments enrolled cancelled checked_in present checked_out absent "
    "minutes_present late_pickups late_minutes late_blocks late_fee_cents"
)
_ATTENDANCE_FIELDS: tuple[str, ...] = tuple(_ATTENDANCE_FIELDS_TEXT.split())


def attendance(
    conn: sqlite3.Connection, *, from_on: str | None = None, to_on: str | None = None
) -> dict[str, object]:
    """Per-day attendance: arrivals, collections, lateness exact."""
    start, end = window(from_on, to_on)
    rows = conn.execute(
        "SELECT e.session_date AS day, COUNT(*) AS enrolments, "
        "COALESCE(SUM(CASE WHEN e.status = 'enrolled' THEN 1 ELSE 0 END), 0) AS enrolled, "
        "COALESCE(SUM(CASE WHEN e.status = 'cancelled' THEN 1 ELSE 0 END), 0) AS cancelled, "
        "COALESCE(SUM(CASE WHEN a.id IS NOT NULL THEN 1 ELSE 0 END), 0) AS checked_in, "
        "COALESCE(SUM(CASE WHEN a.status = 'present' THEN 1 ELSE 0 END), 0) AS present, "
        "COALESCE(SUM(CASE WHEN a.status = 'checked_out' THEN 1 ELSE 0 END), 0) "
        "AS checked_out, "
        "COALESCE(SUM(CASE WHEN e.status = 'enrolled' AND a.id IS NULL THEN 1 ELSE 0 END), 0) "
        "AS absent, "
        "COALESCE(SUM(a.minutes_present), 0) AS minutes_present, "
        "COALESCE(SUM(CASE WHEN a.late_blocks > 0 THEN 1 ELSE 0 END), 0) AS late_pickups, "
        "COALESCE(SUM(a.late_minutes), 0) AS late_minutes, "
        "COALESCE(SUM(a.late_blocks), 0) AS late_blocks, "
        "COALESCE(SUM(a.late_fee_cents), 0) AS late_fee_cents "
        "FROM kids_enrolments e LEFT JOIN kids_attendance a ON a.enrolment_id = e.id "
        "WHERE (? IS NULL OR e.session_date >= ?) AND (? IS NULL OR e.session_date <= ?) "
        "GROUP BY e.session_date ORDER BY e.session_date",
        (start, start, end, end),
    ).fetchall()
    report_rows: list[dict[str, object]] = []
    totals: dict[str, int] = dict.fromkeys(_ATTENDANCE_FIELDS, 0)
    for row in rows:
        entry: dict[str, object] = {"day": str(row["day"])}
        for field in _ATTENDANCE_FIELDS:
            entry[field] = int(row[field])
            totals[field] += int(row[field])
        checked = int(row["checked_out"])
        entry["mean_minutes_present"] = (
            ratio_round(int(row["minutes_present"]), checked) if checked else 0
        )
        report_rows.append(entry)
    return {
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "days": len(report_rows),
        "totals": totals,
        "attention": totals["late_pickups"] + totals["present"],
    }


def ratio(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Per-room ratio cover for one day, breaches flagged.

    A room breaches when children present outrun the carers
    present or have no lead, or when an open room's present
    carers cannot cover the day's enrolled children -- the same
    cover opening and check-in demand, stated for every room.
    """
    day_text = timeutil.format_date(as_of_date(as_of))
    rooms = conn.execute(
        "SELECT id, code, age_band, capacity, status FROM kids_rooms ORDER BY code"
    ).fetchall()
    report_rows: list[dict[str, object]] = []
    breaches = 0
    for room in rooms:
        room_pk = int(room["id"])
        band = str(room["age_band"])
        enrolled = enrolled_children(conn, room_pk, day_text)
        present = present_children(conn, room_pk)
        carers, leads = carer_counts(conn, room_pk, day_text)
        needed_present = required_carers(present, band)
        needed_enrolled = required_carers(enrolled, band)
        breach = (present > 0 and (carers < needed_present or leads < 1)) or (
            room["status"] == "open" and (carers < max(1, needed_enrolled) or leads < 1)
        )
        breaches += 1 if breach else 0
        report_rows.append(
            {
                "room_code": str(room["code"]),
                "age_band": band,
                "status": str(room["status"]),
                "capacity": int(room["capacity"]),
                "ratio_children_per_carer": AGE_BANDS[band][2],
                "enrolled": enrolled,
                "present": present,
                "carers_present": carers,
                "leads_present": leads,
                "required_for_present": needed_present,
                "required_for_enrolled": needed_enrolled,
                "seats_left": int(room["capacity"]) - enrolled,
                "breach": breach,
            }
        )
    return {
        "as_of": day_text,
        "rows": report_rows,
        "rooms": len(report_rows),
        "breaches": breaches,
    }


_MONEY_FIELDS_TEXT = (
    "gross_cents discount_cents total_cents fee_cents refund_cents late_fee_cents net_cents"
)
_MONEY_FIELDS: tuple[str, ...] = tuple(_MONEY_FIELDS_TEXT.split())


def revenue(
    conn: sqlite3.Connection,
    *,
    grouping: str = "programme",
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Enrolment revenue by programme, kind, room, or day.

    Every enrolment in the window counts, cancelled included,
    with sibling discounts, cancellation fees, refunds, and late
    fees shown rather than netted away; net is total minus
    refund plus late fees collected at check-out.
    """
    grouping = validation.require_choice(grouping, "by", REVENUE_GROUPINGS)
    start, end = window(from_on, to_on)
    group_sql = {
        "programme": "p.code",
        "kind": "p.kind",
        "room": "r.code",
        "day": "e.session_date",
    }[grouping]
    rows = conn.execute(
        f"SELECT {group_sql} AS grp, COUNT(*) AS enrolments, "
        "COALESCE(SUM(e.price_cents), 0) AS gross_cents, "
        "COALESCE(SUM(e.discount_cents), 0) AS discount_cents, "
        "COALESCE(SUM(e.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(e.cancellation_fee_cents), 0) AS fee_cents, "
        "COALESCE(SUM(e.refund_cents), 0) AS refund_cents, "
        "COALESCE(SUM(a.late_fee_cents), 0) AS late_fee_cents, "
        "COALESCE(SUM(e.total_cents - e.refund_cents "
        "+ COALESCE(a.late_fee_cents, 0)), 0) AS net_cents "
        "FROM kids_enrolments e "
        "JOIN kids_programmes p ON p.id = e.programme_id "
        "JOIN kids_rooms r ON r.id = e.room_id "
        "LEFT JOIN kids_attendance a ON a.enrolment_id = e.id "
        "WHERE (? IS NULL OR e.session_date >= ?) "
        "AND (? IS NULL OR e.session_date <= ?) "
        f"GROUP BY {group_sql} ORDER BY grp",
        (start, start, end, end),
    ).fetchall()
    report_rows: list[dict[str, object]] = []
    totals: dict[str, int] = {"enrolments": 0, **dict.fromkeys(_MONEY_FIELDS, 0)}
    for row in rows:
        entry: dict[str, object] = {"group": str(row["grp"])}
        for field in ("enrolments", *_MONEY_FIELDS):
            entry[field] = int(row[field])
            totals[field] += int(row[field])
        count = int(row["enrolments"])
        entry["net_per_enrolment_cents"] = ratio_round(int(row["net_cents"]), count)
        report_rows.append(entry)
    return {
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "rows": report_rows,
        "totals": {
            **totals,
            "net_per_enrolment_cents": (
                ratio_round(totals["net_cents"], totals["enrolments"])
                if totals["enrolments"]
                else 0
            ),
        },
        "refunds_total": totals["refund_cents"],
    }
