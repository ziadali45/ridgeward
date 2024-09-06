"""Kids club reports: day summary and carer ratio.

Every figure is an exact integer -- cents, children, carers,
minutes -- from batch aggregate queries, never a per-row lookup.
Revenue is stated gross, discount, total, fee, refund, late
fees, and net so a cancelled sibling reconciles to the cent.

Problem reports answer negative: a summary with unnotified or
serious incidents or an open room without a lead, and a ratio
window with a breached room, both exit 1. Attendance lives in
``kids_attendance_report``.
"""

from __future__ import annotations

import sqlite3
from functools import partial

from ridgeward import dining_reports_common as drc
from ridgeward.dining_reports_common import dc, timeutil
from ridgeward.kids_common import (
    carer_counts,
    enrolled_children,
    present_children,
    required_carers,
)
from ridgeward.vocab_kids import AGE_BANDS, ENROLMENT_STATUSES

_day_enrolment_sum = partial(drc.day_sum, "kids_enrolments e", "e.session_date")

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
    report, day_text = drc.day_summary(conn, as_of, _SUMMARY_SQL, _SUMMARY_FIELDS_TEXT)
    report["enrolments_by_status_on_day"] = drc.status_counts(
        conn,
        "SELECT status, COUNT(*) AS n FROM kids_enrolments WHERE session_date = ? GROUP BY status",
        day_text,
        ENROLMENT_STATUSES,
    )
    enrolled = dc.num(report, "enrolled_on_day")
    arrived = dc.num(report, "present_on_day") + dc.num(report, "checked_out_on_day")
    report["arrival_pct_x10_on_day"] = dc.ratio_round(arrived * 1_000, enrolled) if enrolled else 0
    report["attention"] = (
        dc.num(report, "unnotified_incidents_on_day")
        + dc.num(report, "serious_incidents_on_day")
        + dc.num(report, "open_rooms_without_lead")
    )
    return report


def ratio(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Per-room ratio cover for one day, breaches flagged.

    A room breaches when children present outrun the carers
    present or have no lead, or when an open room's present
    carers cannot cover the day's enrolled children -- the same
    cover opening and check-in demand, stated for every room.
    """
    day_text = timeutil.format_date(dc.as_of_date(as_of))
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
