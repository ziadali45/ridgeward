"""Lodge revenue report by grouping.

Split from lodge_reports: summary and occupancy stay there;
the money definition commerce reconciles against lives here.
"""

from __future__ import annotations

import sqlite3

from ridgeward import dining_reports_common as drc
from ridgeward.dining_reports_common import dc, validation
from ridgeward.grouped_revenue import RevenueWindow, grouped_revenue
from ridgeward.records_core import field_tuple
from ridgeward.ticketing_common import num
from ridgeward.vocab_lodge import REVENUE_GROUPINGS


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

    def derive(entry: dict[str, object]) -> None:
        # Early/late fees live inside charges, so the fee
        # column is cancellation/no-show money only and net
        # counts every cent exactly once.
        entry["net_cents"] = (
            num(entry, "room_cents") + num(entry, "charges_cents") + num(entry, "fee_cents")
        )

    def totals_derive(entries: list[dict[str, object]], totals: dict[str, int]) -> None:
        totals["net_cents"] = sum(num(entry, "net_cents") for entry in entries)

    return grouped_revenue(
        conn,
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
        ("reservations", "nights", "guests", *_MONEY_FIELDS[:-1]),
        RevenueWindow(grouping, start, end),
        derive=derive,
        totals_derive=totals_derive,
        extra=lambda totals: {
            "net_per_night_cents": drc.per_unit(totals["net_cents"], totals["nights"])
        },
    )


_MONEY_FIELDS: tuple[str, ...] = field_tuple(
    "room_cents charges_cents fee_cents refund_cents deposit_cents payments_cents net_cents"
)
