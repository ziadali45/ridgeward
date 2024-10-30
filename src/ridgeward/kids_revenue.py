"""Kids club enrolment revenue by programme, kind, room, or day.

Split from ``kids_reports``: gross, discount, total, fee,
refund, late fees, and net stated so a cancelled sibling
reconciles to the cent. Summary, attendance, and ratio stay
in ``kids_reports``.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_reports_common as drc
from ridgeward.dining_reports_common import dc, validation
from ridgeward.grouped_revenue import RevenueWindow, grouped_revenue
from ridgeward.kids_common import window
from ridgeward.records_core import field_tuple
from ridgeward.vocab_kids import REVENUE_GROUPINGS

_MONEY_FIELDS: tuple[str, ...] = field_tuple(
    "gross_cents discount_cents total_cents fee_cents refund_cents late_fee_cents net_cents"
)


def revenue(
    conn: sqlite3.Connection, *, grouping: str = "programme", from_on: str | None = None,
    to_on: str | None = None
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

    def derive(entry: dict[str, object]) -> None:
        entry["net_per_enrolment_cents"] = drc.per_unit(
            dc.num(entry, "net_cents"), dc.num(entry, "enrolments")
        )

    return grouped_revenue(
        conn,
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
        ("enrolments", *_MONEY_FIELDS),
        RevenueWindow(grouping, start, end),
        derive=derive,
        extra=lambda totals: {
            "net_per_enrolment_cents": drc.per_unit(totals["net_cents"], totals["enrolments"])
        },
    )
