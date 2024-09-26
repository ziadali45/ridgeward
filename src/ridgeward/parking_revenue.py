"""Parking revenue by lot or by day.

parking_reports covers summary and occupancy and
parking_shuttle_report the shuttle runs; this module reports
the money, refunds netted against the day they were paid."""

from __future__ import annotations

import sqlite3

from ridgeward import dining_common as dc
from ridgeward import timeutil, validation
from ridgeward.records_core import field_tuple
from ridgeward.vocab_parking import REVENUE_GROUPINGS

_REVENUE_FIELDS: tuple[str, ...] = field_tuple(
    "permit_cents refund_cents base_cents overstay_cents lost_ticket_cents tow_fee_cents"
)


def _blank_bucket() -> dict[str, int]:
    return dict.fromkeys(_REVENUE_FIELDS, 0)


def revenue(
    conn: sqlite3.Connection, *, by: str = "lot", from_on: str | None = None,
    to_on: str | None = None
) -> dict[str, object]:
    """Permit, exit, and tow money by lot or by day, refunds netted.

    An all-lots permit has no single lot to bill, so by-lot revenue
    carries it under ``ALL`` rather than smearing it across lots it
    may never have visited.
    """
    grouping = validation.require_choice(by, "by", REVENUE_GROUPINGS)
    start, end = (
        timeutil.format_date(day) if day else None for day in dc.date_range(from_on, to_on)
    )
    buckets: dict[str, dict[str, int]] = {}

    def add(group: str, field: str, cents: int) -> None:
        buckets.setdefault(group, _blank_bucket())[field] += cents

    permit_group = "COALESCE(l.code, 'ALL')" if grouping == "lot" else "p.sold_on"
    for row in conn.execute(
        f"SELECT {permit_group} AS grp, SUM(p.price_cents) AS cents "
        "FROM parking_permits p LEFT JOIN parking_lots l ON l.id = p.lot_id "
        "WHERE (? IS NULL OR p.sold_on >= ?) AND (? IS NULL OR p.sold_on <= ?) "
        f"GROUP BY {permit_group}",
        (start, start, end, end),
    ).fetchall():
        add(str(row["grp"]), "permit_cents", int(row["cents"]))
    refund_group = "COALESCE(l.code, 'ALL')" if grouping == "lot" else "p.refunded_on"
    for row in conn.execute(
        f"SELECT {refund_group} AS grp, SUM(p.refund_cents) AS cents "
        "FROM parking_permits p LEFT JOIN parking_lots l ON l.id = p.lot_id "
        "WHERE p.refunded_on IS NOT NULL "
        "AND (? IS NULL OR p.refunded_on >= ?) AND (? IS NULL OR p.refunded_on <= ?) "
        f"GROUP BY {refund_group}",
        (start, start, end, end),
    ).fetchall():
        add(str(row["grp"]), "refund_cents", int(row["cents"]))
    exit_group = "l.code" if grouping == "lot" else "date(e.exited_at)"
    for row in conn.execute(
        f"SELECT {exit_group} AS grp, SUM(e.base_cents) AS base_cents, "
        "SUM(e.overstay_cents) AS overstay_cents, "
        "SUM(e.lost_ticket_cents) AS lost_ticket_cents "
        "FROM parking_entries e JOIN parking_lots l ON l.id = e.lot_id "
        "WHERE e.status = 'exited' "
        "AND (? IS NULL OR date(e.exited_at) >= ?) "
        "AND (? IS NULL OR date(e.exited_at) <= ?) "
        f"GROUP BY {exit_group}",
        (start, start, end, end),
    ).fetchall():
        for field in ("base_cents", "overstay_cents", "lost_ticket_cents"):
            add(str(row["grp"]), field, int(row[field]))
    tow_group = "l.code" if grouping == "lot" else "date(i.resolved_at)"
    for row in conn.execute(
        f"SELECT {tow_group} AS grp, SUM(i.tow_fee_cents) AS cents "
        "FROM parking_incidents i JOIN parking_lots l ON l.id = i.lot_id "
        "WHERE i.status = 'towed' "
        "AND (? IS NULL OR date(i.resolved_at) >= ?) "
        "AND (? IS NULL OR date(i.resolved_at) <= ?) "
        f"GROUP BY {tow_group}",
        (start, start, end, end),
    ).fetchall():
        add(str(row["grp"]), "tow_fee_cents", int(row["cents"]))

    def finish(bucket: dict[str, int]) -> dict[str, object]:
        net = (
            bucket["permit_cents"]
            - bucket["refund_cents"]
            + bucket["base_cents"]
            + bucket["overstay_cents"]
            + bucket["lost_ticket_cents"]
            + bucket["tow_fee_cents"]
        )
        return {**bucket, "net_cents": net}

    rows = [{"group": key, **finish(buckets[key])} for key in sorted(buckets)]
    totals = {field: sum(bucket[field] for bucket in buckets.values()) for field in _REVENUE_FIELDS}
    return {
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "rows": rows,
        "totals": finish(totals),
    }
